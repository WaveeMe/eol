"""Предзагрузка моделей GigaAM (STT) и Silero (TTS). Идемпотентно: готовое не качает заново."""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _ensure_silero(d: Path, name: str, url_fmt: str, download_fn) -> None:
    """Скачивает модель Silero в d/<name>.pt, если её ещё нет."""
    p = d / f"{name}.pt"
    if p.exists() and p.stat().st_size > 1_000_000:
        print(f"Silero уже скачана: {p}")
        return
    print(f"Скачиваю Silero {name}...")
    tmp = d / f"{name}.pt.part"
    download_fn(url_fmt.format(name=name), str(tmp))
    tmp.replace(p)
    print(f"Silero {name} готова.")


def main() -> int:
    code = 0
    try:
        from eol.audio import stt
        from eol.core.config import cfg
        d = stt._model_dir()
        if (d / "v2_ctc.onnx").exists() and (d / "v2_vocab.txt").exists():
            print(f"GigaAM уже скачана: {d}")
        else:
            print("Скачиваю GigaAM v2 (HuggingFace)...")
            stt.download_models()
            print("GigaAM готова.")
        if cfg.get_path("stt.quantization", "int8") == "int8":
            int8_path = d / "v2_ctc.int8.onnx"
            if int8_path.exists():
                print(f"GigaAM int8 уже скачана: {int8_path}")
            else:
                print("Скачиваю GigaAM v2 int8 (HuggingFace)...")
                from huggingface_hub import hf_hub_download
                hf_hub_download(stt.HF_REPO, "v2_ctc.int8.onnx", local_dir=str(d))
                print("GigaAM int8 готова.")
    except Exception as e:  # noqa: BLE001
        print(f"ОШИБКА GigaAM: {e}")
        code = 1
    try:
        import torch
        from eol.audio import tts
        from eol.core.config import cfg, ROOT
        d = Path(cfg.get_path("tts.model_dir", "models/silero"))
        d = d if d.is_absolute() else ROOT / d
        d.mkdir(parents=True, exist_ok=True)
        name = str(cfg.get_path("tts.model", tts.DEFAULT_MODEL) or tts.DEFAULT_MODEL)
        try:
            _ensure_silero(d, name, tts.MODEL_URL_FMT, torch.hub.download_url_to_file)
        except Exception as e:  # noqa: BLE001
            if name == tts.FALLBACK_MODEL:
                raise
            print(f"Не удалось скачать Silero {name} ({e}), откат на {tts.FALLBACK_MODEL}...")
            _ensure_silero(d, tts.FALLBACK_MODEL, tts.MODEL_URL_FMT, torch.hub.download_url_to_file)
    except Exception as e:  # noqa: BLE001
        print(f"ОШИБКА Silero: {e}")
        code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
