# Unregister only this package. Keep exports, preferences and source files.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\CodexLens'
$python = Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {throw 'Expected Codex Lens installation not found.'}
$codex = (Get-Command codex.cmd -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (!$codex) { $codex = (Get-Command codex.exe -ErrorAction Stop).Source }
Push-Location -LiteralPath $root
try {
    & $python -B lens.pyw --quit
    if ($LASTEXITCODE -ne 0) {throw 'Could not stop Lens.'}
    & $python -B -c "from panel import autorun; autorun(False)"
    if ($LASTEXITCODE -ne 0) {throw 'Could not remove the Lens startup entry.'}
    & $codex plugin remove 'codex-lens@lens-local'
    if ($LASTEXITCODE -ne 0) {throw 'Could not unregister Codex Lens.'}
    & $codex plugin marketplace remove lens-local
    if ($LASTEXITCODE -ne 0) {throw 'Could not remove the Lens marketplace.'}
    Write-Output "Codex Lens was unregistered. Review and remove $root if you no longer need it."
} finally {Pop-Location}
