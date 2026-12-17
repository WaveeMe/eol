import pytest
from eol.tools import weather
from eol.tools import registry


def _fake(url, params):
    if "geocoding" in url:
        return {"results": [{"name": "Казань", "latitude": 55.8, "longitude": 49.1}]}
    return {"current": {"temperature_2m": -5.2, "apparent_temperature": -11.0,
                        "weather_code": 71, "wind_speed_10m": 3}}


def test_wmo():
    assert weather.wmo_to_text(0) == "ясно"
    assert weather.wmo_to_text(95) == "гроза"
    assert "без описания" in weather.wmo_to_text(None)


def test_ok(monkeypatch):
    monkeypatch.setattr(weather, "_http_get_json", _fake)
    r = weather.get_weather("Казань")
    assert r.ok and "Казань" in r.speech and "небольшой снег" in r.speech
    assert "минус 5 градусов" in r.speech and "Ощущается" in r.speech


def test_default_city(monkeypatch):
    seen = []
    def f(url, params):
        seen.append(params.get("name"))
        return _fake(url, params)
    monkeypatch.setattr(weather, "_http_get_json", f)
    monkeypatch.setattr(weather, "_default_city", lambda: "Москва")
    weather.get_weather()
    assert seen[0] == "Москва"


def test_no_network(monkeypatch):
    def boom(url, params):
        raise weather.WeatherNetworkError("down")
    monkeypatch.setattr(weather, "_http_get_json", boom)
    r = weather.get_weather("X")
    assert not r.ok and r.data["error"] == "no_network"


def test_city_not_found(monkeypatch):
    monkeypatch.setattr(weather, "_http_get_json", lambda u, p: {})
    r = weather.get_weather("Ъъъ")
    assert not r.ok and r.data["error"] == "city_not_found"


def test_registered():
    assert "get_weather" in registry.get_all()


def test_fast_patterns_skip_city_queries(monkeypatch):
    from eol.brain import fast_router as fr
    monkeypatch.setattr(weather, "_http_get_json", _fake)
    monkeypatch.setattr(weather, "_default_city", lambda: "Москва")
    t = registry.get_all()["get_weather"]

    class Reg:
        def get_all(self): return [t]
        def call(self, name, **kw): return weather.get_weather(**kw)

    fr.set_registry(Reg())
    try:
        assert fr.route("какая погода").ok
        assert fr.route("скажи погоду").ok
        assert fr.route("какая сейчас температура").ok
        assert fr.route("какая погода в Казани") is None
        assert fr.route("погода в Москве") is None
        assert fr.route("какая температура видеокарты") is None
        assert fr.route("температура процессора") is None
    finally:
        fr.set_registry(None)
