# Run with PowerShell 7. Arguments are forwarded unchanged, including Chinese paths.
$ErrorActionPreference = 'Stop'
$pythonExe = $env:SW_IMAGE_PYTHON
if (-not $pythonExe) {
    $pythonExe = Join-Path $env:LOCALAPPDATA 'Codex\solidworks\automation-venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw 'Set SW_IMAGE_PYTHON to a Python 3.11+ executable with the required packages.'
}
& $pythonExe -X utf8 -B (Join-Path $PSScriptRoot 'sw_image.py') @args
exit $LASTEXITCODE
