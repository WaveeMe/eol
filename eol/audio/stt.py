"""STT: GigaAM v2 (CTC) через onnxruntime на CPU.

Основной бэкенд — пакет onnx-asr (модель istupakov/gigaam-v2-onnx).
Запасной — собственный пайплайн: лог-мел на numpy + CTC greedy поверх сырого ONNX.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

HF_REPO = "istupakov/gigaam-v2-onnx"
HF_FILES = ["v2_ctc.onnx", "v2_vocab.txt", "config.json"]
ONNX_ASR_MODEL = "gigaam-v2-ctc"
SAMPLE_RATE = 16000
MIN_SECONDS = 0.15
SILENCE_RMS = 1e-3


def _model_dir() -> Path:
    from eol.core.config import cfg, ROOT
    p = Path(cfg.get_path("stt.model_dir", "models/gigaam"))
    return p if p.is_absolute() else ROOT / p


def download_models(model_dir: str | Path | None = None) -> Path:
    """Скачивает ONNX GigaAM v2 CTC с HuggingFace в stt.model_dir."""
    d = Path(model_dir) if model_dir else _model_dir()
    d.mkdir(parents=True, exist_ok=True)
    from huggingface_hub import hf_hub_download
    for name in HF_FILES:
        try:
            hf_hub_download(HF_REPO, name, local_dir=str(d))
        except Exception:
            if name != "config.json":
                raise
    return d


# ---------- признаки (чистый numpy) ----------
def _hz_to_mel(f):
    return 2595.0 * np.log10(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


def _mel_to_hz(m):
    return 700.0 * (10.0 ** (np.asarray(m, dtype=np.float64) / 2595.0) - 1.0)


def mel_filterbank(sr: int, n_fft: int, n_mels: int, fmin: float = 0.0,
                   fmax: float | None = None) -> np.ndarray:
    """HTK-мел, без нормировки (как torchaudio MelScale(norm=None)). -> (n_mels, n_fft//2+1)"""
    fmax = fmax or sr / 2
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    pts = _mel_to_hz(np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2))
    fb = np.zeros((n_mels, len(freqs)), dtype=np.float64)
    for i in range(n_mels):
        lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
        up = (freqs - lo) / max(c - lo, 1e-9)
        down = (hi - freqs) / max(hi - c, 1e-9)
        fb[i] = np.maximum(0.0, np.minimum(up, down))
    return fb.astype(np.float32)


def log_mel(audio: np.ndarray, sr: int = SAMPLE_RATE, n_mels: int = 64,
            n_fft: int = 320, win_length: int = 320, hop: int = 160) -> np.ndarray:
    """Лог-мел спектрограмма (n_mels, T). Параметры GigaAM v2: 64 мел, n_fft=win=320, hop=160
    (GigaAM v3 / по заданию — 80 мел, n_fft=400: передайте параметры явно)."""
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    pad = n_fft // 2
    x = np.pad(x, (pad, pad), mode="reflect") if len(x) > pad else np.pad(x, (pad, pad))
    n_frames = 1 + (len(x) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n_frames)[:, None]
    frames = x[idx]
    window = np.zeros(n_fft, dtype=np.float32)
    off = (n_fft - win_length) // 2
    window[off:off + win_length] = np.hanning(win_length + 1)[:-1].astype(np.float32)
    spec = np.abs(np.fft.rfft(frames * window, n=n_fft, axis=1)) ** 2  # (T, F)
    mel = spec @ mel_filterbank(sr, n_fft, n_mels).T                     # (T, M)
    return np.log(np.clip(mel, 1e-9, 1e9)).T.astype(np.float32)


# ---------- декодер ----------
def load_vocab(path: str | Path) -> list[str]:
    vocab: dict[int, str] = {}
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines()):
        parts = line.rstrip("\n").rsplit(" ", 1)
        if len(parts) == 2 and parts[1].isdigit():
            vocab[int(parts[1])] = parts[0]
        else:
            vocab[i] = line
    return [vocab.get(i, "") for i in range(max(vocab) + 1)] if vocab else []


def ctc_greedy_decode(logits: np.ndarray, vocab: list[str], blank: int | None = None) -> str:
    """logits (T, V) -> текст. blank по умолчанию = последний индекс (len(vocab))."""
    logits = np.asarray(logits)
    ids = logits.argmax(axis=-1)
    if blank is None:
        blank = logits.shape[-1] - 1
    out, prev = [], -1
    for i in ids:
        i = int(i)
        if i != prev and i != blank and i < len(vocab):
            out.append(vocab[i])
        prev = i
    return "".join(out).replace("▁", " ").strip()


