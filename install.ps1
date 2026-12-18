# Windows source installer. Run in PowerShell from a trusted checkout.
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$StartAtLogin,
    [string]$PythonExe
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'Codex Lens requires 64-bit Windows.'
}
function Assert-LensResult([string]$step) {
    if ($LASTEXITCODE -ne 0) {throw "Failed: $step (exit $LASTEXITCODE)"}
}
$root = Join-Path $env:LOCALAPPDATA 'Programs\CodexLens'
$dot = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $dot 'csc.exe'
if (!(Test-Path -LiteralPath $compiler)) {throw 'The .NET Framework 4.x compiler is missing.'}
if ($CheckOnly) {
    $root = $PSScriptRoot
} else {
    $codex = (Get-Command codex.cmd -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (!$codex) { $codex = (Get-Command codex.exe -ErrorAction Stop).Source }
    if (Test-Path -LiteralPath $root) {
        throw "Existing installation at $root. Uninstall or back it up before reinstalling."
    }
    [void][IO.Directory]::CreateDirectory($root)
    $sourceFiles = @('barstyle.py','Dock.cs','check.py','check_neon.py','embed.py','engine.py',
        'fixtures.py','lens.pyw','native.py','neon.py','panel.py','rates.json','widgets.py',
        'requirements.txt','LICENSE','README.md','NOTICES.md','uninstall.ps1',
        'market\.agents\plugins\marketplace.json','market\plugins\codex-lens\.codex-plugin\plugin.json',
        'market\plugins\codex-lens\skills\codex-lens\SKILL.md')
    foreach ($file in $sourceFiles) {
        $out = Join-Path $root $file
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($out))
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $out
    }
}
Push-Location -LiteralPath $root
try {
    $python = Join-Path $root '.venv\Scripts\python.exe'
    $venv = Join-Path $root '.venv'
    $uv = Get-Command uv.exe -ErrorAction SilentlyContinue
    if (!(Test-Path -LiteralPath $python)) {
        if ($PythonExe) { & $PythonExe -m venv $venv }
        elseif ($uv) { & $uv.Source venv --python 3.12 $venv }
        elseif (Get-Command py.exe -ErrorAction SilentlyContinue) { & py.exe -3.12 -m venv $venv }
        else { & python.exe -m venv $venv }
        Assert-LensResult 'create the virtual environment'
    }
    & $python -c "import sys; assert sys.version_info >= (3,11) and sys.maxsize > 2**32, 'Use 64-bit Python 3.12'"
    Assert-LensResult 'Python version'
    if ($uv) { & $uv.Source pip install --python $python -r requirements.txt }
    else { & $python -m pip install -r requirements.txt }
    Assert-LensResult 'install PySide6'
    & $compiler /nologo /target:exe /out:Dock.exe "/r:$dot\WPF\WindowsBase.dll" "/r:$dot\WPF\UIAutomationClient.dll" "/r:$dot\WPF\UIAutomationTypes.dll" Dock.cs
    Assert-LensResult 'compile the read-only geometry helper'
    & $python -B -X utf8 check_neon.py
    Assert-LensResult 'check the quota outlines'
    & $python -B -X utf8 check.py
    Assert-LensResult 'check the synthetic session and panel'
    if ($CheckOnly) {Write-Output 'Checks passed. No plugin or startup changes.'; return}
    & $codex plugin marketplace add (Join-Path $root 'market')
    Assert-LensResult 'register local marketplace'
    & $codex plugin add 'codex-lens@lens-local'
    Assert-LensResult 'enable Codex Lens'
    if ($StartAtLogin) {
        & $python -B -c "from panel import autorun; autorun(True)"
        Assert-LensResult 'configure startup'
    }
    Start-Process -FilePath (Join-Path $root '.venv\Scripts\pythonw.exe') -ArgumentList '-B lens.pyw --quiet' -WorkingDirectory $root -WindowStyle Hidden
    Write-Output 'Codex Lens is installed. Open a local Codex chat to see the controls.'
} finally {Pop-Location}
