from __future__ import annotations

import subprocess
import time

from utils.helpers import clamp
from utils.logger import get_logger


logger = get_logger()


class SystemControl:
    def set_volume(self, value: int | float | None) -> dict[str, str]:
        if value is None:
            return {"error": "No volume level was provided."}
        level = int(clamp(int(value), 0, 100))
        for attempt in range(1, 3):
            try:
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                endpoint = interface.QueryInterface(IAudioEndpointVolume)
                endpoint.SetMasterVolumeLevelScalar(level / 100.0, None)
                logger.info("System volume set to %s%%", level)
                return {"message": f"Volume set to {level}%."}
            except Exception as exc:
                logger.warning("Volume set attempt %s failed: %s", attempt, exc)
                time.sleep(0.2)
        fallback = self._fallback_volume_keys(level)
        if fallback:
            return {"message": f"Volume adjusted toward {level}% using keyboard fallback."}
        return {"error": "Failed to set volume with both audio APIs and keyboard fallback."}

    def change_brightness(self, value: int | float | None) -> dict[str, str]:
        if value is None:
            return {"error": "No brightness level was provided."}
        level = int(clamp(int(value), 10, 100))
        for attempt in range(1, 3):
            try:
                import screen_brightness_control as sbc

                sbc.set_brightness(level)
                logger.info("Screen brightness set to %s%%", level)
                return {"message": f"Brightness set to {level}%."}
            except Exception as exc:
                logger.warning("Brightness attempt %s failed: %s", attempt, exc)
                time.sleep(0.2)
        return {"error": "Failed to set brightness after retrying the display API."}

    def shutdown(self) -> dict[str, str]:
        return self._run_shutdown_command(["shutdown", "/s", "/t", "30"], "Shutdown")

    def restart(self) -> dict[str, str]:
        return self._run_shutdown_command(["shutdown", "/r", "/t", "30"], "Restart")

    def _run_shutdown_command(self, command: list[str], label: str) -> dict[str, str]:
        for attempt in range(1, 3):
            try:
                subprocess.Popen(command)
                logger.warning("%s scheduled.", label)
                return {"message": f"{label} scheduled for 30 seconds from now."}
            except Exception as exc:
                logger.warning("%s attempt %s failed: %s", label, attempt, exc)
                time.sleep(0.2)
        return {"error": f"Failed to schedule {label.lower()} after retrying."}

    def _fallback_volume_keys(self, level: int) -> bool:
        try:
            import pyautogui  # type: ignore

            pyautogui.press("volumedown", presses=50, interval=0.01)
            presses = max(0, min(50, round(level / 2)))
            pyautogui.press("volumeup", presses=presses, interval=0.01)
            logger.info("Volume fallback used for level=%s", level)
            return True
        except Exception:
            logger.exception("Volume keyboard fallback failed.")
            return False
