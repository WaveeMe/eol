# Статус: tools_system (web, system, media, memory_tools)

Файлы: eol/tools/{web,system,media,memory_tools}.py; тесты tests/test_{web,system,media,memory_tools}.py (33 passed на Linux).

Инструменты: open_website, web_search, set_volume, change_volume, mute, power, get_time, get_date, media, remember, recall, forget.
Хелперы: system.save_volume_state / restore_volume_state / raise_volume_for_alarm(level) (для будильника), system.execute_pending_power() (ядро вызывает после озвучки; has_pending_power()), memory_tools.get_facts_for_prompt().

Допущения: БД — eol.storage.db.get_conn(), иначе sqlite3 по paths.db из конфига; таблица facts создаётся сама. forget — rapidfuzz, порог 60.

НЕ проверено на реальной Windows: pycaw/comtypes (_endpoint; в новых версиях pycaw GetSpeakers() может возвращать обёртку — при ошибке проверить), keybd_event медиаклавиш, shutdown/restart/rundll32 sleep (SetSuspendState может уйти в гибернацию, если она включена), LockWorkStation, webbrowser. Прощальная фраза даётся и для lock. fast_patterns заданы грубо — ядро может их игнорировать.
