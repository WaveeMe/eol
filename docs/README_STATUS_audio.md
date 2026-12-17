# Статус аудио-модулей (recorder / stt / tts)

## Реализовано
- `eol/audio/recorder.py` — `Recorder(sample_rate, device, max_seconds, on_autostop)`: pre-open стрима (`open()`), мгновенный `start()`, `stop() -> float32 mono`, `level` (RMS 0..1), автостоп по `max_seconds`, `close()`. sounddevice импортируется лениво.
- `eol/audio/stt.py` — `STT.load()/transcribe()`, `download_models()`. Основной бэкенд: пакет **onnx-asr** (`onnx_asr.load_model("gigaam-v2-ctc", path=model_dir, providers=["CPUExecutionProvider"])`). Запасной (если onnx-asr нет): собственный лог-мел на numpy (`log_mel`) + ONNX `v2_ctc.onnx` + `ctc_greedy_decode` + `load_vocab`. Тихая/короткая запись -> "".
- `eol/audio/tts.py` — Silero v4_ru: `say(text, block)`, `say_sentences(iter, block)`, `stop()`, `is_speaking()`, `set_speaker()`, `load()`, `set_backend(synth, player)`, `wait()`. Два потока (синтез и воспроизведение, конвейер), числа -> слова (свой модуль, до 10^12, дроби, %), события `state_changed` speaking/idle через `bus`.
- Тесты: `tests/test_audio_{recorder,stt,tts}.py` — 24 теста, зелёные на Linux (без звука и моделей).

## Важно: параметры мел-признаков
Задание указывало 80 мел / n_fft=400, но GigaAM v2 использует **64 мел, n_fft=win=320, hop=160**. По умолчанию в `log_mel` стоят параметры v2; 80/400 передаются явно. Основной путь (onnx-asr) считает признаки сам.

## НЕ проверено (нужен Windows / железо / сеть)
- Реальная загрузка и распознавание моделей GigaAM; качество и скорость на CPU.
- Собственный запасной пайплайн: имена входов/выходов ONNX (предполагаются: вход 0 = features [B, n_mels, T], вход 1 = длины; выход 0 = логиты [B, T, V], blank = последний индекс), формат `v2_vocab.txt` ("токен id"), совпадение признаков с эталоном.
- Скачивание Silero, работа `torch.package` на Windows, `apply_tts(put_accent/put_yo)`, задержка синтеза.
- Реальные микрофон/динамики (sounddevice), выбор устройств, поведение `sd.stop()` при прерывании.
- Осталась возможность, что `download_models` без пакета `huggingface_hub` не сработает (нужен в requirements; он ставится вместе с onnx-asr).

## Модели / пакеты
- STT: PyPI `onnx-asr` (+ `onnxruntime`, `huggingface_hub`); HF-репозиторий `istupakov/gigaam-v2-onnx`, файлы `v2_ctc.onnx`, `v2_vocab.txt`, `config.json` -> `models/gigaam`.
- TTS: `https://models.silero.ai/models/tts/ru/v4_ru.pt` -> `models/silero/v4_ru.pt` (нужны `torch`, `sounddevice`).
- Репозиторий HF указан по документации onnx-asr; точное имя файлов в репозитории не сверялось напрямую.
