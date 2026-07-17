from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import psutil

from core.entity_resolver import EntityResolver
from utils.logger import get_logger


logger = get_logger()


class AppControl:
    def __init__(self) -> None:
        self.entity_resolver = EntityResolver()

    def open_app(self, target: str | None) -> dict[str, str]:
        if not target:
            return {"error": "No application target was provided."}

        app_name = self._normalize_target(target)
        if not app_name:
            return {"error": f"I cannot open '{target}' safely."}
        logger.info("App launch requested for target=%s normalized=%s", target, app_name)

        for attempt in range(1, 3):
            try:
                if app_name == "chrome":
                    return self._open_chrome()
                if app_name == "vscode":
                    return self._open_vscode()
                if app_name == "explorer":
                    subprocess.Popen(["explorer.exe"], shell=False)
                    return {"message": "Opening File Explorer."}
                if app_name == "notepad":
                    subprocess.Popen(["notepad.exe"], shell=False)
                    return {"message": "Opening Notepad."}
            except Exception as exc:
                logger.warning("App open attempt %s failed for target=%s: %s", attempt, app_name, exc)
                if attempt == 2:
                    logger.exception("Failed to open application target=%s", app_name)
                    return {"error": f"Failed to open {target}: {exc}"}
                time.sleep(0.4)

        return {"error": f"I can't open '{target}' yet."}

    def list_running_apps(self) -> dict[str, str]:
        try:
            names: set[str] = set()
            for process in psutil.process_iter(["name"]):
                name = process.info.get("name")
                if not name:
                    continue
                cleaned = name.removesuffix(".exe")
                if cleaned.lower() in {"system", "registry", "idle"}:
                    continue
                names.add(cleaned)
            top_names = sorted(names)[:15]
            if not top_names:
                return {"message": "I could not find any user-facing running apps."}
            return {"message": "Running apps include " + ", ".join(top_names) + "."}
        except Exception as exc:
            logger.exception("Failed to list running apps.")
            return {"error": f"Failed to read running apps: {exc}"}

    def close_app(self, target: str | None) -> dict[str, str]:
        if not target:
            return {"error": "No application target was provided."}
        app_name = self._normalize_target(target)
        if not app_name:
            return {"error": f"I cannot close '{target}' safely."}
        matched = self._matching_processes(app_name)
        if not matched:
            fallback_closed = self._taskkill(app_name)
            if fallback_closed:
                return {"message": f"Closed {app_name}."}
            return {"error": f"I could not find a running {target} process."}
        for attempt in range(1, 3):
            try:
                for process in matched:
                    process.terminate()
                gone, alive = psutil.wait_procs(matched, timeout=3)
                for process in alive:
                    process.kill()
                logger.warning("Closed app target=%s processes=%s", app_name, len(matched))
                if self._matching_processes(app_name):
                    raise RuntimeError("Process still appears to be running after terminate/kill.")
                return {"message": f"Closed {app_name}."}
            except Exception as exc:
                logger.warning("Close app attempt %s failed for target=%s: %s", attempt, app_name, exc)
                if attempt == 2:
                    if self._taskkill(app_name):
                        return {"message": f"Closed {app_name}."}
                    return {"error": f"Failed to close {target}: {exc}"}
        if self._taskkill(app_name):
            return {"message": f"Closed {app_name}."}
        return {"error": f"Failed to close {target}."}

    def switch_app(self, target: str | None) -> dict[str, str]:
        if not target:
            return {"error": "No application target was provided."}
        app_name = self._normalize_target(target)
        if not app_name:
            return {"error": f"I cannot switch to '{target}' safely."}
        if not self._matching_processes(app_name):
            return self.open_app(app_name)
        try:
            import win32com.client  # type: ignore

            shell = win32com.client.Dispatch("WScript.Shell")
            title = (
                "Chrome"
                if app_name == "chrome"
                else "Visual Studio Code"
                if app_name == "vscode"
                else "Notepad"
                if app_name == "notepad"
                else target
            )
            if shell.AppActivate(title):
                return {"message": f"Switched to {target}."}
            return self.open_app(app_name)
        except Exception as exc:
            logger.exception("Failed to switch app target=%s", target)
            fallback = self.open_app(app_name)
            if fallback.get("error"):
                return {"error": f"Failed to switch to {target}: {exc}"}
            return {"message": f"I brought {target} forward if Windows allowed it."}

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
        return self.entity_resolver.normalize_app(target) or ""

    def _matching_processes(self, app_name: str) -> list[psutil.Process]:
        process_markers = {
            "chrome": ("chrome",),
            "vscode": ("code",),
            "explorer": ("explorer",),
            "notepad": ("notepad",),
        }
        markers = process_markers.get(app_name, (app_name,))
        matches: list[psutil.Process] = []
        for process in psutil.process_iter(["name"]):
            try:
                name = str(process.info.get("name") or "").lower().removesuffix(".exe")
                if any(marker in name for marker in markers):
                    matches.append(process)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return matches

    def _taskkill(self, app_name: str) -> bool:
        image_name_map = {
            "chrome": "chrome.exe",
            "vscode": "Code.exe",
            "explorer": "explorer.exe",
            "notepad": "notepad.exe",
        }
        image_name = image_name_map.get(app_name, f"{app_name}.exe")
        for attempt in range(1, 3):
            try:
                completed = subprocess.run(
                    ["taskkill", "/IM", image_name, "/F"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if completed.returncode == 0:
                    logger.warning("taskkill closed app_name=%s image=%s", app_name, image_name)
                    return True
                logger.warning(
                    "taskkill attempt %s failed for app_name=%s image=%s stdout=%s stderr=%s",
                    attempt,
                    app_name,
                    image_name,
                    completed.stdout.strip(),
                    completed.stderr.strip(),
                )
            except Exception as exc:
                logger.warning("taskkill attempt %s raised for app_name=%s: %s", attempt, app_name, exc)
            time.sleep(0.2)
        return False
