import webbrowser
import pytest
from eol.tools import web


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(webbrowser, "open", lambda u: urls.append(u) or True)
    return urls


def test_open_known(opened):
    r = web.open_website("ютуб")
    assert r.ok and opened == ["https://www.youtube.com"]


def test_open_domain(opened):
    web.open_website("example.com/a")
    assert opened == ["https://example.com/a"]


def test_open_bad(opened):
    assert not web.open_website("просто слова").ok and not opened


def test_search_google_quote(opened):
    r = web.web_search("погода в Москве & ветер", open_browser=True)
    assert r.ok and r.speech == "Открыл."
    assert opened[0] == "https://www.google.com/search?q=" + "%D0%BF%D0%BE%D0%B3%D0%BE%D0%B4%D0%B0%20%D0%B2%20%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B5%20%26%20%D0%B2%D0%B5%D1%82%D0%B5%D1%80"


def test_search_youtube(opened):
    r = web.web_search("кошки", "ютуб")
    assert "youtube.com/results?search_query=" in opened[0] and r.data["engine"] == "youtube"


def test_search_empty(opened):
    assert not web.web_search(" ").ok


def test_search_background_fetch(monkeypatch):
    monkeypatch.setattr(web, "_fetch_web_results", lambda q, max_results=4: [
        {"title": "Эверест", "snippet": "Высота 8848 м.", "source": "wikipedia"}
    ])
    r = web.web_search("высота эвереста")
    assert r.ok and r.speech is None
    assert r.data["results"][0]["snippet"] == "Высота 8848 м."

    monkeypatch.setattr(web, "_fetch_web_results", lambda q, max_results=4: [])
    r_fail = web.web_search("ничего_не_найдено")
    assert not r_fail.ok and r_fail.speech == "Не нашёл в интернете."


@pytest.fixture(autouse=True)
def _fresh_cache():
    web.clear_cache()


@pytest.mark.parametrize("text", [
    "курс доллара", "сколько стоит айфон 17", "какие новости", "что такое фотосинтез", "кто такой Гагарин",
    "кто написал Войну и мир", "скажи мне пожалуйста какая высота Эвереста", "какое население Японии",
    "найди в интернете рецепт борща", "загугли расписание поездов"])
def test_needs_search_yes(text):
    assert web.needs_search(text)


@pytest.mark.parametrize("text", [
    "привет как дела", "сделай громкость 30", "какая погода", "открой браузер", "что такое 2+2",
    "а когда он родился", "что ты умеешь", "найди видео на ютубе в интернете", "который час", ""])
def test_needs_search_no(text):
    assert web.needs_search(text) is None


def test_followup_search():
    assert web.followup_search("а когда он родился", "кто такой Юрий Гагарин") == "юрий гагарин когда родился"
    assert web.followup_search("а когда он родился", "привет") is None


def test_offline_vs_not_found(monkeypatch):
    def down(*a, **k):
        raise web.requests.ConnectionError("offline")

    monkeypatch.setattr(web.requests, "get", down)
    r = web.web_search("высота эвереста")
    assert not r.ok and r.speech == web.OFFLINE
    r = web.web_search("курс доллара")
    assert not r.ok and r.speech == web.OFFLINE


def test_overall_deadline(monkeypatch):
    import time
    monkeypatch.setattr(web, "OVERALL_TIMEOUT", 0.2)
    monkeypatch.setattr(web, "_search_wikipedia", lambda q, n: time.sleep(1) or [])
    monkeypatch.setattr(web, "_search_bing_news", lambda q, n: [{"title": "t", "snippet": "s"}])
    t = time.monotonic()
    assert web.web_search("высота эвереста").ok
    assert time.monotonic() - t < 0.8


def test_cache(monkeypatch):
    calls = []
    monkeypatch.setattr(web, "_fetch_web_results",
                        lambda q, max_results=4: calls.append(q) or [{"title": "t", "snippet": "s"}])
    web.web_search("Высота Эвереста")
    web.web_search("высота эвереста?")
    assert len(calls) == 1


def test_currency_speech(monkeypatch):
    xml = ('<ValCurs Date="09.12.2026"><Valute><CharCode>USD</CharCode><Nominal>1</Nominal>'
           '<Value>83,8000</Value></Valute></ValCurs>').encode()
    monkeypatch.setattr(web, "_get", lambda *a, **k: type("R", (), {"content": xml})())
    r = web.web_search("курс доллара")
    assert r.speech == "Доллар — 83,80 рубля, по курсу Центробанка на 9 декабря."
