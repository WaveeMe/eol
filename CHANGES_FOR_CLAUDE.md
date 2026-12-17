# Handoff / Changelog of Changes Made to EOL (`C:\Users\tahkb\Documents\eol`)

Date: 2026-12-08  
Environment: Windows 11, Python 3.12 (`.venv`), RTX 4060 8 GB VRAM, Ollama local server (`http://127.0.0.1:11434`).

This file summarizes every architectural fix, feature addition, configuration change, and test update made in this session so Claude has complete, accurate context of the codebase as it stands now.

---

## 1. Environment, Config & Ollama Model Changes

### `config.yaml` & `eol/core/config.py`
- **`hotkey.key`**: changed from `right alt` → **`both alt`** (Left Alt + Right Alt held simultaneously), `hotkey.suppress: false`.
- **`llm.host`**: changed from `http://localhost:11434` → **`http://127.0.0.1:11434`** (fixed a **2,000 ms Windows IPv6 `::1` fallback timeout** on every single HTTP request to Ollama!).
- **`llm.model`**: switched from `qwen3:4b` (which had forced `<think>` mode taking 10.8s/reply) → tested `qwen2.5:7b` (4.8 GB VRAM) → user requested a lighter model, so **`qwen2.5:3b`** (~1.9 GB disk / **2.2 GB VRAM**, 100% GPU, ~70–210 ms replies) was pulled and `qwen2.5:7b` was deleted (`ollama rm qwen2.5:7b`).
- **`llm.think`**: explicitly set to **`false`** (skips `/api/show` and prevents `num_predict` from silently jumping to 1536).
- **`llm.keep_alive`**: changed from `1m` → **`15m`**, **`power.unload_after_s`**: `300` → **`900`**.
- **`llm.num_predict`**: `256` → **`96`**, **`llm.temperature`**: `0.6` → **`0.3`**, **`llm.first_chunk_min_chars`**: `40` → **`18`**.
- Added **`ui.overlay_linger_s: 10`** (stay-open duration after speaking for multi-turn conversation) and **`debug.show_console: false`** (hide Windows console by default). Mapped both in `FLAT_TO_NESTED` in `eol/core/config.py` and updated default hotkey fallback to `"both alt"`.

---

## 2. Hotkey & Zero Keyboard Freeze

### Modified: `eol/input/hotkey.py`, `eol/ui/_compat.py`, `eol/ui/settings.py`, `eol/ui/wizard.py`
- **Root cause of keyboard freezing during responses**: `keyboard.hook_key("right alt", suppress=True)` hooked scan code 56 (shared with Left Alt) + AltGr phantom `VK_LCONTROL` (scan 541) with a global Python `WH_KEYBOARD_LL` hook, causing stuck modifier states and GIL-contention stalls across Windows while STT/TTS/UI ran.
- **Fix**:
  - Added canonical **`"both alt"`** hotkey (aliases: `"left alt+right alt"`, `"right alt+left alt"`, `"both_alt"`, `"lalt+ralt"`, `"alt+alt gr"`).
  - On Windows, when `is_both_alt(self.key)` is True, `HotkeyListener` **installs NO `keyboard` `WH_KEYBOARD_LL` hook at all**; instead `_tick_loop` polls `user32.GetAsyncKeyState(0xA4)` (`VK_LMENU`) and `user32.GetAsyncKeyState(0xA5)` (`VK_RMENU`) every `20 ms` (injectable `key_state_fn` for unit tests). Normal single Left/Right Alt (`Alt+Tab`, `Alt+Shift`) is untouched and keyboard freezes are impossible.
  - Fixed `HotkeyListener.start()` ordering (`_dispatch_thread` now starts before `_bind()`), defaulted `suppress=False`, updated `rebind()` and `capture_key()`.
  - Added `"Оба Alt"` quick-select button in `SettingsWindow` and `HotkeyPage`, plus `"Задержка скрытия окна (сек)"` spinbox and `"Показывать консоль (логи)"` checkbox in `SettingsWindow`.

---

## 3. UI Overlay, Swirling GLSL Orb (Zero Black Box) & Animations

### Modified: `eol/ui/overlay.py`, `eol/ui/orb.py`, `eol/ui/orb_shader.py`
- **Redesigned conversation overlay (`overlay.py`)**:
  - Replaced tall vertical `264×280` dark rectangle with a compact horizontal frosted-glass HUD capsule (`QHBoxLayout`, `84×84` orb on left + vertically centered text on right, dynamic `_fit_size()` width/height between `160..460 px`, state-tinted border & ambient glow, centered repositioning on size changes).
