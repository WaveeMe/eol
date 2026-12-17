# Статус UI (этапы 9 и 11)
Готово: eol/ui/{tray,overlay,settings,shortcut_editor,wizard}.py, _compat.py. Тесты tests/test_ui_*.py (12, offscreen) зелёные. Точка входа: eol.ui.tray.run_ui(app_core).

## Не проверено (нужна Windows)
- Прозрачность/click-through/отсутствие фокуса оверлея поверх игр; эмодзи; позиция у курсора на нескольких мониторах.
- Иконка и меню трея.
- Реальный микрофон, GigaAM, Silero (запись алиасов, мастер, «Проверить» голос).
- Перехват правого Alt в настройках/мастере (пока заглушка-поле), QFileDialog для .lnk.
- Мастер: ollama list/pull, парсинг powercfg /q, поиск Telegram Desktop, включение таймеров пробуждения (нужен админ).
- Мастер зовёт необязательные: Overlay.preview, eol.telegram.desktop_automation.send_to_saved(text), eol.tools.system.enable_autostart().

## Для ядра
- Событие idle сбрасывает ожидающую отправку в оверлее; tts шлёт idle после озвучки — панель отсчёта может пропасть раньше. Ядру стоит слать state_changed pending_send после озвучки.
- Мастер вызывается как Wizard(overlay=...) с запасным Wizard().
