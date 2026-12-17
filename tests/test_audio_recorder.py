import time

import numpy as np

from eol.audio import recorder as rec


class FakeStream:
    def __init__(self, **kw):
        self.cb = kw["callback"]
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def close(self):
        pass


class FakeSD:
    def __init__(self):
        self.streams = []

    def InputStream(self, **kw):
        s = FakeStream(**kw)
        self.streams.append(s)
        return s


def make(monkeypatch, **kw):
    sd = FakeSD()
    monkeypatch.setattr(rec, "_get_sd", lambda: sd)
    return rec.Recorder(sample_rate=16000, **kw), sd


def feed(r, sd, n, val=0.5):
    sd.streams[0].cb(np.full((n, 1), val, dtype=np.float32), n, None, None)


def test_record_and_level(monkeypatch):
    r, sd = make(monkeypatch)
    r.open()
    feed(r, sd, 100)  # до start данные отбрасываются
    r.start()
    feed(r, sd, 1600)
    feed(r, sd, 1600, 0.25)
    assert abs(r.level - 0.25) < 1e-5
    a = r.stop()
    assert a.dtype == np.float32 and a.shape == (3200,)
    assert r.level == 0.0
    assert len(sd.streams) == 1


def test_stop_without_data(monkeypatch):
    r, sd = make(monkeypatch)
    r.start()
    assert r.stop().shape == (0,)


def test_autostop(monkeypatch):
    hits = []
    r, sd = make(monkeypatch, max_seconds=0.1, on_autostop=lambda: hits.append(1))
    r.start()
    feed(r, sd, 1000)
    feed(r, sd, 1000)
    feed(r, sd, 1000)  # после лимита игнорируется
    time.sleep(0.1)
    assert hits == [1]
    assert not r.recording
    assert r.stop().shape == (2000,)


def test_record_once(monkeypatch):
    sd = FakeSD()
    monkeypatch.setattr(rec, "_get_sd", lambda: sd)

    def feed_bg():
        time.sleep(0.02)
        if sd.streams:
            sd.streams[0].cb(np.full((1600, 1), 0.3, dtype=np.float32), 1600, None, None)

    import threading
    threading.Thread(target=feed_bg, daemon=True).start()
    a = rec.record_once(seconds=0.05)
    assert a.dtype == np.float32 and len(a) == 1600
    assert not sd.streams[0].started
