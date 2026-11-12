param([int]$Port = 8001, [int]$Threads = 16, [ValidateSet('config.postgres_runtime', 'config.azurite_local')][string]$Settings = 'config.postgres_runtime')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$runtimeDirectory = Join-Path $projectRoot '.uat\local-runtime'
New-Item -ItemType Directory -Force -Path $runtimeDirectory | Out-Null
$stateFile = Join-Path $runtimeDirectory 'processes.json'
if (Test-Path -LiteralPath $stateFile) {
    $previousState = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    foreach ($processId in @($previousState.app, $previousState.worker)) {
        if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
            throw 'A recorded local app or worker is still running. Use stop_local_runtime.ps1 first.'
        }
    }
}
$env:DJANGO_SETTINGS_MODULE = $Settings
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$appProcess = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'waitress', "--listen=127.0.0.1:$Port", "--threads=$Threads", 'config.wsgi:application') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimeDirectory 'app.log') -RedirectStandardError (Join-Path $runtimeDirectory 'app-errors.log')
try {
    $workerProcess = Start-Process -FilePath $pythonPath -ArgumentList @('manage.py', 'run_ingestion_worker', "--settings=$Settings", '--poll=0.5') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimeDirectory 'worker.log') -RedirectStandardError (Join-Path $runtimeDirectory 'worker-errors.log')
} catch {
    Stop-Process -Id $appProcess.Id
    throw
}
@{app=$appProcess.Id; worker=$workerProcess.Id; port=$Port; threads=$Threads; settings=$Settings; started_at=(Get-Date).ToUniversalTime().ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath $stateFile
Write-Output "Local app: http://127.0.0.1:$Port/ (PID $($appProcess.Id)); ingestion worker PID $($workerProcess.Id)."
