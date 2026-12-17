$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
py -3.12 -m venv .venv
if ($LASTEXITCODE) { throw "Python environment creation failed" }
& .\.venv\Scripts\python.exe -m pip install --no-index --find-links vendor/wheels -r requirements.lock autotest-apiscout==1.0.0
if ($LASTEXITCODE) { throw "Offline installation failed" }
$env:PLAYWRIGHT_BROWSERS_PATH="$PSScriptRoot\vendor\browsers"
Write-Host 'Run .\.venv\Scripts\apiscout.exe --help'
