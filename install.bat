@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   Установка голосового ассистента Эол
echo ============================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" echo Были проблемы. Откройте install.log и пришлите его, если не удаётся решить.
pause
exit /b %RC%
