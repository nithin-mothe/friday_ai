from __future__ import annotations

from pathlib import Path
import os
import time

from config.settings import settings
from utils.helpers import safe_resolve_path
from utils.logger import get_logger


logger = get_logger()


class FileActions:
    def create_file(self, path: str | None, content: str | None = None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        try:
            target = safe_resolve_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.is_dir():
                return {"error": f"{target} is a directory, not a file."}
            target.write_text(content or "", encoding="utf-8")
            logger.info("Created file: %s", target)
            return {
                "message": f"Created {target.name}.",
                "path": str(target),
                "file_name": target.name,
            }
        except Exception as exc:
            logger.exception("Failed to create file from path=%s", path)
            return {"error": f"Failed to create file: {exc}"}

    def find_file(self, query: str | None, *, open_match: bool = False) -> dict[str, str]:
        if not query:
            return {"error": "No file search query was provided."}
        try:
            best = self._search_common_roots(query)
            if best is None:
                return {"message": f"I could not find a file matching {query}."}
            if open_match:
                return self._open_path(best)
            return {
                "message": f"Best match: {best.name} at {best}",
                "path": str(best),
                "file_name": best.name,
            }
        except Exception as exc:
            logger.exception("Failed to search file query=%s", query)
            return {"error": f"Failed to search files: {exc}"}

    def open_last_downloaded_file(self) -> dict[str, str]:
        downloads = Path.home() / "Downloads"
        try:
            files = [path for path in downloads.iterdir() if path.is_file()]
            if not files:
                return {"message": "I could not find any files in Downloads."}
            latest = max(files, key=lambda path: path.stat().st_mtime)
            return self._open_path(latest)
        except Exception as exc:
            logger.exception("Failed to open last downloaded file.")
            return {"error": f"Failed to open the last downloaded file: {exc}"}

    def read_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        try:
            target = safe_resolve_path(path)
            if not target.exists():
                return {"error": f"File not found: {target}"}
            if target.is_dir():
                return {"error": f"{target} is a directory, not a file."}
            text = target.read_text(encoding="utf-8")
            if len(text) > settings.max_file_read_chars:
                text = text[: settings.max_file_read_chars] + "... [truncated]"
            logger.info("Read file: %s", target)
            return {
                "message": f"Here's what I found in {target.name}: {text}",
                "path": str(target),
                "file_name": target.name,
            }
        except UnicodeDecodeError:
            logger.exception("Failed to read non-text file from path=%s", path)
            return {"error": "That file does not look like readable text."}
        except Exception as exc:
            logger.exception("Failed to read file from path=%s", path)
            return {"error": f"Failed to read file: {exc}"}

    def open_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        try:
            target = safe_resolve_path(path)
            if not target.exists():
                return {"error": f"File not found: {target}"}
            if target.is_dir():
                return {"error": f"{target} is a directory, not a file."}
            return self._open_path(target)
        except Exception as exc:
            logger.exception("Failed to open file from path=%s", path)
            return {"error": f"Failed to open file: {exc}"}

    def locate_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        try:
            target = safe_resolve_path(path)
            if not target.exists():
                return {"error": f"File not found: {target}"}
            if target.is_dir():
                return {"error": f"{target} is a directory, not a file."}
            return {
                "message": f"You can find {target.name} at {target}.",
                "path": str(target),
                "file_name": target.name,
            }
        except Exception as exc:
            logger.exception("Failed to locate file from path=%s", path)
            return {"error": f"Failed to locate file: {exc}"}

    def delete_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        try:
            target = safe_resolve_path(path)
            if not target.exists():
                return {"error": f"File not found: {target}"}
            if target.is_dir():
                return {"error": "Deleting directories is not supported from voice commands."}
            target.unlink()
            logger.warning("Deleted file: %s", target)
            return {
                "message": f"Deleted {target.name}.",
                "path": str(target),
                "file_name": target.name,
            }
        except Exception as exc:
            logger.exception("Failed to delete file from path=%s", path)
            return {"error": f"Failed to delete file: {exc}"}

    def _search_common_roots(self, query: str) -> Path | None:
        normalized_query = query.lower().strip(" .,!?")
        roots = [Path.home() / "Desktop", Path.home() / "Documents", Path.home() / "Downloads"]
        candidates: list[tuple[int, float, Path]] = []
        for root in roots:
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                name = path.name.lower()
                if normalized_query in name:
                    score = 100
                else:
                    query_parts = [part for part in normalized_query.split() if part]
                    score = sum(20 for part in query_parts if part in name)
                if score:
                    candidates.append((score, path.stat().st_mtime, path))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (-item[0], -item[1]))
        return candidates[0][2]

    def _open_path(self, path: Path) -> dict[str, str]:
        for attempt in range(1, 3):
            try:
                os.startfile(str(path))
                logger.info("Opened file path=%s", path)
                return {
                    "message": f"Opening {path.name}.",
                    "path": str(path),
                    "file_name": path.name,
                }
            except Exception as exc:
                logger.warning("Open file attempt %s failed for path=%s: %s", attempt, path, exc)
                time.sleep(0.2)
        return {"error": f"Failed to open {path.name}."}
