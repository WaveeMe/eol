"""Веб-инструменты: открыть сайт и поиск в интернете (фоновый + браузер).

Источники без ключей (проверены вживую): русская Википедия, Bing News RSS (новости с аннотациями),
Google News RSS (заголовки), курсы ЦБ РФ, CoinGecko (криптовалюта). DuckDuckGo отвечает капчей
на программные запросы, поэтому не используется.
"""
from __future__ import annotations

import html
import logging
import re
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

try:
    from eol.tools.registry import tool
    from eol.core.contracts import ToolResult
except Exception:  # pragma: no cover
    from eol.tools.registry import tool, ToolResult  # type: ignore

log = logging.getLogger(__name__)

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_WIKI_UA = "EolVoiceAssistant/1.0 (local desktop assistant) python-requests"

KNOWN_SITES = {
    "ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "гугл": "https://www.google.com", "google": "https://www.google.com",
    "яндекс": "https://ya.ru", "вк": "https://vk.com", "вконтакте": "https://vk.com",
    "телеграм": "https://web.telegram.org", "гитхаб": "https://github.com",
    "википедия": "https://ru.wikipedia.org", "почта": "https://mail.google.com",
}

SEARCH_URLS = {
    "google": "https://www.google.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
}
_ENGINE_ALIASES = {"гугл": "google", "google": "google", "ютуб": "youtube",
                   "youtube": "youtube", "youtub": "youtube"}

NOT_FOUND = "Не нашёл в интернете."
OFFLINE = "Не могу выйти в интернет. Проверьте подключение."


def normalize_url(target: str) -> str | None:
    t = (target or "").strip().strip("«»\"'")
    if not t:
        return None
    low = t.lower()
    if low in KNOWN_SITES:
        return KNOWN_SITES[low]
    if re.match(r"^https?://", low):
        return t
    if re.match(r"^[\w\-]+(\.[\w\-]+)+(/.*)?$", t, re.UNICODE):
        return "https://" + t
    return None


@tool("open_website", "Открыть сайт.",
      {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]})
def open_website(url: str) -> ToolResult:
    full = normalize_url(url)
    if not full:
        return ToolResult(False, "Не понял адрес.", {"error": "bad_url"})
    webbrowser.open(full)
    return ToolResult(True, "Открываю.", {"url": full})


# --------------------------------------------------------------------------
# Когда искать
# --------------------------------------------------------------------------
_EXPLICIT = re.compile(
    r"\b(?:за|по)гугли\w*\b|\b(?:найди|поищи|посмотри|узнай|проверь)\b.{0,40}?\bв (?:интернете|сети|гугле)\b|"
    r"\b(?:в интернете|в сети) (?:найди|поищи|посмотри|узнай)\b")
# то, чем занимаются другие инструменты или сама модель: в интернет не лезем
_LOCAL = re.compile(
    r"\b(?:погод|градус|громк|звук|таймер|будильник|напомни|открой|открыть|запусти|закрой|выключи|"
    r"включи|отправь|напиши|запомни|забудь|телеграм|сообщени|видеокарт|скриншот|окно|музык|трек|"
    r"ютуб|youtube|браузер|который час|сколько времени|какое сегодня|какой сегодня день)"
    r"|\b(?:ты|тебя|тебе|твой|твоя|твои|я|меня|мне|мой|моя|моё|мои|у нас)\b")
# уточнения вроде «а когда он родился» без контекста искать нельзя — пусть решает модель
_ANAPHORA = re.compile(r"\b(?:он|она|оно|они|его|её|ее|их|ему|ей|им|этот|эта|это|эти|тот|там)\b")
_NEEDS = re.compile(
    r"\bкурс\w* (?:\w+ ){0,2}?(?:доллар|евро|юан|биткоин|биткойн|эфир|фунт|тенге|йен|лир|валют|крипт)|"
    r"\b(?:доллар|евро|юань) к рублю\b|\b(?:биткоин|биткойн)\w*\b|"
    r"\bсколько (?:сейчас |сегодня )?стоит\b|\bсколько стоят\b|\bцен[аыу] (?:на )?\w+|\bпоч[её]м\b|"
    r"\bновост\w*\b|\bчто нового\b|\bчто происходит\b|"
    r"^(?:а )?(?:кто так(?:ой|ая|ие)|что такое)\b|"
    r"\bкто (?:\w+ )?(?:написал|изобр[её]л|придумал|основал|открыл|снял|нарисовал|выиграл|победил|"
    r"президент|премьер|мэр|глава|директор)|"
    r"\bкогда (?:\w+ )?(?:родил|умер|основан|выйдет|вышел|вышла|начал|закончил|состоял|построен|был[аои]? )|"
    r"\b(?:какая|какой|какое|какова|каково|сколько) (?:\w+ )?(?:высота|длина|глубина|площадь|население|"
    r"столица|расстояние|жителей|человек живёт|человек живет)|\bстолица \w+")
