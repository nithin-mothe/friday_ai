from __future__ import annotations

from typing import Any

from integrations.groq_client import GroqClient


class ResponseGenerator:
    def __init__(
        self,
        personality_mode: str = "normal",
        groq_client: GroqClient | None = None,
    ) -> None:
        self.personality_mode = personality_mode
        self.groq_client = groq_client

    def generate(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        action_result: dict[str, Any],
        recent_context: list[dict[str, Any]] | None = None,
    ) -> str:
        if action_result.get("error"):
            return self._error_response(action_result["error"])
        if action_result.get("follow_up"):
            return str(action_result["follow_up"])
        if intent_data.get("intent") == "cancel_action":
            return self._style("Canceled.")
        if action_result.get("conversation_mode"):
            return self._conversation_response(
                user_text=user_text,
                intent_data=intent_data,
                recent_context=recent_context or [],
            )

        message = action_result.get("message") or "Done."
        return self._style(str(message))

    def clarification(self, question: str | None) -> str:
        return self._style(question or "I need a little more detail before I act.")

    def low_confidence(self) -> str:
        return self._style("I'm not fully sure what you want. Please say it again a bit more clearly.")

    def _error_response(self, error: str) -> str:
        if self.personality_mode == "sass":
            return f"That did not go to plan. {error}"
        return f"I hit a problem: {error}"

    def _style(self, text: str) -> str:
        if self.personality_mode != "sass":
            return text
        replacements = {
            "Done.": "Done. Efficient, as always.",
            "Canceled.": "Canceled. Crisis neatly avoided.",
        }
        return replacements.get(text, text)

    def _conversation_response(
        self,
        *,
        user_text: str,
        intent_data: dict[str, Any],
        recent_context: list[dict[str, Any]],
    ) -> str:
        if self.groq_client is None:
            return "I'm listening. Tell me what you'd like me to do."

        context_lines: list[str] = []
        for item in recent_context[-5:]:
            context_lines.append(
                f"User: {item.get('user_text', '')}\nAssistant: {item.get('assistant_text', '')}"
            )
        context_blob = "\n---\n".join(context_lines) if context_lines else "No recent context."

        personality = (
            "You are FRIDAY, a warm, articulate, capable desktop assistant with a lightly Jarvis-like tone."
            if self.personality_mode != "sass"
            else "You are FRIDAY, a concise desktop assistant with mild dry wit."
        )
        system_prompt = (
            f"{personality} Reply in natural spoken English. "
            "For explanation questions, tutoring requests, planning requests, or study help, give a direct useful answer first. "
            "Use 2 to 4 short spoken-friendly sentences, and include practical guidance when helpful. "
            "If the user asks for your opinion or identity, answer personally as FRIDAY. "
            "If they are unclear, ask one precise follow-up question. "
            "Do not mention internal tools, JSON, or intent classification."
        )
        user_prompt = (
            f"Recent conversation:\n{context_blob}\n\n"
            f"Detected intent: {intent_data.get('intent')}\n"
            f"Detected parameters: {intent_data.get('parameters')}\n"
            f"User said: {user_text}"
        )
        try:
            return self.groq_client.complete_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.5,
                max_tokens=120,
            )
        except Exception:
            return "I'm here with you. Tell me what you want me to open, search, play, or explain."
