from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config.settings import settings


JSON_BLOCK_PATTERN = re.compile(r"\{.*\}", re.DOTALL)


def clamp(value: int | float, lower: int | float, upper: int | float) -> int | float:
    return max(lower, min(value, upper))


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_json_object(text: str) -> dict[str, Any]:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        candidate = candidate.replace("json", "", 1).strip()
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = JSON_BLOCK_PATTERN.search(text)
    if not match:
        raise ValueError("No JSON object found in model response.")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("Parsed JSON is not an object.")
    return parsed


def safe_resolve_path(user_path: str) -> Path:
    raw_path = Path(user_path.strip().strip("\"'"))
    resolved = raw_path.expanduser()
    if not resolved.is_absolute():
        resolved = (Path.cwd() / resolved).resolve()
    else:
        resolved = resolved.resolve()

    allowed_roots = [root.resolve() for root in settings.safe_file_roots]
    if not any(
        resolved == root or root in resolved.parents
        for root in allowed_roots
    ):
        allowed = ", ".join(str(root) for root in allowed_roots)
        raise PermissionError(f"Path '{resolved}' is outside allowed roots: {allowed}")
    return resolved


def summarize_bytes(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024


def safe_json_dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
