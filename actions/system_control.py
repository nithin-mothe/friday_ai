from __future__ import annotations

import subprocess

from utils.helpers import clamp
from utils.logger import get_logger


logger = get_logger()


class SystemControl:
    def set_volume(self, value: int | float | None) -> dict[str, str]:
        if value is None:
            return {"error": "No volume level was provided."}
        level = int(clamp(int(value), 0, 100))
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
            logger.exception("Failed to set system volume.")
            return {"error": f"Failed to set volume: {exc}"}

    def change_brightness(self, value: int | float | None) -> dict[str, str]:
        if value is None:
            return {"error": "No brightness level was provided."}
        level = int(clamp(int(value), 10, 100))
        try:
            import screen_brightness_control as sbc

            sbc.set_brightness(level)
            logger.info("Screen brightness set to %s%%", level)
            return {"message": f"Brightness set to {level}%."}
        except Exception as exc:
            logger.exception("Failed to set screen brightness.")
            return {"error": f"Failed to set brightness: {exc}"}

    def shutdown(self) -> dict[str, str]:
        try:
            subprocess.Popen(["shutdown", "/s", "/t", "30"])
            logger.warning("System shutdown scheduled.")
            return {"message": "Shutdown scheduled for 30 seconds from now."}
        except Exception as exc:
            logger.exception("Failed to schedule shutdown.")
            return {"error": f"Failed to schedule shutdown: {exc}"}

    def restart(self) -> dict[str, str]:
        try:
            subprocess.Popen(["shutdown", "/r", "/t", "30"])
            logger.warning("System restart scheduled.")
            return {"message": "Restart scheduled for 30 seconds from now."}
        except Exception as exc:
            logger.exception("Failed to schedule restart.")
            return {"error": f"Failed to schedule restart: {exc}"}