_FILLER = re.compile(
    r"\b(?:эол|пожалуйста|будь добр|слушай|а ну|ну-ка|за?гугли\w*|погугли\w*|найди|поищи|посмотри|узнай|проверь|"
    r"в интернете|в сети|в гугле|информацию|расскажи|скажи|подскажи|мне)\b")


# STT пишет бренды по-русски, а в источниках они латиницей
_ALIASES = ((r"\bайфон\w*", "iphone"), (r"\bплейст[еэ]йш[еэ]н\w*", "playstation"),
            (r"\bандроид\w*", "android"), (r"\bвиндовс\w*", "windows"))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip(" .,!?…")


def clean_query(text: str) -> str:
    q = _FILLER.sub(" ", _norm(text))
    for pat, latin in _ALIASES:
        q = re.sub(pat, latin, q)
    q = re.sub(r"\s+", " ", q).strip(" .,!?:—-")
    return re.sub(r"^(?:а |и )?(?:про |о |об )?", "", q).strip()


def needs_search(text: str) -> str | None:
    """Запрос для поиска, если реплика явно требует свежих/точных данных; иначе None."""
    t = _norm(text)
    if not t:
        return None
    if _EXPLICIT.search(t):
        if re.search(r"ютуб|youtube|браузер", t):
            return None
        return clean_query(t) or None
    # «скажи мне, что такое...» — вежливые вводные не считаются личным вопросом
    core = re.sub(r"^(?:эол[, ]+)?(?:а )?(?:(?:расскажи|скажи|подскажи)(?: мне)?(?: пожалуйста)?[, ]+)?", "", t)
    if _LOCAL.search(core) or _ANAPHORA.search(core) or re.search(r"\d\s*[-+*/×÷=]\s*\d", core):
        return None
    if not _NEEDS.search(core):
        return None
    return clean_query(core) or None


_FOLLOWUP = re.compile(r"\b(?:когда|где|сколько ему|сколько ей|сколько лет|родил\w*|умер\w*)\b")


def followup_search(text: str, previous: str) -> str | None:
    """«А когда он родился?» после вопроса о ком-то: запрос = тема прошлого вопроса + уточнение."""
    t = _norm(text)
    if not (_ANAPHORA.search(t) and _FOLLOWUP.search(t)) or _LOCAL.search(t):
        return None
    prev = needs_search(previous)
    if not prev:
        return None
    topic = re.sub(r"^(?:кто так(?:ой|ая|ие)|что такое)\s+", "", prev)
    if topic == prev:  # тему надёжно выделяем только из «кто такой / что такое»
        return None
    return f"{topic} {clean_query(_ANAPHORA.sub(' ', t))}"


# --------------------------------------------------------------------------
# Источники. Сетевые ошибки пробрасываются: так отличаем «нет сети» от «не найдено».
# --------------------------------------------------------------------------
_HTTP_TIMEOUT = (2.0, 3.0)
OVERALL_TIMEOUT = 3.5


def _get(url: str, params: dict | None = None, ua: str = _BROWSER_UA) -> requests.Response:
    for attempt in (1, 2):
        r = requests.get(url, params=params, timeout=_HTTP_TIMEOUT,
                         headers={"User-Agent": ua, "Accept-Language": "ru-RU,ru;q=0.9"})
        # Википедия при частых запросах просит подождать секунду-две
        if attempt == 2 or getattr(r, "status_code", 200) != 429:
            break
        try:
            pause = float(r.headers.get("retry-after", 1))
        except ValueError:
            break
        if pause > 2:
            break
        time.sleep(pause)
    r.raise_for_status()
    return r


