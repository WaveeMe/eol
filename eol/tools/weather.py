"""Погода через Open-Meteo (без ключа). Сеть вынесена в _http_get_json — её мокают в тестах."""
from __future__ import annotations

import json
import logging
import random
import urllib.parse
import urllib.request

try:
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import ToolResult  # type: ignore
from eol.tools.registry import tool

log = logging.getLogger(__name__)

GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_CITY = "Москва"
TIMEOUT_S = 6

WMO = {
    0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "изморозевый туман",
    51: "лёгкая морось", 53: "морось", 55: "сильная морось",
    56: "ледяная морось", 57: "сильная ледяная морось",
    61: "небольшой дождь", 63: "дождь", 65: "сильный дождь",
    66: "ледяной дождь", 67: "сильный ледяной дождь",
    71: "небольшой снег", 73: "снег", 75: "сильный снегопад", 77: "снежные зёрна",
    80: "небольшой ливень", 81: "ливень", 82: "сильный ливень",
    85: "небольшой снегопад", 86: "сильный снегопад",
    95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}


class WeatherNetworkError(Exception):
    pass


def wmo_to_text(code) -> str:
    try:
        return WMO.get(int(code), "погода без описания")
    except (TypeError, ValueError):
        return "погода без описания"


def _http_get_json(url: str, params: dict) -> dict:
    """Единственная точка выхода в сеть."""
    full = url + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(full, timeout=TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise WeatherNetworkError(str(e)) from e


def _default_city() -> str:
    try:
        from eol.core.config import load_config
        return load_config().get_path("weather.city", DEFAULT_CITY) or DEFAULT_CITY
    except Exception:
        return DEFAULT_CITY


def geocode(city: str) -> dict | None:
    data = _http_get_json(GEO_URL, {"name": city, "count": 1, "language": "ru", "format": "json"})
    res = data.get("results") or []
    return res[0] if res else None


def fetch_current(lat: float, lon: float) -> dict:
    data = _http_get_json(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "wind_speed_unit": "ms",
    })
    return data.get("current") or {}


def _deg(t: float) -> str:
    n = int(round(t))
    sign = "минус " if n < 0 else ""
    a = abs(n)
    if a % 10 == 1 and a % 100 != 11:
        w = "градус"
    elif a % 10 in (2, 3, 4) and a % 100 not in (12, 13, 14):
        w = "градуса"
    else:
        w = "градусов"
    return f"{sign}{a} {w}"


@tool("get_weather", "Погода на улице в городе (не температура ПК/GPU).",
      {"type": "object", "properties": {"city": {"type": "string"}}},
      fast_patterns=[r"^(?!.*\b(?:в|во)\s+\w+)(?!.*(?:видеокарт|гпу|gpu|видюх|процессор|цпу|cpu|проц|комп|пк|ноут|диск|ssd|hdd)).*(?:погод|какая (?:сейчас )?температура(?:\s+(?:на улице|за окном))?$)"])
def get_weather(city: str | None = None) -> ToolResult:
    city = (city or "").strip() or _default_city()
    try:
        place = geocode(city)
        if not place:
            return ToolResult(False, f"Город {city} не найден.", {"error": "city_not_found"})
        cur = fetch_current(place["latitude"], place["longitude"])
    except WeatherNetworkError as e:
        return ToolResult(False, "Нет сети.", {"error": "no_network", "detail": str(e)})
    if "temperature_2m" not in cur:
        return ToolResult(False, "Ошибка погоды.", {"error": "bad_response"})
    temp = cur["temperature_2m"]
    desc = wmo_to_text(cur.get("weather_code"))
    name = place.get("name", city)
    speech = f"{name}: {desc}, {_deg(temp)}."
    feels = cur.get("apparent_temperature")
    if feels is not None and abs(feels - temp) >= 3:
        speech += f" Ощущается как {_deg(feels)}."
    wind = cur.get("wind_speed_10m")
    if wind is not None and wind >= 8:
        speech += f" Ветер сильный, {round(wind)} метров в секунду."
    return ToolResult(True, speech, {"city": name, "temp": temp, "feels_like": feels,
                                     "code": cur.get("weather_code"), "description": desc, "wind": wind})
