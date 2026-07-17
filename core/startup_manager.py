from __future__ import annotations

import shutil
from pathlib import Path

from config.constants import PROJECT_ROOT


class StartupManager:
    def __init__(self, *, project_root: Path = PROJECT_ROOT) -> None:
        self.project_root = project_root
        self.startup_dir = (
            Path.home()
            / "AppData"
            / "Roaming"
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
        )
        self.shortcut_path = self.startup_dir / "FRIDAY_START.bat"

    def enable(self) -> dict[str, str]:
        launcher = self.project_root / "START_FRIDAY.bat"
        if not launcher.exists():
            return {"error": f"Startup launcher is missing: {launcher}"}
        self.startup_dir.mkdir(parents=True, exist_ok=True)
        self.shortcut_path.write_text(
            f'@echo off\r\ncd /d "{self.project_root}"\r\nstart "" "{launcher}"\r\n',
            encoding="utf-8",
        )
        return {"message": "FRIDAY will start when Windows signs in."}

    def disable(self) -> dict[str, str]:
        if self.shortcut_path.exists():
            self.shortcut_path.unlink()
            return {"message": "FRIDAY startup launch is disabled."}
        return {"message": "FRIDAY startup launch was already disabled."}

    def status(self) -> dict[str, str]:
        state = "enabled" if self.shortcut_path.exists() else "disabled"
        launcher = shutil.which("python") or "python"
        return {"message": f"Windows startup is {state}. Python launcher detected as {launcher}."}
