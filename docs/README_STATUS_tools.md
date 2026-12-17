# Статус: eol/tools (этапы 5–8)
93 теста проходят на Linux (Windows API замокан). На реальной Windows НЕ проверялось.
Подробности: README_STATUS_tools_apps.md, _system.md, _timers.md.

Для ядра/UI:
- Вызвать timers.load_pending() при старте; после озвучки power — system.execute_pending_power().
- apps API для UI: list_shortcuts, save_shortcut, delete_shortcut, resolve.
- Параметр apps-инструментов называется `query` (не `name`, занят registry.call).

Не проверено на Windows: os.startfile, обход «Пуска», taskkill, pycaw, медиаклавиши, shutdown/sleep,
schtasks WakeToRun и powercfg (локализованный вывод), winsound-мелодия, пробуждение из сна.
Не реализовано: «в половине восьмого», даты вроде «в пятницу».
