---
name: codex-lens
description: Open the local Codex Lens usage dashboard, restore its embedded Windows composer controls or check their status when the user asks about Lens.
---
# Codex Lens

Use the Windows host program in the current user's local profile. This is local-only. For a request to view the panel use the command below. Use --rescue instead of --open to restore its toolbar or --quiet to start monitoring without showing the panel.

```powershell
$base = Join-Path $env:LOCALAPPDATA 'Programs\CodexLens'
$exe = Join-Path $base '.venv\Scripts\pythonw.exe'
$entry = Join-Path $base 'lens.pyw'
Start-Process -FilePath $exe -ArgumentList ('-B "' + $entry + '" --open') -WorkingDirectory $base -WindowStyle Hidden
```

Check the timestamp and childStyle, fits and visible flags in %LOCALAPPDATA%\CodexLens\live.json to verify the toolbar. Hit testing depends on foreground focus. Use recent local token usage records for totals. Cached input and reasoning output are already included. Do not expose conversation text or credentials. No browser debugging port is needed.
