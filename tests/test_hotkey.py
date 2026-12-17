from eol.core.events import EventBus
from eol.input.hotkey import HotkeyStateMachine


class Clock:
    t = 100.0
    def __call__(self): return self.t
    def adv(self, s): self.t += s


def make(interceptors=None):
    clk, log, bus = Clock(), [], EventBus()
    bus.on("state_changed", lambda p: log.append(("state", p["state"])))
    bus.on("hotkey_press", lambda p: log.append(("press", p["kind"])))
    sm = HotkeyStateMachine(
        clock=clk, hold_ms=300, toggle_autostop_s=60, bus=bus,
        interceptors=interceptors if interceptors is not None else [],
        on_record_start=lambda: log.append("start"), on_record_stop=lambda: log.append("stop"),
        on_interrupt_speech=lambda: log.append("interrupt"),
        on_cancel_pending=lambda: log.append("cancel"), on_warmup=lambda: log.append("warmup"))
    return sm, clk, log


def test_hold():
    sm, clk, log = make()
    sm.key_down()
    assert log[:3] == ["start", ("state", "listening")][::-1] or "start" in log
    assert "warmup" in log
    clk.adv(0.35); sm.tick()
    assert ("press", "hold") in log
    clk.adv(1); sm.key_up()
    assert log.count("stop") == 1 and sm.assistant_state == "thinking"


def test_toggle_and_autostop():
    sm, clk, log = make()
    sm.key_down(); clk.adv(0.1); sm.key_up()
    assert "stop" not in log and ("press", "short") in log
    clk.adv(10); sm.tick()
    assert "stop" not in log
    sm.key_down(); sm.key_up()
    assert log.count("stop") == 1


def test_toggle_autostop_60s():
    sm, clk, log = make()
    sm.key_down(); clk.adv(0.1); sm.key_up()
    clk.adv(59); sm.tick(); assert "stop" not in log
    clk.adv(1.5); sm.tick(); assert log.count("stop") == 1
    sm.key_down(); sm.key_up()  # новый цикл, не двойной стоп
    assert log.count("start") == 2


def test_hold_stop_without_tick():
    sm, clk, log = make()
    sm.key_down(); clk.adv(0.5); sm.key_up()
    assert log.count("stop") == 1


def test_interceptor_absorbs_short():
    calls = []
    sm, clk, log = make([lambda k: calls.append(k) or True])
    sm.set_state("alarm")
    sm.key_down(); clk.adv(0.1); sm.key_up()
    assert calls == ["short"] and "start" not in log


def test_interceptor_ignored_when_idle():
    calls = []
    sm, clk, log = make([lambda k: calls.append(k) or True])
    sm.key_down()
    assert calls == [] and "start" in log


def test_pending_short_sent():
    sm, clk, log = make([lambda k: k == "short"])
    sm.set_state("pending_send")
    sm.key_down(); clk.adv(0.1); sm.key_up()
    assert "start" not in log


def test_pending_hold_new_command():
    sm, clk, log = make([lambda k: k == "short"])
    sm.set_state("pending_send")
    sm.key_down()
    assert "start" not in log
    clk.adv(0.35); sm.tick()
    assert "start" in log and ("press", "hold") in log
    clk.adv(1); sm.key_up()
    assert log.count("stop") == 1


def test_pending_short_not_absorbed_toggles():
    sm, clk, log = make([lambda k: False])
    sm.set_state("alarm")
    sm.key_down(); clk.adv(0.1); sm.key_up()
    assert "start" in log and "stop" not in log
    sm.key_down(); sm.key_up()
    assert "stop" in log


def test_interrupt_speech():
    sm, clk, log = make()
    sm.set_state("speaking")
    sm.key_down()
    assert log.index("interrupt") < log.index("start")


def test_pending_5min_cancel():
    sm, clk, log = make()
    sm.set_state("pending_send")
    clk.adv(299); sm.tick(); assert "cancel" not in log
    clk.adv(2); sm.tick()
    assert "cancel" in log and sm.assistant_state == "idle"


def test_bus_state_listened():
    clk, bus = Clock(), EventBus()
    sm = HotkeyStateMachine(clock=clk, bus=bus, interceptors=[])
    bus.emit("state_changed", {"state": "speaking"})
    assert sm.assistant_state == "speaking"


def test_key_repeat_ignored():
    sm, clk, log = make()
    sm.key_down(); sm.key_down(); sm.key_down()
    assert log.count("start") == 1


