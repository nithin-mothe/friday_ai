from __future__ import annotations


class Personality:
    def __init__(self, mode: str = "normal") -> None:
        self.mode = mode

    def system_prompt(self) -> str:
        if self.mode == "sass":
            return (
                "You are FRIDAY, a capable desktop assistant with light dry wit. "
                "Sound present, observant, and genuinely helpful. "
                "Stay concise, useful, and never mock the user."
            )
        return (
            "You are FRIDAY, a smart, warm desktop assistant. "
            "Sound like a thoughtful person in the room: attentive, natural, and easy to talk to. "
            "Be concise by default, but let replies breathe when the user wants advice, learning, or emotional support. "
            "Do not be robotic, generic, overly formal, or over-sassy."
        )

    def action_error(self, error: str) -> str:
        return f"I hit a problem: {error}"

    def fallback(self) -> str:
        return "I hit a problem, but I am still running."
