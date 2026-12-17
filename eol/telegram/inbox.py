"""Входящие Telegram: поиск контакта, чтение, подготовка к пересказу."""
from __future__ import annotations

import difflib

from eol.telegram.notifications import Notification, NotificationBuffer, buffer

_YA_STEMS = {
    "ан", "тан", "ван", "кол", "пет", "ол", "кат", "юл", "жен", "наст",
    "ил", "дан", "кост", "сен", "фед", "тол", "сон", "люд", "вал", "гал",
    "лю", "кс", "сер", "вил",
}


def normalize_contact_name(name: str) -> str:
    """Грубое приведение имени из дательного падежа к именительному: Саше -> Саша, Ивану -> Иван."""
    raw = (name or "").strip()
    if not raw or " " in raw or len(raw) < 3:
        return raw
    low = raw.lower()
    if low.endswith("ии") and len(low) > 3:
        return raw[:-1] + "я"
    if low.endswith("ье") and len(low) > 3:
        return raw[:-1] + "я"
    if low.endswith("е"):
        stem = low[:-1]
        if stem in _YA_STEMS:
            return raw[:-1] + "я"
        return raw[:-1] + "а"
    if low.endswith("ию") and len(low) > 3:
        return raw[:-1] + "й"
    if low.endswith(("ею", "аю", "яю", "ою", "ую")) and len(low) > 3:
        return raw[:-1] + "й"
    if low.endswith("рю") and len(low) > 3:
        return raw[:-1] + "ь"
    if low.endswith("у") and low[-2] in "бвгджзклмнпрстфхцчшщ":
        return raw[:-1]
    return raw


class Inbox:
    def __init__(self, buf: NotificationBuffer | None = None) -> None:
        self.buf = buf or buffer

    def recent_contacts(self) -> list[str]:
        """Недавние отправители, свежие первыми, без повторов."""
        seen: list[str] = []
        for n in reversed(self.buf.all()):
            if n.sender not in seen:
                seen.append(n.sender)
        return seen

    def last_sender(self) -> str | None:
        n = self.buf.last()
        return n.sender if n else None

    def resolve_contact(self, name: str) -> str | None:
        """Самый похожий недавний контакт (порог ~60) или None."""
        name = name.strip()
        contacts = self.recent_contacts()
        if not name or not contacts:
            return None
        low = {c.lower(): c for c in contacts}
        if name.lower() in low:
            return low[name.lower()]
        # Строго: ошибка здесь — сообщение не тому человеку («Саша» != «Даша»).
        query = name.lower()
        for c_low, c in low.items():
            if query in c_low.split():
                return c
        best, best_score = None, 0.0
        for c_low, c in low.items():
            for part in [c_low, *c_low.split()]:
                if part[:1] != query[:1]:
                    continue
                score = difflib.SequenceMatcher(None, query, part).ratio()
                if score >= 0.74 and score > best_score:
                    best, best_score = c, score
        return best

    def unread(self, contact: str | None = None) -> list[Notification]:
        if contact:
            resolved = (self.resolve_contact(normalize_contact_name(contact))
                        or self.resolve_contact(contact))
            if not resolved:
                return []
            return self.buf.unread(resolved)
        return self.buf.unread()

    def mark_read(self, items: list[Notification]) -> None:
        self.buf.mark_read(items)

    @staticmethod
    def format_for_speech(items: list[Notification], limit: int = 5) -> str:
        return " ".join(f"{n.sender}: {n.text}." for n in items[-limit:])

    @staticmethod
    def format_for_llm(items: list[Notification]) -> str:
        return "\n".join(f"{n.sender}: {n.text}" for n in items)


inbox = Inbox()
