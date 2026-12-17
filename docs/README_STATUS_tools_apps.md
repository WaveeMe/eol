# tools/apps — статус

Файлы: eol/tools/apps.py, tests/test_apps.py (pytest: 17 passed на Linux).

Сделано: инструменты open_target(query), close_app(query), add_shortcut(type,target,aliases) через @tool
(fast_patterns «открой/запусти/включи/закрой {query}»; параметр назван query, т.к. registry.call занимает `name`).
API для UI/роутера: list_shortcuts, save_shortcut(type,target,aliases,id=None), delete_shortcut, resolve(query)->
{type,target,name,source[,id]} | None, refresh_index(paths=None), set_db_path (для тестов).
Приоритет резолва: свои ярлыки > встроенные алиасы > стандартные папки > индекс «Пуска»; затем rapidfuzz WRatio >= 80
(запросы короче 3 символов — только точное совпадение). Нормализация: lower, ё→е, снятие «открой/запусти/…».
Таблица shortcuts (SQLite) создаётся сама; get_conn() из storage.db, иначе файл paths.db из конфига.

НЕ проверено на реальной Windows: os.startfile для .lnk/папок, реальный обход Start Menu (ProgramData/AppData),
taskkill (имена exe для Telegram/Steam/Discord: Telegram.exe, steam.exe, Discord.exe; для .lnk-программ имя exe
берётся как «имя ярлыка.exe» — может не совпасть с реальным процессом), стандартные папки взяты как ~/Downloads и т.п.
(локализованные/перенаправленные профили не учтены), запуск встроенных алиасов ищет ярлык в индексе по имени.
