# Статус: Telegram (этап 10)

Код: `eol/telegram/` (`game_detect`, `notifications`, `inbox`, `desktop_automation`, `pending`, `tools`), тесты: `tests/test_telegram.py` (17 проходят, ОС замоканы).

## Подключение ядром
- `import eol.telegram.tools` регистрирует инструменты `tg_send(text, contact?, rephrase?, immediately?)`, `tg_read(contact?, summarize?)`, `tg_cancel()`.
- `eol.telegram.start()` запускает слушатель уведомлений и добавляет `pending.interceptor` в `hotkey_interceptors`. `stop()` — остановка.
- Эмитятся: `pending_send{contact,text,deadline}`, `state_changed{pending_send|idle}` (ядро может игнорировать, если сам ведёт состояние).
- Зависимости от других потоков (импорт лениво): `eol.brain.llm.complete`, `eol.audio.tts.say`, `eol.core.events.bus`.
- Зависимости Windows: `winsdk`, `pywinauto` не нужен (используется ctypes), `pyperclip`, `keyboard`, `psutil`; `rapidfuzz` опционален (есть откат на difflib).

## НЕ проверено на живом Windows (проверить вручную)
1. `notifications.py`: доступ `UserNotificationListener` (Параметры → Конфиденциальность → Уведомления), формат тоста Telegram (заголовок = отправитель, дальше текст), имена свойств winsdk.
2. `desktop_automation.py`: поиск окна по заголовку «Telegram» + `Telegram.exe`; `Ctrl+F` как поиск; пауза после ввода имени (0.7 с) и выбор первого результата по `Enter`; запуск через `tg://`; возврат фокуса (трюк с Alt).
3. `game_detect.py`: значения `SHQueryUserNotificationState` (2, 3 = игра) и проверка «окно на весь монитор».
4. Горячая клавиша: интерцептор получает `short|hold`; короткое нажатие отправляет в отдельном потоке, удержание не поглощается.
5. Эксклюзивный полноэкранный режим игр может подвисать при смене окна (ограничение способа).

## Допущения
- Склонение имени («Саше») — простая эвристика (`pending.dative`).
- Имя из команды сопоставляется с недавними отправителями (порог ~60), иначе используется как сказано.
- Добавлен `tg_cancel` для голосовой «отмены».
