from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from config.constants import APP_ALIASES
from utils.logger import get_logger


logger = get_logger()


class AppControl:
    def open_app(self, target: str | None) -> dict[str, str]:
        if not target:
            return {"error": "No application target was provided."}

        app_name = self._normalize_target(target)
        logger.info("App launch requested for target=%s normalized=%s", target, app_name)

        try:
            if app_name == "chrome":
                return self._open_chrome()
            if app_name == "vscode":
                return self._open_vscode()
            if app_name == "explorer":
                os.startfile(str(Path.home()))
                return {"message": "Opening File Explorer."}
        except Exception as exc:
            logger.exception("Failed to open application target=%s", app_name)
            return {"error": f"Failed to open {target}: {exc}"}

        return {"error": f"I can't open '{target}' yet."}

    def _open_chrome(self) -> dict[str, str]:
        chrome_candidates = [
            shutil.which("chrome"),
            shutil.which("chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        for candidate in chrome_candidates:
            if candidate and Path(candidate).exists():
                subprocess.Popen([candidate], shell=False)
                return {"message": "Opening Chrome."}
        subprocess.Popen(["cmd", "/c", "start", "", "chrome"], shell=False)
        return {"message": "Opening Chrome."}

    def _open_vscode(self) -> dict[str, str]:
        code_candidates = [
            shutil.which("code"),
            shutil.which("code.cmd"),
            os.path.expandvars(r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft VS Code\Code.exe"),
        ]
        for candidate in code_candidates:
            if candidate and Path(candidate).exists():
                subprocess.Popen([candidate], shell=False)
                return {"message": "Opening VS Code."}
        subprocess.Popen(["cmd", "/c", "start", "", "code"], shell=False)
        return {"message": "Opening VS Code."}

    def _normalize_target(self, target: str) -> str:
        lowered = target.lower().strip()
        for canonical, aliases in APP_ALIASES.items():
            if lowered == canonical or lowered in aliases:
                return canonical
        return lowered