def _clean_html(s: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _clean_wiki(s: str) -> str:
    s = (s or "").replace("́", "")
    # скобки с иноязычными названиями и произношением только путают маленькую модель
    for _ in range(3):
        s = re.sub(r"\s*\((?=[^()]*(?:англ\.|лат\.|греч\.|фр\.|нем\.|кит\.|тиб\.|араб\.|яп\.|исп\.|"
                   r"дореф\.|МФА|МФА:))[^()]*\)", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _stems(query: str) -> list[str]:
    stop = {"сколько", "стоит", "стоят", "какая", "какой", "какова", "такое", "такой", "такая",
            "когда", "цена", "цену", "почем", "почём", "сейчас", "сегодня", "новости", "последние",
            "свежие", "было", "была", "этом", "году", "россии", "вышел", "вышла", "выйдет", "написал",
            "изобрел", "изобрёл", "придумал", "основал", "родился", "родилась"}
    out = []
    for w in re.findall(r"[a-zа-яё0-9]+", query.lower()):
        if w in stop or (len(w) < 3 and not w.isdigit()) or w in ("кто", "что", "как", "где", "про", "для"):
            continue
        out.append(w if w.isdigit() else w[:max(3, min(len(w) - 2, 5))])
    return out


def _relevant(item: dict, stems: list[str]) -> bool:
    if not stems:
        return True
    text = f"{item.get('title', '')} {item.get('snippet', '')}".lower().replace("ё", "е")
    hits = sum(s.replace("ё", "е") in text for s in stems)
    return hits * 2 >= len(stems)


def _excerpt(text: str, stems: list[str], limit: int) -> str:
    """Первое предложение + предложения со словами запроса, в пределах limit символов."""
    sents = re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z0-9«])", text)
    scored = sorted(range(1, len(sents)),
                    key=lambda i: (-sum(s in sents[i].lower() for s in stems), i))
    chosen, size = [0], len(sents[0])
    for i in scored:
        if size + len(sents[i]) + 1 <= limit:
            chosen.append(i)
            size += len(sents[i]) + 1
    return " ".join(sents[i] for i in sorted(chosen))[:limit]


def _search_wikipedia(query: str, max_results: int = 2) -> list[dict[str, str]]:
    r = _get("https://ru.wikipedia.org/w/api.php", {
        "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": max_results + 1,
        "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": "max", "format": "json",
    }, ua=_WIKI_UA)
    pages = (r.json().get("query") or {}).get("pages") or {}
    stems = _stems(query)
    verbs = [v[:5] for v in re.findall(r"изобр|родил|умер|основа|выпущ|выше|написа", query.lower())]
    out: list[dict[str, str]] = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        title = (p.get("title") or "").strip()
        extract = _clean_wiki(p.get("extract") or "")
        if title and extract and _relevant({"title": title, "snippet": extract}, stems):
            out.append({"title": title, "source": "wikipedia",
                        "snippet": _excerpt(extract, stems + verbs, 300 if out else 700)})
    return out[:max_results]


def _rss_items(url: str, params: dict, limit: int = 12) -> list[dict]:
    root = ET.fromstring(_get(url, params).content)
    out = []
    for it in root.findall(".//item")[:limit]:
        title = _clean_html(it.findtext("title") or "")
        source = _clean_html(it.findtext("source") or "")
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        try:
            ts = parsedate_to_datetime(it.findtext("pubDate") or "").timestamp()
        except Exception:
            ts = 0.0
        if title:
            out.append({"title": title, "snippet": _clean_html(it.findtext("description") or ""), "ts": ts})
    return out


_PRICE_Q = re.compile(r"стоит|стоят|цен[аыу]|поч[её]м")
_PRICE = re.compile(r"\d[\d\s.,]*(?:тыс|млн|руб|₽|\$|долл|евро|тенге|грн)|\$\s?\d", re.I)


def _search_bing_news(query: str, max_results: int = 3) -> list[dict[str, str]]:
    ask = query
    if _PRICE_Q.search(query.lower()) and not re.search(r"\b(?:в|на) [a-zа-яё]{4,}", query.lower()):
        ask += " в России"  # иначе попадаются цены в тенге и гривнах
    items = _rss_items("https://www.bing.com/news/search", {"q": ask, "format": "rss", "mkt": "ru-RU"})
    stems = _stems(query)
    items = [i for i in items if _relevant(i, stems)]
    items.sort(key=lambda i: -i["ts"])
    if _PRICE_Q.search(query.lower()):  # сначала заметки, где цена названа числом
        items.sort(key=lambda i: not _PRICE.search(f"{i['title']} {i['snippet']}"))
    out = []
    for i in items[:max_results]:
        date = time.strftime("%d.%m.%Y", time.localtime(i["ts"])) if i["ts"] else ""
        out.append({"title": i["title"], "source": "news", "date": date,
                    "snippet": (i["snippet"] or i["title"])[:280]})
    return out


