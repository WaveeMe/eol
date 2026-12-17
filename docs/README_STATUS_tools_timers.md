# Статус: tools_timers (weather, timers, wake)

Файлы: `eol/tools/weather.py`, `timers.py`, `wake.py`; тесты `tests/test_weather.py`, `test_timers.py`, `test_wake.py`.
Результат pytest (Linux): 43 passed.

## Сделано
- **weather**: `get_weather(city?)`, геокодинг + текущая погода Open-Meteo, WMO -> русский текст, сеть в `_http_get_json` (мокается), город по умолчанию `weather.city` из config или «Москва», нет сети -> вежливая фраза.
- **timers**: `set_reminder/set_timer/set_alarm`, `list_*`, `cancel_*` (по id / метке / всё / единственный), `time_left`. APScheduler BackgroundScheduler + таблица `eol_timers` (через `eol.storage.db.get_conn`, иначе sqlite-файл из `paths.db`). `load_pending()` пересоздаёт задания; просроченные напоминания озвучиваются, просроченный таймер/будильник звонит, если опоздание <=10 мин, иначе помечается missed и озвучивается. Парсинг по-русски: «10 минут», «через час», «полтора часа», «два с половиной часа», «в 7:30», «в семь тридцать», «в 8 вечера», «завтра в 6 утра», «в полдень».
- Напоминание — только голос «Сэр, вы просили напомнить: …». Таймер/будильник — `alarm_ring{id,kind,label}`, зацикленная мелодия с нарастающей громкостью (numpy -> WAV в памяти -> `winsound`), голос; гаснет перехватчиком `ring_interceptor` в `hotkey_interceptors` (поглощает нажатие, emit `alarm_stop`). «Отложить» нет.
- **wake**: `create_wake_task/delete_wake_task` (schtasks /create /xml, WakeToRun, за 45 с до будильника), `check_wake_timers_enabled()` (powercfg /query RTCWAKE, значение 2 считается включённым), `enable_wake_timers()`, `wake_hint()`. `set_alarm` создаёт задачу и добавляет подсказку, если таймеры пробуждения выключены; отмена удаляет задачу.

## НЕ проверено на реальной Windows
- Реальный вывод `schtasks`/`powercfg` (особенно локализованный; парсится по последним двум hex-значениям), права на создание задачи, реальное пробуждение из сна/гибернации.
- Воспроизведение через `winsound` и его прерывание (`SND_PURGE`); слышимость и темп нарастания.
- Подъём громкости: `eol.tools.system` ещё нет. Используются `save_volume_state()` / `restore_volume_state(state)`; для подъёма пробуются необязательные функции `set_max_volume` / `unmute_and_set_volume` / `raise_volume` — согласовать имена с автором system.py.
- Реальная шина, `eol.audio.tts.say`, `eol.storage.db.get_conn` (в тестах замоканы/заглушки). Сигнатура interceptor принята по contracts: `interceptor(kind) -> bool`.
- Живой Open-Meteo.
- `load_pending()` и интерфейс запуска планировщика нужно вызвать из ядра при старте Эола.
- Нет «в половине восьмого» и дат «в пятницу».
