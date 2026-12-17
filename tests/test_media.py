from eol.tools import media


def test_actions(monkeypatch):
    got = []
    monkeypatch.setattr(media, "_press", got.append)
    for a in ("pause", "next", "prev"):
        assert media.media(a).ok
    assert got == [0xB3, 0xB0, 0xB1]


def test_bad(monkeypatch):
    monkeypatch.setattr(media, "_press", lambda vk: None)
    assert not media.media("x").ok


def test_press_uses_windll(monkeypatch):
    import ctypes, types
    calls = []
    fake = types.SimpleNamespace(user32=types.SimpleNamespace(
        keybd_event=lambda *a: calls.append(a)))
    monkeypatch.setattr(ctypes, "windll", fake, raising=False)
    media._press(0xB3)
    assert calls == [(0xB3, 0, 0, 0), (0xB3, 0, 2, 0)]


def test_music_phrases_route_without_llm():
    from eol.brain import fast_router
    for phrase in ("Музон.", "музыка", "Включи музон", "Эол, включи музыку!"):
        assert fast_router._builtin_intent(fast_router.normalize(phrase)) == ("music", {}), phrase
    for phrase in ("поставь музыку на паузу", "включи звук", "что за музыка играет"):
        hit = fast_router._builtin_intent(fast_router.normalize(phrase))
        assert hit is None or hit[0] != "music", phrase


def test_play_music_opens_playlist_without_media_keys(monkeypatch):
    from eol.tools import media
    opened, pressed = [], []
    monkeypatch.setattr(media.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(media, "_press", pressed.append)  # Play/Pause — переключатель, не жмём
    assert media.play_music().ok
    assert opened == [media.MUSIC_URL] and "watch?list=RDTMAK5uy_kset8DisdE7LSD4TNjEVvrKRTmG7a56sY" in opened[0]
    assert pressed == []
