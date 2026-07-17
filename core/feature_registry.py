from __future__ import annotations


FEATURES: dict[str, list[str]] = {
    "open_apps": ["Chrome", "VS Code", "File Explorer"],
    "app_awareness": ["list running apps", "close an app", "switch to an app"],
    "search": ["Google search", "YouTube results", "local file search"],
    "system": ["volume", "brightness", "battery", "RAM", "disk", "top RAM app"],
    "file": ["create file", "read file", "open file", "locate file", "delete file", "find file", "open last downloaded file"],
    "reminders": ["create timed reminders", "list reminders"],
    "conversation": [
        "answer questions",
        "reason through topics",
        "teach step by step",
        "remember your name",
        "remember boss goals and project facts",
        "adapt reply style",
        "continue natural follow-ups",
    ],
    "trust": [
        "explicit confirmations for risky actions",
        "safe file roots",
        "local action audit trail",
    ],
    "command_center": [
        "holographic live dashboard",
        "running task monitor",
        "pause resume and temporary deactivation",
        "Windows startup helper",
    ],
}


class FeatureRegistry:
    def as_dict(self) -> dict[str, list[str]]:
        return {category: list(items) for category, items in FEATURES.items()}

    def describe_capabilities(self) -> str:
        return (
            "I can open and switch apps, search Google, play and control YouTube, manage safe files, "
            "create and list reminders, check battery RAM disk and top memory apps, handle WhatsApp messages, "
            "teach topics step by step, remember your name, boss goals and project facts, adapt my reply style, "
            "audit local actions, require confirmation for risky commands, and continue natural follow-ups. "
            "The command center shows what I am doing, how many tasks are running, recent failures, and what comes next. "
            "You can pause me, resume me, deactivate me for a few minutes, or enable startup launch. "
            "Talk to me normally: could you open Chrome, play lo-fi on YouTube, remind me in ten minutes, "
            "remember that this startup matters, or help me understand this project."
        )
