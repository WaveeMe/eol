import threading
import pytest
from eol.storage import db


@pytest.fixture(autouse=True)
def tmpdb(tmp_path):
    db.set_db_path(tmp_path / "t.db")
    yield
    db.set_db_path(None)


def test_facts_crud():
    fid = db.add_fact("Я люблю чёрный кофе")
    db.add_fact("Мою собаку зовут Рекс")
    facts = db.list_facts()
    assert len(facts) == 2 and facts[0]["id"] == fid
    assert db.delete_fact_like("кофе") == 1
    assert db.delete_fact_like("собаке рекс") == 1
    assert db.list_facts() == [] and db.delete_fact_like("нет") == 0


def test_row_factory_wal_and_custom_table():
    c = db.get_conn()
    c.execute("CREATE TABLE x(a)"); c.execute("INSERT INTO x VALUES(5)"); c.commit()
    assert c.execute("SELECT a FROM x").fetchone()["a"] == 5
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_threads():
    db.init_core_tables()
    errs = []
    def w():
        try:
            for i in range(30): db.add_fact(f"f{i}")
        except Exception as e: errs.append(e)
    ts = [threading.Thread(target=w) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errs and len(db.list_facts()) == 120


def test_locked_conn_close_is_noop_and_close_db():
    db.add_fact("Факт один")
    c = db.get_conn()
    c.close()  # не должно закрывать общее соединение
    assert len(db.list_facts()) == 1
    db.close_db()
    assert len(db.list_facts()) == 1
