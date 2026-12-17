@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Сначала запустите install.bat
    pause
    exit /b 1
)
REM Хуки клавиатуры надёжнее работают от администратора
net session >nul 2>&1
if errorlevel 1 (
    echo Запрашиваю права администратора...
    set "EOL_ARGS=%*"
    powershell -NoProfile -Command "if ($env:EOL_ARGS) { Start-Process -FilePath '%~f0' -ArgumentList $env:EOL_ARGS -Verb RunAs } else { Start-Process -FilePath '%~f0' -Verb RunAs }"
    exit /b
)
REM Если Ollama не запущена, поднимем сервер
powershell -NoProfile -Command "try{Invoke-RestMethod http://127.0.0.1:11434/api/tags -TimeoutSec 2|Out-Null}catch{Start-Process ollama -ArgumentList serve -WindowStyle Hidden}" >nul 2>&1
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py" %*
) else (
    start "" "%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
)
