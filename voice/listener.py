from __future__ import annotations

import audioop
from dataclasses import dataclass
from typing import Optional

import speech_recognition as sr

from config.settings import settings
from integrations.groq_client import GroqClient
from utils.logger import get_logger


logger = get_logger()


@dataclass(frozen=True)
class MicrophoneCandidate:
    index: int | None
    name: str


@dataclass(frozen=True)
class ListenerState:
    status: str
    message: str | None = None
    retry_after_seconds: int = 0


class VoiceListener:
    def __init__(self, groq_client: GroqClient | None = None) -> None:
        self.recognizer = sr.Recognizer()
        self.recognizer.dynamic_energy_threshold = settings.dynamic_energy_threshold
        self.recognizer.energy_threshold = settings.energy_threshold
        self.recognizer.pause_threshold = settings.pause_threshold
        self.recognizer.non_speaking_duration = settings.non_speaking_duration
        self.groq_client = groq_client
        self._broken_device_indexes: set[int | None] = set()
        self._device_candidates = self._filter_usable_candidates(self._build_device_candidates())
        self.last_state = ListenerState(status="idle")
        logger.info(
            "Voice listener initialized with device candidates: %s",
            [candidate.name for candidate in self._device_candidates],
        )

    def listen(self) -> Optional[str]:
        self.last_state = ListenerState(status="listening")
        if self._is_transcription_cooling_down():
            remaining = self._rate_limit_remaining_seconds()
            self.last_state = ListenerState(
                status="rate_limited",
                message=f"Groq is temporarily rate limited. Try again in about {remaining} seconds.",
                retry_after_seconds=remaining,
            )
            logger.info(
                "Skipping microphone capture while transcription backend cools down for about %s seconds.",
                remaining,
            )
            return None

        last_exception: Exception | None = None
        attempts = max(3, settings.listener_retries + 1)

        for attempt in range(attempts):
            candidate = self._device_candidates[min(attempt, len(self._device_candidates) - 1)]
            try:
                source = self._open_microphone(candidate)
                try:
                    logger.info(
                        "Listening for user input (attempt %s/%s, device=%s)",
                        attempt + 1,
                        attempts,
                        candidate.name,
                    )
                    self.recognizer.adjust_for_ambient_noise(
                        source,
                        duration=settings.ambient_noise_duration,
                    )
                    self.recognizer.energy_threshold = max(
                        float(self.recognizer.energy_threshold),
                        float(settings.energy_threshold),
                    )
                    logger.info(
                        "Ambient noise calibrated. Energy threshold=%s",
                        round(self.recognizer.energy_threshold, 2),
                    )
                    audio = self.recognizer.listen(
                        source,
                        timeout=settings.listen_timeout,
                        phrase_time_limit=settings.phrase_time_limit,
                    )
                finally:
                    self._close_microphone(source)
                rms_level = self._audio_rms(audio)
                logger.info(
                    "Audio captured successfully from device=%s rms=%s",
                    candidate.name,
                    rms_level,
                )
                if rms_level < settings.min_audio_rms:
                    last_exception = RuntimeError(
                        f"Captured audio level {rms_level} is below minimum threshold."
                    )
                    logger.warning(
                        "Captured audio was too quiet on device=%s rms=%s threshold=%s",
                        candidate.name,
                        rms_level,
                        settings.min_audio_rms,
                    )
                    continue
                self._promote_candidate(candidate)
                text = self._recognize(audio, candidate)
                if text:
                    self.last_state = ListenerState(status="ok")
                    logger.info("Recognized speech: %s", text)
                    return text
            except sr.UnknownValueError as exc:
                last_exception = exc
                self.last_state = ListenerState(status="unknown_value", message=str(exc))
                logger.warning("Speech was detected on device=%s but could not be understood.", candidate.name)
            except sr.WaitTimeoutError as exc:
                last_exception = exc
                self.last_state = ListenerState(status="timeout", message=str(exc))
                logger.info(
                    "Listening timed out on device=%s after %ss.",
                    candidate.name,
                    settings.listen_timeout,
                )
                break
            except RuntimeError as exc:
                last_exception = exc
                if self._is_rate_limit_error(exc):
                    remaining = self._rate_limit_remaining_seconds()
                    self.last_state = ListenerState(
                        status="rate_limited",
                        message=str(exc),
                        retry_after_seconds=remaining,
                    )
                    logger.warning(
                        "Speech captured on device=%s but transcription backend is cooling down for about %s seconds.",
                        candidate.name,
                        remaining,
                    )
                    return None
                self.last_state = ListenerState(status="transcription_failed", message=str(exc))
                logger.warning("Transcription failed on device=%s: %s", candidate.name, exc)
                break
            except OSError as exc:
                last_exception = exc
                self.last_state = ListenerState(status="microphone_error", message=str(exc))
                logger.exception("Microphone access failed for device=%s.", candidate.name)
                self._mark_broken(candidate)
            except Exception as exc:
                last_exception = exc
                self.last_state = ListenerState(status="error", message=str(exc))
                logger.exception("Unexpected voice listener failure on device=%s.", candidate.name)
                self._mark_broken(candidate)

        if last_exception:
            logger.error("Voice capture failed after retries: %s", last_exception)
        if self.last_state.status == "listening":
            self.last_state = ListenerState(status="no_input", message=str(last_exception) if last_exception else None)
        return None

    def _recognize(self, audio: sr.AudioData, candidate: MicrophoneCandidate) -> Optional[str]:
        primary_engine = settings.recognition_engine
        try:
            return self._recognize_with_engine(audio, primary_engine)
        except RuntimeError as exc:
            fallback_engine = settings.fallback_recognition_engine
            if self._should_try_fallback(primary_engine, fallback_engine, exc):
                try:
                    text = self._recognize_with_engine(audio, fallback_engine or "")
                    if text:
                        logger.warning(
                            "Recovered transcription using fallback engine=%s after %s on device=%s.",
                            fallback_engine,
                            exc,
                            candidate.name,
                        )
                        return text
                except Exception as fallback_exc:
                    logger.warning(
                        "Fallback transcription failed on device=%s engine=%s: %s",
                        candidate.name,
                        fallback_engine,
                        fallback_exc,
                    )
            raise

    def _recognize_with_engine(self, audio: sr.AudioData, engine: str) -> Optional[str]:
        if engine == "groq":
            if self.groq_client is None:
                raise ValueError("Groq client is required when RECOGNITION_ENGINE=groq.")
            wav_bytes = audio.get_wav_data(convert_rate=16000, convert_width=2)
            return self.groq_client.transcribe_audio(
                wav_bytes=wav_bytes,
                language=settings.transcription_language,
                prompt=(
                    "This is speech to text for a desktop voice assistant. "
                    "Common commands include open chrome, open vs code, search google, "
                    "play youtube, system info, set volume, create file, read file, delete file."
                ),
            )
        if engine == "google":
            return self.recognizer.recognize_google(audio)
        raise ValueError(f"Unsupported recognition engine: {engine}")

    def _build_device_candidates(self) -> list[MicrophoneCandidate]:
        try:
            names = sr.Microphone.list_microphone_names()
        except Exception:
            logger.exception("Unable to enumerate microphone devices.")
            return [MicrophoneCandidate(index=None, name="default")]

        if not names:
            logger.warning("No microphone devices were reported by SpeechRecognition.")
            return [MicrophoneCandidate(index=None, name="default")]

        logger.info("Available microphone devices: %s", names)
        candidates: list[MicrophoneCandidate] = []
        seen_indexes: set[int | None] = set()

        def add_candidate(index: int | None, name: str) -> None:
            if index in seen_indexes:
                return
            seen_indexes.add(index)
            candidates.append(MicrophoneCandidate(index=index, name=name))

        if settings.microphone_device_index is not None:
            index = settings.microphone_device_index
            if 0 <= index < len(names):
                add_candidate(index, names[index])
            else:
                logger.warning(
                    "Configured microphone_device_index=%s is out of range. Falling back to auto detection.",
                    index,
                )

        if settings.microphone_name_hint:
            hint = settings.microphone_name_hint.lower()
            for index, name in enumerate(names):
                if hint in name.lower():
                    add_candidate(index, name)

        ranked_inputs = self._rank_microphone_inputs(names)
        for index, name in ranked_inputs:
            add_candidate(index, name)

        add_candidate(None, "default")
        return candidates or [MicrophoneCandidate(index=None, name="default")]

    def _filter_usable_candidates(
        self,
        candidates: list[MicrophoneCandidate],
    ) -> list[MicrophoneCandidate]:
        usable: list[MicrophoneCandidate] = []
        for candidate in candidates:
            if self._probe_microphone(candidate):
                usable.append(candidate)
            else:
                self._mark_broken(candidate)
        if usable:
            return usable
        logger.warning("No microphone candidates passed probing. Falling back to unfiltered list.")
        return candidates

    def _probe_microphone(self, candidate: MicrophoneCandidate) -> bool:
        try:
            source = self._open_microphone(candidate)
        except Exception as exc:
            logger.warning("Skipping unusable microphone device=%s reason=%s", candidate.name, exc)
            return False

        try:
            return True
        finally:
            self._close_microphone(source)

    def _open_microphone(self, candidate: MicrophoneCandidate) -> sr.Microphone:
        source = sr.Microphone(device_index=candidate.index)
        opened_source = source.__enter__()
        if getattr(opened_source, "stream", None) is None:
            raise RuntimeError("Microphone stream did not open.")
        return opened_source

    def _close_microphone(self, source: sr.Microphone) -> None:
        try:
            if getattr(source, "stream", None) is not None:
                source.__exit__(None, None, None)
        except Exception:
            logger.exception("Failed to close microphone cleanly.")

    def _audio_rms(self, audio: sr.AudioData) -> int:
        raw_data = audio.get_raw_data(convert_width=2)
        return int(audioop.rms(raw_data, 2))

    def _mark_broken(self, candidate: MicrophoneCandidate) -> None:
        if candidate.index in self._broken_device_indexes:
            return
        self._broken_device_indexes.add(candidate.index)
        logger.warning("Marked microphone device as broken: %s", candidate.name)

    def _promote_candidate(self, candidate: MicrophoneCandidate) -> None:
        if not self._device_candidates:
            return
        current_index = next(
            (index for index, item in enumerate(self._device_candidates) if item.index == candidate.index),
            None,
        )
        if current_index in (None, 0):
            return
        chosen = self._device_candidates.pop(current_index)
        self._device_candidates.insert(0, chosen)
        logger.info("Promoted microphone device to primary: %s", chosen.name)

    def _rank_microphone_inputs(self, names: list[str]) -> list[tuple[int, str]]:
        output_keywords = ("speaker", "output", "stereo mix", "mapper - output", "headphones")
        preferred_exact = ("microphone (", "mic input", "microphone array", "headset")
        de_prefer = ("sound mapper", "primary sound capture driver")

        scored: list[tuple[int, int, str]] = []
        for index, name in enumerate(names):
            lowered = name.lower()
            if any(keyword in lowered for keyword in output_keywords):
                continue
            if not any(keyword in lowered for keyword in ("microphone", "mic", "headset", "array", "input")):
                continue

            score = 0
            if lowered.startswith("microphone ("):
                score += 100
            if "mic input" in lowered:
                score += 90
            if "microphone array" in lowered:
                score += 70
            if "headset" in lowered:
                score += 60
            if "input" in lowered:
                score += 25
            if any(keyword in lowered for keyword in de_prefer):
                score -= 120
            if lowered.startswith("microsoft sound mapper - input"):
                score -= 150
            scored.append((score, index, name))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [(index, name) for _, index, name in scored]

    def _should_try_fallback(
        self,
        primary_engine: str,
        fallback_engine: str | None,
        exc: RuntimeError,
    ) -> bool:
        if primary_engine == fallback_engine or not fallback_engine:
            return False
        if primary_engine != "groq":
            return False
        return self._is_rate_limit_error(exc) or "transcription" in str(exc).lower()

    def _is_rate_limit_error(self, exc: RuntimeError) -> bool:
        return "rate limited" in str(exc).lower()

    def _is_transcription_cooling_down(self) -> bool:
        if not self.groq_client or not self.groq_client.is_rate_limited():
            return False
        fallback_engine = settings.fallback_recognition_engine
        return not fallback_engine or fallback_engine == settings.recognition_engine

    def _rate_limit_remaining_seconds(self) -> int:
        if self.groq_client is None or not self.groq_client.is_rate_limited():
            return 0
        return self.groq_client.rate_limit_remaining_seconds()
