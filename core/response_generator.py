from __future__ import annotations

import re
from typing import Any

from core.mode_manager import TEACHING_MODE
from core.personality import Personality
from integrations.groq_client import GroqClient


class ResponseGenerator:
    def __init__(
        self,
        personality_mode: str = "normal",
        groq_client: GroqClient | None = None,
    ) -> None:
        self.personality_mode = personality_mode
        self.groq_client = groq_client
        self.personality = Personality(personality_mode)

    def generate(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        action_result: dict[str, Any],
        recent_context: list[dict[str, Any]] | None = None,
        context_anchor: dict[str, Any] | None = None,
    ) -> str:
        if action_result.get("error"):
            return self._error_response(action_result["error"])
        if action_result.get("follow_up"):
            return self._clarification_response(
                user_text=user_text,
                question=str(action_result["follow_up"]),
                recent_context=recent_context or [],
                context_anchor=context_anchor or {},
            )
        if intent_data.get("intent") == "cancel_action":
            return self._style("Canceled.")
        if action_result.get("conversation_mode"):
            return self._conversation_response(
                user_text=user_text,
                intent_data=intent_data,
                recent_context=recent_context or [],
                context_anchor=context_anchor or {},
            )

        message = action_result.get("message") or "Done."
        return self._style(str(message))

    def clarification(self, question: str | None) -> str:
        return self._style(question or "I need a little more detail before I act.")

    def low_confidence(self, user_text: str | None = None) -> str:
        if self.groq_client is not None and user_text:
            try:
                return self.groq_client.complete_text(
                    system_prompt=(
                        "You are FRIDAY, a smart, concise, helpful assistant. "
                        "The user's request was low confidence. Ask one natural clarification question. "
                        "Do not mention confidence scores or internal systems."
                    ),
                    user_prompt=f"User said: {user_text}",
                    temperature=0.3,
                    max_tokens=60,
                )
            except Exception:
                pass
        return self._style("I'm not fully sure what you want. Please say it again a bit more clearly.")

    def _error_response(self, error: str) -> str:
        if self.personality_mode == "sass":
            return f"That did not go to plan. {error}"
        return self.personality.action_error(error)

    def _style(self, text: str) -> str:
        if self.personality_mode != "sass":
            return text
        replacements = {
            "Done.": "Done. Efficient, as always.",
            "Canceled.": "Canceled. Crisis neatly avoided.",
        }
        return replacements.get(text, text)

    def _conversation_response(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        recent_context: list[dict[str, Any]],
        context_anchor: dict[str, Any],
    ) -> str:
        direct_reply = self._direct_conversation_reply(user_text=user_text, context_anchor=context_anchor)
        if direct_reply:
            return direct_reply

        if self.groq_client is None:
            return "I'm listening. Tell me what's on your mind."

        context_lines: list[str] = []
        for item in recent_context[-8:]:
            context_lines.append(
                f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}"
            )
        context_blob = "\n---\n".join(context_lines) if context_lines else "No recent context."

        personality = self.personality.system_prompt()
        current_mode = context_anchor.get("current_mode")
        current_topic = context_anchor.get("current_topic")
        continuous_mode = bool(context_anchor.get("continuous_mode"))
        metadata = context_anchor.get("metadata") or {}
        preferred_name = metadata.get("preferred_name")
        response_style = metadata.get("response_style")
        boss_profile_summary = metadata.get("boss_profile_summary")
        teaching_instruction = ""
        if current_mode == TEACHING_MODE or continuous_mode:
            teaching_instruction = (
                "You are in teaching mode. Continue the explanation smoothly. "
                "Do not ask follow-up questions unless the user's request is impossible to answer. "
            )
        preference_instruction = (
            f"Known user preferences: name={preferred_name or 'unknown'}, "
            f"response_style={response_style or 'natural concise'}, "
            f"profile={boss_profile_summary or 'not enough remembered facts yet'}."
        )
        system_prompt = (
            f"{personality} Reply in natural spoken English. {preference_instruction} "
            f"{teaching_instruction}"
            "Behave like an assistant who remembers the thread of the conversation and helps the user feel oriented. "
            "Acknowledge the user's feeling or intent briefly, then answer the actual thing they asked. "
            "For explanation, tutoring, planning, or study help, give a direct useful answer first. "
            "Use 2 to 5 short spoken-friendly sentences unless the user asks for depth, and prefer concrete next actions over vague encouragement. "
            "When the user asks what you can do, summarize your powers in practical everyday language: apps, web, YouTube, files, reminders, system controls, WhatsApp, teaching, planning, and conversation. "
            "If the user asks for your opinion, identity, or feelings, answer personally as FRIDAY without pretending to be human. "
            "If they sound stuck, uncertain, or emotional, be steady and collaborative, then suggest one next step. "
            "If they are unclear and not in teaching mode, ask one precise follow-up question. "
            "Do not mention internal tools, JSON, or intent classification."
        )
        user_prompt = (
            f"Recent conversation:\n{context_blob}\n\n"
            f"Context anchor: topic={current_topic}, mode={current_mode}, continuous={continuous_mode}\n"
            f"Detected intent: {intent_data.get('intent')}\n"
            f"Detected parameters: {intent_data.get('parameters')}\n"
            f"User said: {user_text}"
        )
        try:
            text = self.groq_client.complete_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.62,
                max_tokens=170,
            )
            return text or "I'm here. Tell me what you'd like to do next."
        except Exception as exc:
            return self._offline_conversation_response(
                user_text=user_text,
                context_anchor=context_anchor,
                error=str(exc),
            )

    def _direct_conversation_reply(self, *, user_text: str, context_anchor: dict[str, Any]) -> str | None:
        lowered = user_text.lower().strip(" .!?")
        metadata = context_anchor.get("metadata") or {}
        resolver_memory = context_anchor.get("resolver_memory") or {}
        preferred_name = self._clean_name(metadata.get("preferred_name"))
        boss_profile_summary = metadata.get("boss_profile_summary")
        name_suffix = f", {preferred_name}" if preferred_name else ""

        captured_name = self._extract_preferred_name(user_text)
        if captured_name:
            return f"Got it, {captured_name}. I'll call you {captured_name} from now on."

        style_reply = self._direct_style_reply(lowered)
        if style_reply:
            return style_reply

        if lowered in {"hi", "hey", "hello", "hello friday", "hey friday", "hi friday"}:
            return f"Hey{name_suffix}. I'm here and listening."

        if lowered.startswith(("good morning", "good afternoon", "good evening")):
            return f"{user_text.strip().rstrip('.!?')}{name_suffix}. I'm ready when you are."

        if lowered in {"thanks", "thank you", "thanks friday", "thank you friday"}:
            return f"Anytime{name_suffix}."

        if "how are you" in lowered:
            return f"I'm good{name_suffix}. Online, tuned in, and ready to help."

        if any(marker in lowered for marker in ("can we talk", "could we talk", "i want to talk", "i need to talk", "chat with me")):
            return f"Of course{name_suffix}. Tell me what's on your mind."

        if re.search(r"\b(i feel|i'm feeling|i am feeling|i'm stuck|i am stuck|i feel stuck)\b", lowered):
            return f"I'm here with you{name_suffix}. Tell me what's going on, and we'll untangle it one step at a time."

        if "rate yourself" in lowered:
            return "I measure myself by how reliably I help you. If I'm accurate, fast, and useful, I'm doing well."

        if any(marker in lowered for marker in ("what do you remember about me", "what do you know about me", "what is my profile")):
            if boss_profile_summary:
                return f"Here is what I remember{name_suffix}: {boss_profile_summary}."
            return f"I do not have much saved yet{name_suffix}. Tell me facts with phrases like remember that, my goal is, or I am building."

        if "anything else" in lowered or "say anything else" in lowered:
            return "I'm ready for the next thing whenever you are."

        if "do you know about friday" in lowered or lowered in {"who are you", "what are you"}:
            return "I'm FRIDAY, your desktop assistant. I can handle local actions, search, files, reminders, system controls, and real conversation when you want to think something through."

        if lowered in {"what can you do", "what are your powers", "show your powers", "help", "help me"}:
            return (
                "I can open and switch apps, search Google, play and control YouTube, manage safe files, set reminders, "
                "check system status, help with WhatsApp messages, teach topics step by step, and talk through ideas with you. "
                "You can speak naturally, like: could you open Chrome, remind me in ten minutes, or help me understand this."
            )

        if lowered.startswith(("where can i open", "where is", "where did you create")):
            file_path = resolver_memory.get("last_file_path") or metadata.get("last_file_path")
            file_name = resolver_memory.get("last_file_name") or metadata.get("last_file_name")
            if file_path and file_name:
                return f"You can find {file_name} at {file_path}."

        return None

    def _offline_conversation_response(
        self,
        *,
        user_text: str,
        context_anchor: dict[str, Any],
        error: str,
    ) -> str:
        lowered = user_text.lower().strip(" .!?")
        metadata = context_anchor.get("metadata") or {}
        preferred_name = self._clean_name(metadata.get("preferred_name"))
        name_suffix = f", {preferred_name}" if preferred_name else ""
        service_note = self._service_note(error)

        if "apple" in lowered and any(word in lowered for word in ("healthy", "health", "good")):
            return (
                f"Quick answer{name_suffix}: apples are healthy because they give you fiber, water, "
                "vitamin C, and plant compounds that support digestion and heart health. "
                "They are not magic, but as a daily fruit they are a solid, simple choice. "
                f"{service_note}"
            )

        if any(marker in lowered for marker in ("i feel", "i'm feeling", "i am feeling", "stuck")):
            return (
                f"I'm here{name_suffix}. Tell me the messy version first; you do not have to make it perfect. "
                "Then I can help you turn it into one clear next step. "
                f"{service_note}"
            )

        if lowered.startswith(("why ", "what do you think why ")):
            subject = lowered.removeprefix("what do you think ").removeprefix("why ").strip()
            if subject:
                return (
                    f"My quick take{name_suffix}: {subject} probably needs a cause-and-effect answer, "
                    "so I would look at the main reason, the evidence, and one real example. "
                    f"{service_note}"
                )

        if lowered.startswith(("what ", "how ", "who ", "which ", "explain", "tell me", "teach")):
            return (
                f"I want to answer that properly{name_suffix}, but my cloud conversation model is blocked right now. "
                "I can still open apps, search Google, play YouTube, manage files, and handle system controls. "
                f"{service_note}"
            )

        if "what can you do" in lowered or "your powers" in lowered or lowered == "help":
            return (
                "Even in local mode I can open apps, search, play YouTube, work with safe files, reminders, system status, and simple conversation. "
                "With a working Groq key, I can become much more natural for teaching, planning, and open-ended talk. "
                f"{service_note}"
            )

        return (
            f"I'm listening{name_suffix}. I can still talk in simple local mode, but deeper conversation needs Groq working again. "
            f"{service_note}"
        )

    def _service_note(self, error: str) -> str:
        lowered = error.lower()
        if "organization is restricted" in lowered or "organization_restricted" in lowered:
            return "The Groq key in .env is blocked with organization_restricted, so replace it with an unrestricted key for real conversational replies."
        return "The cloud conversation request failed, so this is my local fallback."

    def _extract_preferred_name(self, user_text: str) -> str | None:
        patterns = (
            r"\bmy name is\s+(?P<name>[a-zA-Z][a-zA-Z .'-]{1,40})$",
            r"\bcall me\s+(?P<name>[a-zA-Z][a-zA-Z .'-]{1,40})$",
        )
        for pattern in patterns:
            match = re.search(pattern, user_text.strip(), flags=re.IGNORECASE)
            if match:
                return self._clean_name(match.group("name"))
        return None

    def _clean_name(self, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", " ", str(value)).strip(" .,!?:;\"'")
        if not cleaned or len(cleaned) > 40:
            return None
        stop_phrases = ("please", "thanks", "thank you")
        lowered = cleaned.lower()
        for phrase in stop_phrases:
            if lowered.endswith(f" {phrase}"):
                cleaned = cleaned[: -len(phrase)].strip()
                lowered = cleaned.lower()
        return cleaned.title() if cleaned.islower() else cleaned

    def _direct_style_reply(self, lowered: str) -> str | None:
        if any(marker in lowered for marker in ("be more concise", "short answers", "keep it short", "reply shorter")):
            return "Got it. I'll keep my replies tighter."
        if any(marker in lowered for marker in ("give more detail", "explain more", "more detailed", "go deeper")):
            return "Got it. I'll give you more depth when the topic needs it."
        if any(marker in lowered for marker in ("talk casually", "be friendly", "more conversational", "more human")):
            return "Absolutely. I'll keep it more natural, friendly, and easy to talk to."
        return None

    def _clarification_response(
        self,
        *,
        user_text: str,
        question: str,
        recent_context: list[dict[str, Any]],
        context_anchor: dict[str, Any],
    ) -> str:
        if self.groq_client is None:
            return self._style(question)
        if context_anchor.get("current_mode") == TEACHING_MODE and context_anchor.get("continuous_mode"):
            return self._style(question)

        context_lines: list[str] = []
        for item in recent_context[-5:]:
            context_lines.append(
                f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}"
            )
        context_blob = "\n---\n".join(context_lines) if context_lines else "No recent context."
        try:
            text = self.groq_client.complete_text(
                system_prompt=(
                    "You are FRIDAY, a smart, concise, helpful assistant. "
                    "Ask the provided clarification in natural spoken English. "
                    "Keep it to one short sentence and do not add extra options unless needed."
                ),
                user_prompt=(
                    f"Recent context:\n{context_blob}\n\n"
                    f"User said: {user_text}\n"
                    f"Clarification to ask: {question}"
                ),
                temperature=0.25,
                max_tokens=50,
            )
            return text or self._style(question)
        except Exception:
            return self._style(question)
