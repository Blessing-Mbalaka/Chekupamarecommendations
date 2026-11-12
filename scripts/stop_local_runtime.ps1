$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $projectRoot '.uat\local-runtime\processes.json'
if (-not (Test-Path -LiteralPath $stateFile)) { throw 'No recorded local runtime.' }
$runtimeState = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
foreach ($processId in @($runtimeState.app, $runtimeState.worker)) {
    $processDetails = Get-CimInstance Win32_Process -Filter "ProcessId = $processId"
    if ($processDetails) {
        if ($processDetails.ExecutablePath -ne (Join-Path $projectRoot '.venv\Scripts\python.exe') -or $processDetails.CommandLine -notmatch '(waitress|run_ingestion_worker)') {
            throw "Process $processId no longer matches this local runtime; refusing to stop it."
        }
        Stop-Process -Id $processId
    }
}
Remove-Item -LiteralPath $stateFile
Write-Output 'Stopped the recorded local app and worker. Recover any interrupted ingestion jobs before retrying them.'
