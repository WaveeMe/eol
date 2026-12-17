# Установщик Эола. Запускать через install.bat. Повторный запуск безопасен.
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$Log = Join-Path $Root 'install.log'
"=== Установка Эола, $(Get-Date) ===" | Out-File $Log -Append -Encoding utf8
$Failed = @()

function Say($m, $c = 'Cyan') { Write-Host $m -ForegroundColor $c; $m | Out-File $Log -Append -Encoding utf8 }
function Step($n, $m) { Say "`n[$n/6] $m" 'Cyan' }
function Fail($m) { Say "ОШИБКА: $m" 'Red'; $script:Failed += $m }
function Run($exe, $argList) {
    # запуск с записью вывода в лог; возвращает код выхода
    & $exe @argList 2>&1 | Tee-Object -FilePath $Log -Append | Out-Host
    return $LASTEXITCODE
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
}
function Find-Python {
    # ищем Python 3.11 или 3.12 (на 3.13+ нет колёс winsdk/pycaw-зависимостей)
    foreach ($v in '3.12','3.11') {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $p = & py "-$v" -c "import sys;print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() }
        }
    }
    foreach ($c in 'python','python3') {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notmatch 'WindowsApps') {
            $ver = & $cmd.Source -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
            if ($ver -in '3.11','3.12') { return $cmd.Source }
        }
    }
    return $null
}

Say 'Установка голосового ассистента Эол' 'Green'
Say "Подробный лог: $Log"

# ---- 1. Python ----
Step 1 'Проверяю Python 3.11/3.12...'
$py = Find-Python
if (-not $py) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say 'Python не найден, ставлю Python 3.12 через winget (может занять пару минут)...' 'Yellow'
        Run winget @('install','-e','--id','Python.Python.3.12','--scope','user','--accept-package-agreements','--accept-source-agreements') | Out-Null
        Refresh-Path
        $py = Find-Python
        if (-not $py) {
            $guess = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
            if (Test-Path $guess) { $py = $guess }
        }
    }
}
if (-not $py) {
    Fail 'Не удалось найти или установить Python 3.11/3.12. Установите вручную с python.org (галочка "Add to PATH") и запустите install.bat снова.'
    exit 1
}
Say "Python: $py" 'Green'

# ---- 2. venv ----
Step 2 'Создаю виртуальное окружение (.venv)...'
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    if ((Run $py @('-m','venv','.venv')) -ne 0 -or -not (Test-Path $venvPy)) {
        Fail 'Не удалось создать .venv'
        exit 1
    }
} else { Say '.venv уже есть, использую его.' 'Green' }

# ---- 3. pip ----
Step 3 'Ставлю Python-зависимости (первый раз — несколько минут)...'
Run $venvPy @('-m','pip','install','--upgrade','pip','--quiet') | Out-Null
& $venvPy -c "import torch" 2>$null
$hasTorch = ($LASTEXITCODE -eq 0)
if (-not $hasTorch) {
    Say 'Ставлю torch (CPU-сборка, ~200 МБ)...' 'Yellow'
    if ((Run $venvPy @('-m','pip','install','torch','--index-url','https://download.pytorch.org/whl/cpu')) -ne 0) {
        Fail 'Не удалось поставить torch. Проверьте интернет и повторите.'
    }
} else { Say 'torch уже установлен.' 'Green' }
if ((Run $venvPy @('-m','pip','install','-r','requirements.txt')) -ne 0) {
    Fail 'pip install -r requirements.txt завершился с ошибкой (см. install.log). Частая причина: нет колеса пакета для вашей версии Python.'
}

# ---- 4. Ollama ----
Step 4 'Проверяю Ollama...'
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    $guess = Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
    if (Test-Path (Join-Path $guess 'ollama.exe')) { $env:Path += ";$guess" }
}
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say 'Ollama не найдена, ставлю через winget...' 'Yellow'
        Run winget @('install','-e','--id','Ollama.Ollama','--accept-package-agreements','--accept-source-agreements') | Out-Null
        Refresh-Path
        $guess = Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
        if (Test-Path (Join-Path $guess 'ollama.exe')) { $env:Path += ";$guess" }
    }
}
$haveOllama = [bool](Get-Command ollama -ErrorAction SilentlyContinue)
if (-not $haveOllama) {
    Fail 'Ollama не установлена. Скачайте с https://ollama.com/download и запустите install.bat снова.'
} else {
    Say 'Ollama найдена.' 'Green'
    # сервер должен работать, чтобы работал pull
    $up = $false
    try { Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3 | Out-Null; $up = $true } catch {}
    if (-not $up) {
        Say 'Запускаю сервер Ollama...' 'Yellow'
        Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden
        for ($i = 0; $i -lt 20 -and -not $up; $i++) {
            Start-Sleep 1
            try { Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 | Out-Null; $up = $true } catch {}
        }
    }
    # ---- 5. модель ----
    # модель берём из config.yaml (llm.model), иначе Эол запустится без нужной модели
    $model = (& $venvPy -c "from eol.core.config import cfg; print(cfg.get_path('llm.model','qwen3:4b'))" 2>$null | Out-String).Trim()
    if (-not $model) { $model = 'qwen3:4b' }
    Step 5 "Скачиваю модель $model (только если её ещё нет)..."
    $have = (& ollama list 2>$null | Out-String) -match [regex]::Escape($model)
    if ($have) { Say "$model уже скачана." 'Green' }
    elseif ((Run ollama @('pull', $model)) -ne 0) { Fail "ollama pull $model не удалось. Повторите install.bat." }
}
if (-not $haveOllama) { Step 5 'Пропускаю языковую модель (нет Ollama).' }

# ---- 6. модели речи ----
Step 6 'Скачиваю модели речи: GigaAM (распознавание) и Silero (голос)...'
if ((Run $venvPy @('prefetch_models.py')) -ne 0) {
    Fail 'Не все модели речи скачались (см. выше). Повторный запуск install.bat докачает.'
}

# ---- итог ----
Say '' 
if ($Failed.Count -eq 0) {
    Say 'ГОТОВО! Запускайте Эола двойным щелчком по run.bat.' 'Green'
    Say 'Не забудьте: для перехвата клавиш нужен запуск от администратора (run.bat сам это запросит).' 'Green'
    exit 0
} else {
    Say 'Установка завершена с проблемами:' 'Yellow'
    $Failed | ForEach-Object { Say " - $_" 'Yellow' }
    Say "Повторный запуск install.bat безопасен. Лог: $Log" 'Yellow'
    exit 2
}