def _search_google_news_rss(query: str, max_results: int = 3) -> list[dict[str, str]]:
    """Заголовки Google News. Пустой запрос — главные новости дня."""
    params = {"hl": "ru", "gl": "RU", "ceid": "RU:ru"}
    url = "https://news.google.com/rss"
    if query:
        url += "/search"
        params["q"] = f"{query} when:7d"
    items = _rss_items(url, params, limit=10)
    if query:
        items.sort(key=lambda i: -i["ts"])
    # у Google в description только повтор заголовка
    return [{"title": i["title"], "snippet": i["title"], "source": "news"} for i in items[:max_results]]


_CURRENCIES = (("доллар", "USD", "Доллар"), ("евро", "EUR", "Евро"), ("юан", "CNY", "Юань"),
               ("фунт", "GBP", "Фунт"), ("тенге", "KZT", "Тенге"), ("йен", "JPY", "Иена"),
               ("лир", "TRY", "Лира"), ("франк", "CHF", "Франк"))
_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
           "августа", "сентября", "октября", "ноября", "декабря"]
_CURRENCY_Q = re.compile(
    r"\bкурс|\bк рублю\b|\b(?:сколько (?:сейчас |сегодня )?стоит|поч[её]м|цена) (?:сейчас |сегодня )?"
    r"(?:один |1 )?(?:американск\w+ )?(?:доллар|евро\b|юань|фунт|тенге)|^(?:доллар|евро)\b")


def _currency_speech(q: str) -> str | None:
    low = q.lower()
    if not _CURRENCY_Q.search(low):
        return None
    wanted = [c for c in _CURRENCIES if c[0] in low]
    if not wanted:
        if not re.search(r"курс\w* валют", low):
            return None
        wanted = list(_CURRENCIES[:2])
    root = ET.fromstring(_get("https://www.cbr.ru/scripts/XML_daily.asp").content)
    rates = {}
    for v in root.findall("Valute"):
        value = float(v.findtext("Value").replace(",", "."))
        rates[v.findtext("CharCode")] = value / float(v.findtext("Nominal"))
    parts = [f"{name} — {rates[code]:.2f} рубля".replace(".", ",")
             for _, code, name in wanted[:3] if code in rates]
    if not parts:
        return None
    d, m, _y = root.get("Date", "..").split(".")
    when = f" на {int(d)} {_MONTHS[int(m) - 1]}" if d else ""
    return f"{', '.join(parts)}, по курсу Центробанка{when}."


def _crypto_speech(q: str) -> str | None:
    low = q.lower()
    coins = [(cid, name) for pat, cid, name in (
        (r"бит ?ко[ий]н|bitcoin|\bbtc\b", "bitcoin", "Биткоин"),
        (r"эфир(?:а|у|ом|иум\w*)?\b|ethereum|\beth\b", "ethereum", "Эфириум")) if re.search(pat, low)]
    if not coins or not re.search(r"курс|стоит|цен[аыу]|поч[её]м|сколько", low):
        return None
    data = _get("https://api.coingecko.com/api/v3/simple/price",
                {"ids": ",".join(c for c, _ in coins), "vs_currencies": "usd,rub"}).json()
    parts = [f"{name} сейчас около {round(data[c]['usd'])} долларов, это {round(data[c]['rub'])} рублей"
             for c, name in coins if c in data]
    return ". ".join(parts) + "." if parts else None


_NEWS_WORDS = re.compile(
    r"\b(?:новост\w*|что нового|что происходит|последн\w+|свеж\w+|главн\w+|сегодня\w*|сейчас|за день|"
    r"за неделю|какие|есть|в мире|на тему|по теме|про|об?|в|во|на)\b")


def _news_speech(q: str) -> str | None:
    topic = re.sub(r"\s+", " ", _NEWS_WORDS.sub(" ", q.lower())).strip(" .,?!")
    items = _search_google_news_rss(topic, max_results=6)
    heads: list[str] = []
    for it in items:
        title = re.split(r"\s+\|\s+| - (?=[^-]{2,30}$)", it["title"])[0].strip(" .")
        if len(title) > 140:
            title = title[:140].rsplit(" ", 1)[0]
        if title and title[:30].lower() not in (h[:30].lower() for h in heads):
            heads.append(title)
        if len(heads) == 3:
            break
    if not heads:
        return None
    return "Вот заголовки. " + " ".join(h if h[-1] in "!?…" else h + "." for h in heads)


