"""Инструменты tg_send / tg_read для реестра Эола."""
from __future__ import annotations

import logging

from eol.core.contracts import ToolResult
from eol.telegram.desktop_automation import TelegramDesktop, TelegramFocusError, TelegramNotFound
from eol.telegram.game_detect import is_game_running
from eol.telegram.inbox import inbox, normalize_contact_name
from eol.telegram.pending import PendingSend, dative
from eol.tools.registry import tool

log = logging.getLogger(__name__)

_desktop: TelegramDesktop | None = None


def _get_desktop() -> TelegramDesktop:
    global _desktop
    if _desktop is None:
        _desktop = TelegramDesktop()
    return _desktop


def _say(text: str) -> None:
    from eol.audio import tts
    tts.say(text)


def _emit(event: str, payload: dict) -> None:
    from eol.core.events import bus
    bus.emit(event, payload)


def _do_send(contact: str | None, text: str) -> None:
    _get_desktop().send_message(contact, text)


pending = PendingSend(send=_do_send, say=_say, emit=_emit)


def _llm(prompt: str) -> str:
    from eol.brain import llm
    return llm.complete(prompt)


REPHRASE_PROMPT = (
    "Перефразируй сообщение вежливо и красиво, сохрани смысл и от первого лица. "
    "Ответь только текстом сообщения, без кавычек и пояснений.\nСообщение: {text}")
SUMMARY_PROMPT = (
    "Кратко перескажи суть сообщений в одном-двух предложениях по-русски, "
    "укажи, кто что пишет.\n{messages}")


@tool(
    name="tg_send",
    description=("Отправить сообщение в Telegram. contact — имя получателя "
                 "(пусто = тому, кто написал последним). rephrase — переписать красиво/вежливо. "
                 "immediately — отправить сразу, даже во время игры («отправь сразу»)."),
    params_schema={
        "type": "object",
        "properties": {
            "contact": {"type": "string"},
            "text": {"type": "string"},
            "rephrase": {"type": "boolean"},
            "immediately": {"type": "boolean"},
        },
        "required": ["text"],
    },
    fast_patterns=[],
)
def tg_send(text: str, contact: str | None = None, rephrase: bool = False,
            immediately: bool = False) -> ToolResult:
    text = (text or "").strip()
    if not text:
        return ToolResult(False, "Что отправить?", {"error": "empty_text"})

    if contact:
        norm = normalize_contact_name(contact)
        target = inbox.resolve_contact(norm) or inbox.resolve_contact(contact) or norm
    else:
        target = inbox.last_sender()
        if not target:
            return ToolResult(False, "Кому ответить?", {"error": "no_contact"})

    if rephrase:
        try:
            out = _llm(REPHRASE_PROMPT.format(text=text)).strip()
            if out:
                text = out
        except Exception:
            log.exception("rephrase failed, sending as is")

    if not immediately and is_game_running():
        pending.start(target, text)
        return ToolResult(True, "Нажмите клавишу для отправки.",
                          {"pending": True, "contact": target, "text": text})

    try:
        _do_send(target, text)
    except TelegramFocusError:
        return ToolResult(False, "Не отправил: окно Telegram не открылось.",
                          {"error": "telegram_focus"})
    except TelegramNotFound:
        return ToolResult(False, "Telegram не найден.",
                          {"error": "telegram_not_found"})
    return ToolResult(True, f"Отправил {dative(target)}.",
                      {"contact": target, "text": text})


@tool(
    name="tg_read",
    description=("Прочитать непрочитанные сообщения Telegram (из уведомлений). "
                 "contact — только от этого человека. summarize — пересказать суть."),
    params_schema={
        "type": "object",
        "properties": {"contact": {"type": "string"}, "summarize": {"type": "boolean"}},
    },
    fast_patterns=[r"что мне написали", r"кто (мне )?написал"],
)
def tg_read(contact: str | None = None, summarize: bool = False) -> ToolResult:
    items = inbox.unread(contact)
    if not items:
        return ToolResult(True, "Нет сообщений.", {"messages": []})
    data = {"messages": [{"sender": n.sender, "text": n.text} for n in items]}
    if summarize:
        try:
            speech = _llm(SUMMARY_PROMPT.format(messages=inbox.format_for_llm(items))).strip()
        except Exception:
            log.exception("summarize failed, reading verbatim")
            speech = inbox.format_for_speech(items)
    else:
        speech = inbox.format_for_speech(items)
    inbox.mark_read(items)
    return ToolResult(True, speech, data)


@tool(
    name="tg_cancel",
    description="Отменить ожидающее отправки сообщение Telegram («отмена»).",
    params_schema={"type": "object", "properties": {}},
    fast_patterns=[r"^отмена$", r"отмени сообщение"],
)
def tg_cancel() -> ToolResult:
    if not pending.cancel(speak=False):
        return ToolResult(True, "Нечего отменять.")
    return ToolResult(True, "Отменено.")
