$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$localPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $localPython) {
    & $localPython (Join-Path $PSScriptRoot 'main.py')
    exit $LASTEXITCODE
}
$runtimeConfig = Join-Path $PSScriptRoot 'local-runtime.json'
if (Test-Path -LiteralPath $runtimeConfig) {
    $runtime = Get-Content -LiteralPath $runtimeConfig -Raw | ConvertFrom-Json
    if ((Test-Path -LiteralPath $runtime.python) -and (Test-Path -LiteralPath $runtime.packages)) {
        $env:PYTHONPATH = $runtime.packages
        & $runtime.python (Join-Path $PSScriptRoot 'main.py')
        exit $LASTEXITCODE
    }
}
Write-Host 'Install Python 3.12+, then run these commands in this folder:'
Write-Host 'python -m venv .venv'
Write-Host '.venv\Scripts\python.exe -m pip install -r requirements.txt'
Write-Host '.venv\Scripts\python.exe main.py'
exit 1