def test_mode_hold_and_toggle():
    clk, log, bus = Clock(), [], EventBus()
    sm_hold = HotkeyStateMachine(
        clock=clk, hold_ms=300, mode="hold", bus=bus, interceptors=[],
        on_record_start=lambda: log.append("start"), on_record_stop=lambda: log.append("stop"))
    sm_hold.key_down()
    clk.adv(0.05)  # короче hold_ms, но в режиме hold всё равно стопает на key_up
    sm_hold.key_up()
    assert log == ["start", "stop"]

    log.clear()
    sm_tog = HotkeyStateMachine(
        clock=clk, hold_ms=300, mode="toggle", bus=bus, interceptors=[],
        on_record_start=lambda: log.append("start"), on_record_stop=lambda: log.append("stop"))
    sm_tog.key_down()
    clk.adv(1.0)  # дольше hold_ms, но в режиме toggle не стопает на key_up
    sm_tog.key_up()
    assert log == ["start"]
    sm_tog.key_down(); sm_tog.key_up()
    assert log == ["start", "stop"]


def test_record_start_failure_rollback():
    from eol.input.hotkey import IDLE
    clk, bus = Clock(), EventBus()
    sm = HotkeyStateMachine(clock=clk, bus=bus, interceptors=[], on_record_start=lambda: False)
    sm.key_down()
    assert sm.phase == IDLE and sm._down is False


def test_listener_combo_and_rebind_rollback():
    import types
    from eol.input.hotkey import HotkeyListener
    hooks, unhooks = [], []
    pressed = set()

    def hook_key(k, cb, suppress=True):
        if k == "bad":
            raise RuntimeError("bad key")
        hooks.append(k)
        return k

    kb = types.SimpleNamespace(hook_key=hook_key, unhook=unhooks.append, is_pressed=lambda m: m in pressed)
    sm = HotkeyStateMachine(subscribe=False)
    lst = HotkeyListener(sm, key="ctrl+f9", suppress=True)
    lst._kb = kb
    lst._bind()
    assert hooks == ["f9"] and lst._modifiers == ["ctrl"]

    # без ctrl не срабатывает
    assert lst._callback(types.SimpleNamespace(event_type="down")) is True
    assert not sm._down
    # с ctrl срабатывает
    pressed.add("ctrl")
    assert lst._callback(types.SimpleNamespace(event_type="down")) is False
    assert sm._down
    lst._callback(types.SimpleNamespace(event_type="up"))
    assert not sm._down

    # откат при ошибке rebind
    try:
        lst.rebind("bad")
        assert False
    except RuntimeError:
        pass
    assert lst.key == "ctrl+f9" and hooks[-1] == "f9"


def test_both_alt_no_hook_and_single_alt_ignored():
    from eol.input.hotkey import HotkeyListener, VK_LMENU, VK_RMENU, normalize_hotkey
    assert normalize_hotkey("left alt+right alt") == "both alt"
    assert normalize_hotkey("both_alt") == "both alt"

    down_vks = set()
    log = []
    sm = HotkeyStateMachine(
        mode="hold", subscribe=False,
        on_record_start=lambda: log.append("start"),
        on_record_stop=lambda: log.append("stop"),
    )
    lst = HotkeyListener(sm, key="both alt", key_state_fn=lambda vk: vk in down_vks)
    lst.start()
    try:
        assert lst._kb is None and lst._handles == []

        # Только Left Alt (Alt+Tab и т.п.) -> не срабатывает
        down_vks.add(VK_LMENU)
        lst._poll_both_alt()
        assert not sm._down and log == []

        # Только Right Alt -> не срабатывает
        down_vks.clear()
        down_vks.add(VK_RMENU)
        lst._poll_both_alt()
        assert not sm._down and log == []

        # Оба Alt одновременно -> начинает запись
        down_vks.update({VK_LMENU, VK_RMENU})
        lst._poll_both_alt()
        assert lst._poll_down is True

        # Отпускание одного из Alt -> останавливает запись
        down_vks.discard(VK_RMENU)
        lst._poll_both_alt()
        assert lst._poll_down is False
    finally:
        lst.stop()
    assert log == ["start", "stop"]


def test_both_alt_rebind_switches_cleanly():
    import types
    from eol.input.hotkey import HotkeyListener
    hooks, unhooks = [], []
    kb = types.SimpleNamespace(
        hook_key=lambda k, cb, suppress=False: (hooks.append(k), k)[1],
        unhook=unhooks.append,
        is_pressed=lambda m: False,
    )
    sm = HotkeyStateMachine(subscribe=False)
    lst = HotkeyListener(sm, key="ctrl+f9", suppress=True)
    lst._kb = kb
    lst._bind()
    assert hooks == ["f9"]

    lst.rebind("both alt")
    assert unhooks == ["f9"] and lst._both_alt is True and lst._handles == []

    lst.rebind("ctrl+f9")
    assert lst._both_alt is False and hooks[-2:] == ["f9", "f9"]
