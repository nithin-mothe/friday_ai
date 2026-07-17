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

    def get_top_ram_app(self) -> dict[str, str]:
        try:
            top_process = None
            top_memory = 0
            for process in psutil.process_iter(["name", "memory_info"]):
                try:
                    memory_info = process.info.get("memory_info")
                    memory = int(memory_info.rss) if memory_info else 0
                    if memory > top_memory and process.info.get("name"):
                        top_process = process
                        top_memory = memory
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            if top_process is None:
                return {"message": "I could not determine which app is using the most RAM."}
            name = top_process.info.get("name") or "Unknown"
            return {"message": f"{name} is currently using the most RAM at {summarize_bytes(top_memory)}."}
        except Exception as exc:
            logger.exception("Failed to determine top RAM app.")
            return {"error": f"Failed to inspect memory usage: {exc}"}
