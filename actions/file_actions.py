from __future__ import annotations

from pathlib import Path

from config.settings import settings
from utils.helpers import safe_resolve_path


class FileActions:
    def create_file(self, path: str | None, content: str | None = None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        target = safe_resolve_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content or "", encoding="utf-8")
        return {"message": f"Created {target.name}."}

    def read_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        target = safe_resolve_path(path)
        if not target.exists():
            return {"error": f"File not found: {target}"}
        if target.is_dir():
            return {"error": f"{target} is a directory, not a file."}
        text = target.read_text(encoding="utf-8")
        if len(text) > settings.max_file_read_chars:
            text = text[: settings.max_file_read_chars] + "... [truncated]"
        return {"message": f"Here's what I found in {target.name}: {text}"}

    def delete_file(self, path: str | None) -> dict[str, str]:
        if not path:
            return {"error": "No file path was provided."}
        target = safe_resolve_path(path)
        if not target.exists():
            return {"error": f"File not found: {target}"}
        if target.is_dir():
            return {"error": "Deleting directories is not supported from voice commands."}
        target.unlink()
        return {"message": f"Deleted {target.name}."}