- **Fixed Windows DWM black/grey square artifact around the orb (`orb.py`, `orb_shader.py`)**:
  - Embedding `QOpenGLWidget` (`OrbGL`) inside a `Qt.WA_TranslucentBackground` window on Windows DWM produces an opaque black square.
  - Implemented **`OrbFBO(QWidget)`** (`SIZE = 84`, default on Windows): renders the original swirling GLSL plasma shader (`orb_shader.FRAG`) into an offscreen `QOpenGLFramebufferObject` (`GL_RGBA8` = `0x8058`, ~`0.27 ms`/frame on RTX 4060), converts via `fbo.toImage()` (`Format_ARGB32_Premultiplied`), and draws onto a transparent `QWidget` via `QPainter.drawImage()`.
  - Applied `boxFade = smoothstep(.495, .37, r)` to both RGB and alpha and premultiplied output `vec4(clamp(o * al, 0., 1.), al)`. Verified all 4 corners are strictly `rgba=(0,0,0,0)`. (`OrbGL` kept intact for backwards-compat unit tests; `OrbSimple` kept as non-GL fallback.)
- **Fixed missing orb animations/pulsing (CRITICAL PySide6 bug in `orb.py`)**:
  - `QOpenGLShaderProgram.setUniformValue(int, float)` resolved to `(int, int)` in PySide6, raising `GL_INVALID_OPERATION (1282)` and leaving `uTime`, `uLevel`, and `uLevelSlow` permanently at `0.0` on the GPU.
  - Fixed by calling `f.glUniform1f(loc, val)` for float uniforms (`glGetError() == 0`).
  - Boosted shader pulsing (`R` modulation `+0.095*L`, listening rings `*.85`, thinking rings `*.80`, speaking rays `*.85`) and voice-reactive shaping (`_shape_listen_level` with noise gate `0.008`, continuous subtle breathing when quiet, non-linear speech boost). Verified pulsing diameter: `thinking` `42→64 px` (+52%), `listening` `42→66 px` (+57%).
- **Multi-turn linger (`overlay.py`)**:
  - Added `_linger_timer` (default `10s`, live-updated via `ui.overlay_linger_s`). Keeps the last reply text and calm idle orb visible for 10s after speaking so the user can ask follow-ups.
  - Fixed double `state_changed("idle")` bug (emitted by both `tts.py` and `Core._after_speech()`): ignores duplicate `idle` while `_linger_timer.isActive()` and calls `self.update()`.
- **New `"searching"` UI state (`overlay.py`, `orb.py`)**:
  - Added `"searching": ("🌐", "Ищу в интернете")` with electric blue-indigo brisk scanning pulse in `PALETTE`/`ORB_STATES`.

---

## 4. LLM Brain, Persona, Web Search & Audio Latency

### Modified: `eol/brain/llm.py`, `eol/brain/prompts.py`, `eol/brain/context.py`, `eol/brain/phrases.py`, `eol/tools/web.py`, `eol/audio/tts.py`, `eol/audio/sounds.py`, `main.py`, `run.bat`, and tool speech strings across `eol/tools/*.py`
- **Persona & brevity overhaul**:
  - Removed the servile "British butler / сэр" persona and `"Внутренние рассуждения держи минимальными"` from `prompts.py`, `phrases.py`, `main.py` startup (`"На связи."` instead of `"К вашим услугам, сэр."`), and all `eol/tools/*.py` + `eol/telegram/*.py` speech outputs.
  - Default style: calm, confident, trustworthy Russian partner; **1–2 words by default** for confirmations/facts, 1–2 crisp sentences for explanations/search results.
- **LLM reliability & speed (`llm.py`, `context.py`)**:
  - Normalizes `http://localhost:*` → `http://127.0.0.1:*` to avoid Windows IPv6 delay.
  - Respects explicit `think=False` without `/api/show` or `1536`-token bump; added 45s `warmup()` cooldown; trimmed `Context.max_turns` from `10` → `6`.
  - Added **plain-text tool-call recovery** (`_extract_text_tool_calls()` + smart prefix buffering): if Qwen outputs `web_search {"query":...}` or `{"name":..., "arguments":...}` as text instead of structured `tool_calls`, it executes the tool instead of speaking raw JSON.
  - Added **CJK/tag sanitizer** in `clean_text()` stripping stray Chinese characters (`<工具已用尽>`) and XML/angle-bracket artifacts.
