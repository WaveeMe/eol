# Статус: этап 12 (сборка, звуки, перебинд, автозапуск)

## Реализовано
- `build.spec` (PyInstaller onedir, без консоли, иконка `assets/eol.ico`, звуки как данные, `config.yaml` копируется рядом с exe, hidden imports; модели не вшиваются). Иконка: `python tools/make_icon.py`.
- `eol/core/config.py`: `ROOT` = папка exe в сборке (`sys.frozen`), `resource_path()` для встроенных ресурсов (`_MEIPASS`); `normalize()`/`flat_view()` — НАЙДЕН И ИСПРАВЛЕН баг: UI писал плоские ключи (`hotkey: "f9"`, `voice`, `microphone`...), ядро читало вложенные (`hotkey.key`, `tts.speaker`...). `save_config` теперь нормализует и шлёт событие `config_changed`.
- `eol/audio/sounds.py` + `eol/audio/sounds/wind_{start,end}.wav` (numpy), `winsound` async; выключатель `sounds.enabled`. Подключено в `main.py` (старт/конец записи).
- Перебинд на лету: `Core._on_config_changed` (хоткей, микрофон, автозапуск); в настройках и мастере кнопка «Задать…» (`KeyCapture` → `hotkey.capture_key`).
- Автозапуск: `/DELAY 0000:15`, `pythonw` из исходников, понятная ошибка без админа, `autostart_enabled()`.
- Тесты `tests/test_stage12.py` (267 passed в целом; Windows-API мокаются).

## НЕ проверено на Windows
См. раздел 6 в TESTING_ON_WINDOWS.md. Сборка PyInstaller не запускалась (Linux): spec проверен только на синтаксис.
