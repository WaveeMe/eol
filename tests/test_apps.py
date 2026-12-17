import pytest

from eol.tools import apps


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    apps.set_db_path(str(tmp_path / "t.db"))
    sm = tmp_path / "sm" / "Games"
    sm.mkdir(parents=True)
    (sm / "Notepad Plus.lnk").write_text("")
    (tmp_path / "sm" / "Visual Studio Code.lnk").write_text("")
    (tmp_path / "sm" / "readme.txt").write_text("")
    apps.refresh_index([str(tmp_path / "sm")])
    calls = {"start": [], "url": [], "run": []}
    monkeypatch.setattr(apps, "_startfile", lambda p: calls["start"].append(p))
    monkeypatch.setattr(apps, "_open_url", lambda u: calls["url"].append(u))
    monkeypatch.setattr(apps, "_run", lambda c: calls["run"].append(c) or 0)
    yield calls
    apps.set_db_path(None)
    apps._index_cache = None


def test_index(tmp_path):
    idx = apps.build_start_index([str(tmp_path / "sm")])
    assert set(idx) == {"notepad plus", "visual studio code"}
    assert idx["notepad plus"].endswith("Notepad Plus.lnk")
    assert apps.build_start_index([str(tmp_path / "none")]) == {}


def test_normalize():
    assert apps.normalize("Открой  Телегу!") == "телегу"
    assert apps.normalize("Ёлка") == "елка"


@pytest.mark.parametrize("q,app", [("тг", "Telegram"), ("Открой телегу", "Telegram"),
                                   ("тегешечка", "Telegram"), ("стим", "Steam"),
                                   ("дээс", "Discord"), ("дискорд", "Discord")])
def test_builtin(q, app):
    assert apps.resolve(q)["target"] == app


def test_fuzzy():
    assert apps.resolve("телеграмм")["target"] == "Telegram"
    assert apps.resolve("дискордик")["target"] == "Discord"
    assert apps.resolve("notepad plas")["name"] == "notepad plus"
    assert apps.resolve("qqqzzz") is None
    assert apps.resolve("") is None


def test_std_folder():
    r = apps.resolve("открой загрузки")
    assert r["type"] == "folder" and r["target"].endswith("Downloads")


def test_shortcut_crud():
    sid = apps.save_shortcut("site", "youtube.com", ["ютуб", "ютубчик"])
    assert apps.resolve("ютубчик")["target"] == "youtube.com"
    apps.save_shortcut("site", "rutube.ru", ["ютуб"], id=sid)
    assert apps.list_shortcuts()[0]["target"] == "rutube.ru"
    assert apps.delete_shortcut(sid) and not apps.delete_shortcut(sid)
    assert apps.resolve("ютуб") is None
    with pytest.raises(ValueError):
        apps.save_shortcut("bad", "x", [])


def test_user_overrides_builtin():
    apps.save_shortcut("program", r"C:\x\Tele.exe", ["тг"])
    assert apps.resolve("тг")["target"].endswith("Tele.exe")


def test_open_site_folder_program(env):
    apps.save_shortcut("site", "youtube.com", ["ютуб"])
    apps.save_shortcut("folder", r"D:\Projects", ["проекты"])
    assert apps.open_target("ютуб").ok
    assert env["url"] == ["https://youtube.com"]
    apps.open_target("проекты")
    assert env["start"][-1] == r"D:\Projects"
    r = apps.open_target("visual studio code")
    assert r.ok and env["start"][-1].endswith("Visual Studio Code.lnk")
    r = apps.open_target("телегу")  # нет в индексе -> имя
    assert r.ok and env["start"][-1] == "Telegram"
    assert not apps.open_target("абракадабра").ok


def test_open_via_registry():
    from eol.tools import registry
    assert "open_target" in registry.get_all()
    assert registry.call("open_target", query="стим").ok


def test_close(env):
    r = apps.close_app("телега")
    assert r.ok and env["run"][-1] == ["taskkill", "/IM", "Telegram.exe", "/F"]
    r_obs = apps.close_app("обс студия")
    assert r_obs.ok and env["run"][-1] == ["taskkill", "/IM", "obs64.exe", "/F"]
    apps.save_shortcut("program", r"C:\a\my app.exe", ["майап"])
    apps.close_app("майап")
    assert env["run"][-1][2] == "my app.exe"
    assert not apps.close_app("загрузки").ok


def test_close_falls_back_to_window_close(monkeypatch):
    from eol.tools import windows
    from eol.core.contracts import ToolResult
    monkeypatch.setattr(windows, "window_close", lambda q: ToolResult(True, "Закрыл.") if q == "редактор" else ToolResult(False, "Окно не найдено."))
    assert apps.close_app("редактор").speech == "Закрыл."
    assert not apps.close_app("неизвестно_что").ok


def test_close_fail(monkeypatch):
    monkeypatch.setattr(apps, "_run", lambda c: 128)
    assert not apps.close_app("стим").ok


def test_add_shortcut_tool():
    assert apps.add_shortcut("folder", r"D:\P", ["проекты"]).ok
    assert not apps.add_shortcut("zzz", "x", []).ok


def test_real_db_get_conn_not_closed(tmp_path):
    from eol.storage import db as storage_db
    apps.set_db_path(None)
    storage_db.set_db_path(str(tmp_path / "shared_apps.db"))
    try:
        sid = apps.save_shortcut("site", "example.com", ["пример"])
        assert len(apps.list_shortcuts()) == 1
        assert apps.delete_shortcut(sid) is True
        assert storage_db.get_conn().execute("SELECT 1").fetchone()[0] == 1
    finally:
        storage_db.set_db_path(None)