- **Real background web search (`eol/tools/web.py`, `eol/brain/llm.py`, `eol/brain/prompts.py`)**:
  - `web_search(query, engine="google", open_browser=False)` now fetches live results in the background (DuckDuckGo HTML + Russian Wikipedia REST/API + Google News RSS) and returns `ToolResult(True, speech=None, data={"query": ..., "results": ...})` so the LLM summarizes and speaks a concise Russian answer. (Browser tab opens only for `youtube` or `open_browser=True`.)
  - Emits `bus.emit("state_changed", {"state": "searching"})` (`"Ищу в интернете"`) in `llm.py` right before calling `web_search`.
  - Prompt instructs Эол to call `web_search` whenever unsure of a fact/date/price/news instead of guessing.
- **Audio, Barge-in & Hidden Console (`tts.py`, `sounds.py`, `main.py`, `run.bat`)**:
  - `_SileroSynth.load()` runs a 1-word dummy `apply_tts("да")` warmup (cutting 1st speech JIT latency from **851 ms → 50 ms**).
  - `tts.unload()` preserves `_cache`; `_SDPlayer` reuses a persistent `sd.OutputStream` with clean abort on `stop()`.
  - `sounds.py` caches WAV paths and bytes in memory (`winsound.SND_MEMORY | SND_ASYNC`).
  - **Instant barge-in silence (`main.py`)**: `Core._on_record_start()` immediately calls `self.tts.stop()` and increments `self._epoch`; `Core._process()` aborts stale turns without overwriting `listening` with `idle`, and streams incremental `reply` updates to the UI per sentence.
  - **Hidden console by default (`main.py`, `run.bat`)**: `run.bat` launches detached via `.venv\Scripts\pythonw.exe`; `set_console_visible(visible)` in `main.py` shows/hides (or allocates via `AllocConsole()` + `CONOUT$`) live on startup and on `config_changed`.

---

## 5. Telegram Reliability Fixes

### Modified: `eol/telegram/game_detect.py`, `eol/telegram/desktop_automation.py`, `eol/telegram/notifications.py`, `eol/telegram/inbox.py`, `eol/telegram/tools.py`, `eol/telegram/pending.py`, `eol/brain/fast_router.py`
- **False-positive "game running" (`game_detect.py`)**: On Windows 11 desktop, `SHQueryUserNotificationState()` constantly returns `QUNS_BUSY (2)` (Focus Assist/DND), causing `is_game_running()` to return `True` permanently and divert every `tg_send` into `pending` instead of sending! Changed `GAME_STATES` to `{QUNS_RUNNING_D3D_FULL_SCREEN}` (`3`) only.
- **Telegram Desktop automation when open (`desktop_automation.py`)**:
  - `find_telegram_window()` now requires `IsWindowVisible(hwnd)` (skips hidden tray windows, surfaces via `tg://`).
  - Replaced layout-dependent `keyboard.send` with layout-independent Win32 `SendInput` VK combos (fixes Russian keyboard layout breaking `Ctrl+F`/`Ctrl+V`).
  - Fixed in-chat `Ctrl+F` trap: sends `Esc` ×3 → `Ctrl+F` → `Ctrl+A` → `Backspace` → paste contact → `0.65s` → `Down` → `Enter` → paste text → `Enter`.
  - Robust foreground activation via `AttachThreadInput` + `BringWindowToTop` + `SetForegroundWindow` + `ALT` unlock fallback + retry check.
  - Raised clipboard restore delay to `0.45s`.
  - Always minimizes Telegram after sending (with foreground retry check) and restores previous window focus when `prev != hwnd`.
- **Notifications & Russian contact names (`notifications.py`, `inbox.py`, `tools.py`)**:
  - Silently ingests existing unread Windows Action Center toasts on startup (`inbox.last_sender()` works immediately).
  - Added `normalize_contact_name()` for Russian dative-to-nominative names (`"Саше"` → `"Саша"`, `"Маме"` → `"Мама"`, etc.).
- **Zero-latency Telegram fast-routing (`fast_router.py`)**: added deterministic routing for `"ответь в телеграм..."`, `"напиши ... в тг ..."`, `"ответь ему ..."`, `"прочитай телеграм"`, etc., plus `@lru_cache` on `_compile_pattern`.

---

## 6. Hardware Stats, Volume Fix, OBS Recording & Window Management

