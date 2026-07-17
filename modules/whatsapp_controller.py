from __future__ import annotations

import json
import subprocess
import time
import urllib.parse
import webbrowser
from pathlib import Path

from config.constants import PROJECT_ROOT
from utils.logger import get_logger


logger = get_logger()


class WhatsAppController:
    def __init__(self, contacts_path: Path | None = None) -> None:
        self.contacts_path = contacts_path or PROJECT_ROOT / "data" / "contacts.json"
        self.auto_reply_enabled = False
        self.auto_reply_text = "I'm busy, will get back to you."

    def send_message(self, name: str | None, message: str | None = None) -> dict[str, str]:
        if not name:
            return {"error": "No WhatsApp contact was provided."}
        clean_name = self._normalize_name(name)
        phone = self._lookup_contact(clean_name)
        if not phone:
            return {"error": f"I do not have a WhatsApp number saved for {clean_name}."}
        text = (message or "").strip()
        if not text:
            return {"error": f"What should I send to {clean_name} on WhatsApp?"}
        url = f"https://web.whatsapp.com/send?phone={phone}&text={urllib.parse.quote(text)}&app_absent=0"
        for attempt in range(1, 3):
            try:
                self._open_url(url)
                self._submit_message()
                return {"message": f"Sending WhatsApp message to {clean_name}."}
            except Exception as exc:
                logger.warning("WhatsApp send attempt %s failed for contact=%s: %s", attempt, clean_name, exc)
                time.sleep(0.5)
        return {"error": f"Failed to send WhatsApp message to {clean_name}."}

    def reply_last_message(self, message: str | None = None) -> dict[str, str]:
        text = message or self.auto_reply_text
        for attempt in range(1, 3):
            try:
                self._open_url("https://web.whatsapp.com/")
                self._type_message(text)
                return {"message": "Reply sent to the active WhatsApp chat."}
            except Exception as exc:
                logger.warning("WhatsApp reply attempt %s failed: %s", attempt, exc)
                time.sleep(0.3)
        return {"error": "Failed to reply to the active WhatsApp chat."}

    def set_auto_reply(self, enabled: bool) -> dict[str, str]:
        self.auto_reply_enabled = enabled
        state = "on" if enabled else "off"
        return {"message": f"WhatsApp auto reply is {state}."}

    def auto_reply_tick(self) -> dict[str, str]:
        if not self.auto_reply_enabled:
            return {"message": "WhatsApp auto reply is off."}
        logger.info("WhatsApp auto reply tick triggered.")
        return self.reply_last_message(self.auto_reply_text)

    def _lookup_contact(self, name: str) -> str | None:
        try:
            if not self.contacts_path.exists():
                return None
            contacts = json.loads(self.contacts_path.read_text(encoding="utf-8"))
            if not isinstance(contacts, dict):
                return None
            normalized_contacts = {
                self._normalize_name(str(key)): str(value).strip()
                for key, value in contacts.items()
            }
            value = normalized_contacts.get(self._normalize_name(name))
            if value is None:
                return None
            return str(value).strip().lstrip("+")
        except Exception:
            logger.exception("Failed to read WhatsApp contacts.")
            return None

    def _normalize_name(self, name: str) -> str:
        return " ".join(name.strip().lower().strip(" .,!?;:").split())

    def _open_url(self, url: str) -> None:
        opened = webbrowser.open_new_tab(url)
        if not opened:
            try:
                subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
            except Exception:
                logger.exception("Failed to open WhatsApp URL: %s", url)
                raise
        time.sleep(3)

    def _submit_message(self) -> None:
        try:
            import pyautogui  # type: ignore

            pyautogui.press("tab", presses=8, interval=0.05)
            pyautogui.press("enter")
        except Exception:
            logger.warning("Could not navigate and submit WhatsApp Web message automatically.")
            raise

    def _type_message(self, text: str) -> None:
        try:
            import pyautogui  # type: ignore

            pyautogui.write(text, interval=0.01)
            pyautogui.press("enter")
        except Exception:
            logger.warning("Could not type WhatsApp reply automatically.")
            raise
