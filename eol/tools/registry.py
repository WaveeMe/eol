"""Реестр инструментов Эола: декоратор @tool, get_all(), call()."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

try:  # контракт живёт в ядре
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover - ядро ещё не создано
    @dataclass
    class ToolResult:  # type: ignore[no-redef]
        ok: bool
        speech: str | None = None
        data: dict = field(default_factory=dict)

log = logging.getLogger(__name__)


@dataclass
class ToolSpec:
    name: str
    description: str
    params_schema: dict
    fast_patterns: list[str]
    func: Callable[..., ToolResult]


_TOOLS: dict[str, ToolSpec] = {}


def tool(name: str, description: str, params_schema: dict | None = None,
         fast_patterns: list[str] | None = None):
    def deco(func):
        _TOOLS[name] = ToolSpec(name, description, params_schema or
                                {"type": "object", "properties": {}},
                                list(fast_patterns or []), func)
        return func
    return deco


def get_all() -> dict[str, ToolSpec]:
    return dict(_TOOLS)


def call(name: str, /, **kwargs: Any) -> ToolResult:
    spec = _TOOLS.get(name)
    if spec is None:
        return ToolResult(ok=False, speech=f"Неизвестный инструмент: {name}.",
                          data={"error": "unknown_tool"})
    try:
        res = spec.func(**kwargs)
        if isinstance(res, ToolResult):
            return res
        return ToolResult(ok=True, speech=None, data={"result": res})
    except Exception as e:  # инструмент не должен ронять Эола
        log.exception("tool %s failed", name)
        return ToolResult(ok=False, speech="Не вышло.", data={"error": str(e)})
