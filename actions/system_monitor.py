from __future__ import annotations

from pathlib import Path

import psutil

from utils.helpers import summarize_bytes
from utils.logger import get_logger


logger = get_logger()


class SystemMonitor:
    def get_system_info(self) -> dict[str, str]:
        try:
            battery = psutil.sensors_battery()
            ram = psutil.virtual_memory()
            disk_root = Path.home().anchor or "C:\\"
            disk = psutil.disk_usage(disk_root)
        except Exception as exc:
            logger.exception("Failed to collect system information.")
            return {"error": f"Failed to read system information: {exc}"}

        battery_text = (
            f"Battery is at {battery.percent:.0f}% and {'charging' if battery.power_plugged else 'not charging'}."
            if battery
            else "Battery information is unavailable."
        )
        message = (
            f"{battery_text} RAM usage is {ram.percent:.0f}% of {summarize_bytes(ram.total)}. "
            f"Disk usage is {disk.percent:.0f}% of {summarize_bytes(disk.total)}."
        )
        logger.info("System information collected successfully.")
        return {"message": message}
