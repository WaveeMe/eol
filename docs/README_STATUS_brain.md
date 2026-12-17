# Статус: eol/brain (мозг Эола)

Файлы: eol/brain/{context,prompts,phrases,fast_router,llm}.py, tests/test_brain_core.py, tests/test_brain_router.py.
pytest: 98 passed (Linux, без Ollama, HTTP подменён фейковым NDJSON-стримом).

## Сделано
- context.Context: add/messages/reset, 10 реплик, сброс после 10 мин тишины (инжектируемые часы), только ОЗУ.
- prompts.build_system_prompt(facts): личность, правила озвучки, блок фактов, /no_think.
- phrases: pick(key, **fmt) (+ авто-ключи `<k>_cap`), human_time, human_date, human_duration, plural.
- fast_router.route(text): нормализация; СНАЧАЛА встроенные шаблоны (открой/запусти, громкость, медиа, время/дата, таймер,
  питание), затем fast_patterns инструментов (поддержаны и regex, и шаблоны вида «открой {query}»; шаблон пропускается, если
  не заполнены required-параметры; «голые» шаблоны не срабатывают на фразах >10 слов). Парсер числительных parse_ru_number /
  parse_duration. Реестр импортируется лениво, в тестах подменяется fast_router.set_registry(fake).
  Встроенные шаблоны подбирают реальные инструменты: open_target(query), change_volume(delta ±10), set_volume(level),
  mute(on), media(action), get_time, get_date, set_timer(duration="10 минут"), power(action). Не зарегистрирован -> None.
- llm.LLM: warmup() (поток, не блокирует), respond() (стрим /api/chat, think=False, num_ctx, keep_alive, tools, до 3
  раундов tool-calls, ToolResult.speech озвучивается и завершает), SentenceSplitter, ThinkStripper, clean_text,
  ensure_model() (генератор прогресса). respond сам добавляет user/assistant в Context.
- Ошибки: нет Ollama -> «<error> Похоже, Ollama не запущена, сэр…», таймаут, 404 модель.

## НЕ проверено
- Реальная Ollama / qwen3:4b: формат tool_calls, поведение think=False + /no_think, качество русского, latency.
- Реальные инструменты на Windows (pycaw, ctypes.windll, apscheduler не стоят в Linux-окружении; маршрутизация к
  реальному registry проверена вручную, исполнение инструментов падало на отсутствующих Windows-библиотеках).
- Нарезка предложений на живом потоке токенов — только на синтетических чанках.
## Замечания для интеграции
- registry.call(name, **kw): параметр с именем `name` невозможен (конфликт) — поэтому open_target использует `query`.
- Широкие fast_patterns у инструментов (например r"\bвремя\b", r"\bдата\b") допустимы, но лучше сужать.
- Есть дубль human_time в eol/tools/system.py (time_phrase) — можно привести к одному.
