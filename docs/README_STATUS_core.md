# Статус: ядро Эола (этапы 1–4)

Файлы: main.py, config.yaml, requirements.txt, eol/core/*, eol/audio/*, eol/input/hotkey.py, eol/brain/*, eol/storage/db.py.
Тесты: `python -m pytest --ignore=eol/tests` → 248 passed на Linux (UI-тесты требуют PySide6). Всё железо/Windows замокано.
Запуск: `pip install -r requirements.txt` (torch — CPU-сборка), `ollama pull qwen3:4b`, `python main.py` (или `--no-ui`).
Подробности: README_STATUS_audio.md, _hotkey.md, _brain.md, _tools.md, _telegram.md.

## НЕ проверено на реальной Windows
- main.py целиком (сборка Core, порядок инициализации, потоки) — на реальном запуске не гонялся.
- Хук `keyboard` для правого Alt, подавление меню, AltGr.
- Скачивание и работа GigaAM (onnx-asr) и Silero v4; микрофон/динамики.
- Ollama qwen3:4b: формат tool_calls, задержка, нарезка предложений.
- Модели скачиваются при первом запуске (STT.load/TTS.load) — нужен интернет один раз; мастер (UI) пока не вызывает download_models.

## Известные допущения
- После stop записи состояние thinking → Core ставит idle по окончании речи.
- `llm.complete()` добавлен для Telegram (перефраз/пересказ).
- `save_config` добавлен в core.config для UI.
- Автостарт, PyInstaller (build.spec), звуки «ветра» не сделаны (этап 12).

## Интеграция (финал)
- main.py подключает UI (`run_ui(core)`, `core.shutdown`), timers.load_pending() и system.execute_pending_power() после речи; после озвучки переэмитит pending_send, если TG-сообщение ждёт.
- Добавлены: tools.system.enable_autostart/disable_autostart, telegram.desktop_automation.send_to_saved, загрузка GigaAM/Silero в мастере.
- Тесты вместе (QT_QPA_PLATFORM=offscreen): 267 passed. Чеклист проверки: TESTING_ON_WINDOWS.md.