# --------------------------------------------------------------------------
# Параллельный поиск с общим дедлайном и TTL-кэшем
# --------------------------------------------------------------------------
class Offline(Exception):
    """Ни один источник не ответил из-за сети."""


_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="web-search")
CACHE_TTL = 300.0
_CACHE_MAX = 64
_cache: dict[str, tuple[float, object]] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _cached(key: str):
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]
        _cache.pop(key, None)
    return None


def _store(key: str, value) -> None:
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (time.monotonic(), value)


def _gather(jobs: list[tuple], timeout: float) -> list[dict[str, str]]:
    """jobs = [(func, query, n)] в порядке приоритета. Возвращает результат самого приоритетного
    непустого источника, как только все более приоритетные ответили (или вышел дедлайн)."""
    futures = [_POOL.submit(f, q, n) for f, q, n in jobs]
    deadline = time.monotonic() + timeout
    pending = set(futures)
    while pending:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        _done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
        for fut in futures:
            if not fut.done():
                break
            if fut.exception() is None and fut.result():
                return fut.result()
    net_errors = 0
    for fut in futures:
        if not fut.done():
            fut.cancel()
            net_errors += 1
        elif fut.exception() is not None:
            log.debug("search source failed: %s", fut.exception())
            if isinstance(fut.exception(), (requests.ConnectionError, requests.Timeout)):
                net_errors += 1
        elif fut.result():
            return fut.result()
    if net_errors == len(futures):
        raise Offline()
    return []


def _fetch_web_results(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """Фоновый поиск: цены — по свежим новостям, остальное — Википедия с запасом в новостях."""
    wiki = (_search_wikipedia, query, min(2, max_results))
    news = (_search_bing_news, query, min(3, max_results))
    fresh = re.search(r"стоит|стоят|цен[аыу]|поч[её]м|выйдет|выиграл|победил|"
                      r"сегодня|вчера|сейчас|202\d", query.lower())
    return _gather([news, wiki] if fresh else [wiki, news], OVERALL_TIMEOUT)[:max_results]


def _direct_speech(query: str) -> str | None:
    """Курсы и новости озвучиваем сами, без модели: быстрее и без выдуманных цифр."""
    low = query.lower()
    if re.search(r"новост|что нового|что происходит", low):
        func = _news_speech
    else:
        func = _crypto_speech if _crypto_speech_applies(low) else _currency_speech
    fut = _POOL.submit(func, query)
    try:
        return fut.result(timeout=OVERALL_TIMEOUT)
    except Exception as e:  # не вышло — уйдём в обычный поиск
        log.debug("direct source failed: %r", e)
        return None


def _crypto_speech_applies(low: str) -> bool:
    return bool(re.search(r"бит ?ко[ий]н|bitcoin|\bbtc\b|эфир|ethereum", low))


@tool("web_search",
      "Поиск в интернете: свежие факты, новости, цены, курсы, даты, люди. Не вызывай для разговора, "
      "приветствий, вычислений и команд компьютеру.",
      {"type": "object", "properties": {
          "query": {"type": "string", "description": "что искать, по-русски"},
          "engine": {"type": "string", "enum": ["google", "youtube"]},
          "open_browser": {"type": "boolean",
                           "description": "true только если просят открыть поиск в браузере"}},
       "required": ["query"]})
def web_search(query: str = "", engine: str = "google", open_browser: bool = False, **_extra) -> ToolResult:
    q = str(query or "").strip()
    if not q:
        return ToolResult(False, "Что искать?", {"error": "empty_query"})
    eng = _ENGINE_ALIASES.get(str(engine or "google").lower(), "google")
    if eng == "youtube" or open_browser is True or str(open_browser).lower() == "true":
        url = SEARCH_URLS[eng].format(q=quote(q))
        webbrowser.open(url)
        return ToolResult(True, "Открыл.", {"url": url, "engine": eng})

    key = _norm(q)
    hit = _cached(key)
    if hit is not None:
        return ToolResult(True, hit.speech, dict(hit.data))
    speech = _direct_speech(q)
    if speech:
        res = ToolResult(True, speech, {"query": q})
    else:
        try:
            results = _fetch_web_results(q, max_results=4)
        except Offline:
            return ToolResult(False, OFFLINE, {"error": "offline", "query": q})
        if not results:
            return ToolResult(False, NOT_FOUND, {"error": "no_results", "query": q})
        res = ToolResult(True, None, {"query": q, "results": results})
    _store(key, res)
    return res