### Modified / Created:
- **`eol/tools/system.py`**:
  - **Fixed Windows `pycaw` volume/mute crash**: installed `pycaw` returns `AudioDevice` with `.EndpointVolume` instead of `.Activate(...)`. Updated `_endpoint()` to use `.EndpointVolume` with legacy `.Activate(...)` fallback (verified live on background thread).
  - Added 4 separate hardware tools: **`gpu_temp`** (temp °C), **`gpu_load`** (utilization %), **`gpu_memory`** (VRAM GB used/total) via `nvidia-smi`, and **`cpu_load`** (CPU & RAM %) via `psutil`.
- **`eol/tools/weather.py`**: excluded hardware keywords (`видеокарт`, `гпу`, `gpu`, `процессор`, `cpu`, `пк`, `диск`, etc.) so GPU/CPU temp queries never trigger weather.
- **`eol/tools/obs.py` (NEW)** + registered in `main.py`:
  - Tools: **`obs_start_recording`**, **`obs_stop_recording`**, **`obs_pause_recording`**.
  - Pure-stdlib OBS WebSocket v5 client (SHA256 auth, reads `%APPDATA%\obs-studio\plugin_config\obs-websocket\config.json` automatically, handles fragmented & >125-byte frames, skips `op=5` `Event` frames before `op=7` `RequestResponse`, 10s read timeout for `StopRecord` muxing, handles `code=501` / `outputActive=False`).
  - Fallbacks: `basic.ini` configured OBS hotkey via Win32 `SendInput`, or launching `obs64.exe --startrecording` (`cwd=bin\64bit`) when OBS is not running.
  - *Note*: On the user's machine, OBS WebSocket config currently has `server_enabled: false`; the user needs to enable WebSocket in OBS (`Tools → WebSocket Server Settings → Enable WebSocket server`) for stopping/pausing an already-running OBS on the 2nd monitor.
- **`eol/tools/windows.py` (NEW)** + `eol/tools/apps.py` + registered in `main.py`:
  - Tools: **`window_minimize(target)`** (active, named, or `"all"`), **`window_focus(target, maximize)`** (restore/focus/maximize, falls back to `apps.open_target` if closed), **`window_close(target)`** (graceful `WM_CLOSE` on active or named window).
  - Rich Russian/English `WINDOW_ALIASES` (`обс`/`обс студия`, `телеграм`, `браузер`, `хром`, `яндекс`, `дискорд`, `стим`, `спотифай`, `проводник`, `блокнот`, `код`, `афтер эффект`, `премьер`, `фотошоп`) + fuzzy live window title/exe matching.
  - Added OBS Studio aliases to `apps.py` and wired `close_app()` fallback to `windows.window_close()`.
- **`eol/brain/fast_router.py`**:
  - Preserved `+` in `_PUNCT` and added `_volume_delta_intent()` so `"громкость +10"`, `"громкость -10"`, `"громкость плюс/минус 10"`, `"громкость выше/ниже"` route cleanly to `change_volume` / `set_volume`.
  - Added fast-routes for `gpu_temp`, `gpu_load`, `gpu_memory`, `cpu_load`, `obs_start_recording`, `obs_stop_recording` (including `"заверши/закрой/останови/отключи/прекрати/стоп запись"`), `obs_pause_recording`, and `window_minimize`/`window_focus`/`window_close`.

---

## 7. Test Suite Status & Pending Items

- **Tests**: Updated/added tests across `test_orb.py`, `test_ui_overlay.py`, `test_hotkey.py`, `test_ui_settings.py`, `test_ui_wizard.py`, `test_brain_core.py`, `test_brain_router.py`, `test_system.py`, `test_weather.py`, `test_web.py`, `test_timers.py`, `test_apps.py`, `test_audio_tts.py`, `test_perf.py`, `test_stage12.py`, `test_telegram.py`, plus new **`test_obs.py`** and **`test_windows.py`**.
- **Latest test run**: **375+ tests passing** (note: `tests/test_obs.py::test_ws_v5_stop_record_with_interleaved_events_extended_and_fragmented` passed 12/12 standalone, showed a minor mock-server startup race once under full-suite parallel load).
- **Pending user-requested feature (NOT YET implemented in `overlay.py`)**:
  - **Dust dissolve / materialize effect** when the overlay appears and disappears: an interactive HTML5 canvas preview with 3 styles (`Ветер (Эол)`, `Вверх (Танос)`, `От сферы`) was shown to the user; waiting for the user to choose a style before implementing it in `eol/ui/overlay.py`.