def _stt_cfg(key: str, default):
    try:
        from eol.core.config import cfg
        return cfg.get_path(f"stt.{key}", default)
    except Exception:
        return default


def _sess_options():
    """Потоки onnxruntime: по умолчанию 4 (хватает для CTC, не душит игру); intra=0 -> авто."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = int(_stt_cfg("threads", 4))
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.enable_cpu_mem_arena = False   # меньше «залипшей» ОЗУ после выгрузки/простоя
    so.add_session_config_entry("session.intra_op.allow_spinning", "0")  # потоки не крутятся вхолостую
    return so


def _providers() -> list[str]:
    return ["CPUExecutionProvider"]


class STT:
    def __init__(self, model_dir: str | Path | None = None) -> None:
        self.model_dir = Path(model_dir) if model_dir else None
        self._model = None      # onnx-asr
        self._sess = None       # сырой onnx
        self._vocab: list[str] = []
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None or self._sess is not None

    def unload(self) -> None:
        """Освободить модель (вернётся лениво при следующем load()/transcribe())."""
        with self._lock:
            self._model = self._sess = None
        import gc
        gc.collect()
        log.info("STT выгружен")

    def load(self) -> None:
        with self._lock:
            if self.loaded:
                return
            self._load_locked()

    def _load_locked(self) -> None:
        d = self.model_dir or _model_dir()
        quant = _stt_cfg("quantization", "int8")  # "int8" | None; при любой неудаче — fp32
        try:
            import onnx_asr
            if not (d / "v2_ctc.onnx").exists():
                download_models(d)
            if quant == "int8":
                try:
                    if not (d / "v2_ctc.int8.onnx").exists():
                        from huggingface_hub import hf_hub_download
                        hf_hub_download(HF_REPO, "v2_ctc.int8.onnx", local_dir=str(d))
                    self._model = onnx_asr.load_model(
                        ONNX_ASR_MODEL, path=d, quantization="int8",
                        sess_options=_sess_options(), providers=_providers())
                    log.info("STT: GigaAM int8")
                    return
                except Exception:
                    log.warning("int8-модель недоступна, беру fp32", exc_info=True)
            try:
                self._model = onnx_asr.load_model(ONNX_ASR_MODEL, path=d,
                                                  sess_options=_sess_options(), providers=_providers())
            except TypeError:  # старая версия onnx-asr без sess_options
                self._model = onnx_asr.load_model(ONNX_ASR_MODEL, path=d, providers=_providers())
            return
        except ImportError:
            log.warning("onnx-asr не установлен, используем встроенный пайплайн")
        import onnxruntime as ort
        if not (d / "v2_ctc.onnx").exists():
            download_models(d)
        self._vocab = load_vocab(d / "v2_vocab.txt")
        self._sess = ort.InferenceSession(str(d / "v2_ctc.onnx"), sess_options=_sess_options(),
                                          providers=_providers())

    def transcribe(self, audio: np.ndarray) -> str:
        a = np.asarray(audio, dtype=np.float32).reshape(-1)
        if len(a) < MIN_SECONDS * SAMPLE_RATE:
            return ""
        if float(np.sqrt(np.mean(a ** 2))) < SILENCE_RMS:
            return ""
        with self._lock:
            if not self.loaded:
                self._load_locked()
            if self._model is not None:
                return str(self._model.recognize(a, sample_rate=SAMPLE_RATE) or "").strip()
            feats = log_mel(a)[None]
            names = [i.name for i in self._sess.get_inputs()]
            inputs = {names[0]: feats}
            if len(names) > 1:
                inputs[names[1]] = np.array([feats.shape[-1]], dtype=np.int64)
            logits = self._sess.run(None, inputs)[0][0]
            return ctc_greedy_decode(logits, self._vocab)


_default_stt: STT | None = None
_default_stt_lock = threading.Lock()


def transcribe(audio: np.ndarray) -> str:
    """Распознать аудио через ленивый кэшированный экземпляр STT."""
    global _default_stt
    with _default_stt_lock:
        if _default_stt is None:
            _default_stt = STT()
        inst = _default_stt
    return inst.transcribe(audio)
