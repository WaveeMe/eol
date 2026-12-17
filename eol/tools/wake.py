"""Пробуждение ПК под будильник: задача Планировщика Windows с WakeToRun + проверка powercfg."""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from xml.sax.saxutils import escape

log = logging.getLogger(__name__)

TASK_PREFIX = "EolWake_"

WAKE_HINT = ("Чтобы будильник разбудил компьютер, в схеме электропитания нужно включить "
             "«Разрешить таймеры пробуждения». Могу включить.")


def _is_windows() -> bool:
    return sys.platform == "win32"


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    """Единственная точка запуска процессов — мокается в тестах."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                          encoding="oem" if _is_windows() else "utf-8", errors="replace")


def task_name(alarm_id) -> str:
    return f"{TASK_PREFIX}{alarm_id}"


def build_task_xml(when: datetime, command: str = "cmd.exe", arguments: str = "/c exit 0") -> str:
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Eol alarm wake</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <StartBoundary>{when.strftime('%Y-%m-%dT%H:%M:%S')}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>PT1M</ExecutionTimeLimit>
    <DeleteExpiredTaskAfter>PT1H</DeleteExpiredTaskAfter>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(command)}</Command><Arguments>{escape(arguments)}</Arguments></Exec></Actions>
</Task>
"""


def create_wake_task(alarm_id, when: datetime) -> bool:
    """Создать задачу, будящую ПК в момент `when`. False — если не Windows или ошибка."""
    if not _is_windows():
        return False
    xml = build_task_xml(when)
    path = None
    try:
        fd, path = tempfile.mkstemp(suffix=".xml")
        with os.fdopen(fd, "w", encoding="utf-16") as f:
            f.write(xml)
        r = _run(["schtasks", "/create", "/tn", task_name(alarm_id), "/xml", path, "/f"])
        ok = r.returncode == 0
        if not ok:
            log.warning("schtasks create failed: %s", r.stderr or r.stdout)
        return ok
    except Exception:
        log.exception("create_wake_task")
        return False
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


def delete_wake_task(alarm_id) -> bool:
    if not _is_windows():
        return False
    try:
        r = _run(["schtasks", "/delete", "/tn", task_name(alarm_id), "/f"])
        return r.returncode == 0
    except Exception:
        log.exception("delete_wake_task")
        return False


_HEX = re.compile(r"0x([0-9a-fA-F]{8})")


def check_wake_timers_enabled() -> bool | None:
    """True/False; None — не удалось определить. Значение 2 («только важные») считается включённым."""
    if not _is_windows():
        return None
    try:
        r = _run(["powercfg", "/query", "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE"])
    except Exception:
        return None
    if r.returncode != 0:
        return None
    vals = [int(m, 16) for m in _HEX.findall(r.stdout or "")]
    if len(vals) < 2:
        return None
    ac = vals[-2]  # последние два: переменный ток, батарея
    return ac != 0


def enable_wake_timers() -> bool:
    if not _is_windows():
        return False
    try:
        for flag in ("/setacvalueindex", "/setdcvalueindex"):
            r = _run(["powercfg", flag, "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE", "1"])
            if r.returncode != 0:
                return False
        return _run(["powercfg", "/setactive", "SCHEME_CURRENT"]).returncode == 0
    except Exception:
        log.exception("enable_wake_timers")
        return False


def wake_hint() -> str:
    return WAKE_HINT
