import sqlite3
import pytest
from eol.tools import memory_tools as m


@pytest.fixture(autouse=True)
def db(monkeypatch, tmp_path):
    p = tmp_path / "t.db"
    monkeypatch.setattr(m, "_get_conn", lambda: sqlite3.connect(p))


def test_remember_recall():
    assert m.remember("меня зовут Иван.").ok
    r = m.recall()
    assert r.data["facts"] == ["меня зовут Иван"]
    assert "Иван" in r.speech


def test_duplicate():
    m.remember("я люблю чай")
    assert m.remember("Я люблю чай").data.get("duplicate")
    assert len(m.recall().data["facts"]) == 1


def test_empty_recall():
    assert m.recall().data["facts"] == []
    assert m.get_facts_for_prompt() == ""


def test_prompt():
    m.remember("мой кот Барсик")
    assert "- мой кот Барсик" in m.get_facts_for_prompt()


def test_forget_fuzzy():
    m.remember("мой кот Барсик")
    m.remember("я живу в Казани")
    assert m.forget("про кота барсика").ok
    assert m.recall().data["facts"] == ["я живу в Казани"]


def test_forget_missing():
    m.remember("я живу в Казани")
    assert not m.forget("квантовая хромодинамика").ok


def test_real_db_get_conn_not_closed(tmp_path, monkeypatch):
    from eol.storage import db as storage_db
    storage_db.set_db_path(str(tmp_path / "shared.db"))
    monkeypatch.setattr(m, "_get_conn", storage_db.get_conn)
    try:
        assert m.remember("люблю кофе").ok
        assert m.recall().data["facts"] == ["люблю кофе"]
        assert m.forget("кофе").ok
        assert storage_db.get_conn().execute("SELECT 1").fetchone()[0] == 1
    finally:
        storage_db.set_db_path(None)
