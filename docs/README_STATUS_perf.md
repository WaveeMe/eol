# Статус: оптимизация скорости и нагрузки

Сделано (тесты tests/test_perf.py + обновлён test_warmup; 242 passed на Linux, 4 падения — нет PySide6/rapidfuzz в окружении, не связаны):
- eol/core/profiler.py: задержки по этапам, `debug.profile` -> logs/latency.log.
- eol/core/idle.py + main.py: выгрузка STT/TTS через `power.unload_after_s` (300 с, один Timer, без опроса); возврат на нажатии клавиши параллельно записи; старт STT и TTS параллельный.
- STT: int8 GigaAM (`stt.quantization`, откат на fp32), SessionOptions (потоки, без spinning, без arena), unload().
- TTS: 24 кГц по умолчанию, inference_mode, потоки из конфига, LRU-кэш коротких фраз, unload().
- LLM: warmup прогревает KV-кэш реальным системным промптом + tools (1 токен), `num_predict` 256, первая фраза по запятой (`llm.first_chunk_min_chars`).
- Простой: тикер хоткея спит вместо 33 пробуждений/с, колбэк микрофона в простое ничего не считает, блок 50 мс, опрос уведомлений TG 3 с, `audio.keep_mic_open`.
- Исправлено: в main.py был дубль `_on_record_start`, из-за чего звук начала записи не играл.
Не сделано: Silero ONNX без torch (нет официального ONNX), расширение fast_router (уже покрывает основные команды), замеры на железе — см. раздел 7 TESTING_ON_WINDOWS.md.
