# -*- mode: python ; coding: utf-8 -*-
# Сборка Эола:  pyinstaller build.spec --noconfirm   (запускать на Windows из папки eol/)
# Результат:    dist/Eol/Eol.exe  (+ папка _internal). config.yaml копируется рядом с exe.
# Модели GigaAM/Silero и Ollama в сборку НЕ входят: скачиваются при первом запуске / ставит install.bat.
import os
import shutil

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(SPECPATH)

# Модули Эола импортируются лениво (importlib / __import__) — подтягиваем все.
hidden = [m for m in collect_submodules("eol") if m != "eol.tests" and not m.startswith("eol.tests.")]
hidden += [
    # аудио / ASR
    "sounddevice", "_sounddevice_data", "onnxruntime", "onnx_asr", "huggingface_hub", "num2words",
    # хук клавиши, громкость, процессы
    "keyboard", "pycaw", "pycaw.pycaw", "comtypes", "comtypes.client", "comtypes.stream", "psutil",
    # планировщик (триггеры подгружаются по имени)
    "apscheduler.schedulers.background", "apscheduler.triggers.date",
    "apscheduler.triggers.interval", "apscheduler.triggers.cron",
    "apscheduler.jobstores.memory", "apscheduler.executors.pool",
    # UI
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    # Telegram-десктоп (автоматизация окна)
    "winsdk", "pyperclip", "winsound",
    # TTS (Silero на PyTorch, пока не переведён на ONNX)
    "torch",
]
for pkg in ("apscheduler", "winsdk"):
    try:
        hidden += collect_submodules(pkg)
    except Exception:
        pass

datas = [
    (os.path.join(ROOT, "eol", "audio", "sounds"), os.path.join("eol", "audio", "sounds")),
]
for pkg in ("onnxruntime", "onnx_asr", "num2words", "pycaw"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

excludes = ["tkinter", "matplotlib", "IPython", "notebook", "pytest", "PySide6.QtWebEngineCore",
            "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml",
            "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"]

a = Analysis(
    ["main.py"],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = os.path.join(ROOT, "assets", "eol.ico")
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Eol",
    debug=False,
    strip=False,
    upx=False,                 # UPX ломает DLL torch/onnxruntime
    console=False,             # без окна консоли
    icon=icon if os.path.exists(icon) else None,
    uac_admin=False,           # админ-права даёт задача планировщика (см. enable_autostart)
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="Eol")

# config.yaml должен лежать РЯДОМ с Eol.exe (ROOT в сборке = папка exe; там же models/, eol.db).
_dist = os.path.join(DISTPATH, "Eol")
try:
    shutil.copy2(os.path.join(ROOT, "config.yaml"), os.path.join(_dist, "config.yaml"))
except Exception as e:  # noqa: BLE001
    print("WARNING: не удалось скопировать config.yaml:", e)
