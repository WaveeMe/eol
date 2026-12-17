# Статус: hotkey + storage

## Реализовано
- `eol/input/hotkey.py`: `HotkeyStateMachine` (чистая логика, фейковые часы, диаграмма плана: Pressed/Hold/Toggle, автостоп 60 с, прерывание речи, интерсепторы с отложенным решением short/hold, PendingSend short/hold/5-мин отмена), `HotkeyListener` (keyboard, hook_key suppress, алиасы right alt / alt gr / scan 541, поток-таймер 30 мс, start/stop/rebind), `capture_key(timeout)`.
- `eol/storage/db.py`: `get_conn` (одно общее соединение, RLock, WAL, Row), `set_db_path`, `init_core_tables`, `add_fact`, `list_facts`, `delete_fact_like`.
- Тесты: `tests/test_hotkey.py`, `tests/test_db.py` (16 passed).

## Заметки по поведению
- SM после остановки записи эмитит `state_changed: thinking` (Processing); кто-то дальше должен выставить speaking/idle. Если STT пуст — вернуть idle.
- SM слушает `state_changed` с шины (свои эмиты игнорирует). 5-минутный таймер PendingSend стартует при входе в pending_send.
- `get_conn()` возвращает обёртку над общим соединением (execute/commit/with/cursor через __getattr__); курсоры вне обёртки не защищены локом.

## НЕ проверено на реальном Windows
- Хук `keyboard`, подавление правого Alt (отсутствие Alt-меню): в `hook_key(suppress=True)` подавление включается возвратом False из callback.
- AltGr на русской раскладке: привязка по именам 'right alt'/'alt gr' и scan code 541; AltGr генерирует фантомный Left Ctrl, он не фильтруется.
- Работа в окнах от администратора, `capture_key` (комбинации), поведение при залипании/потере key_up.
