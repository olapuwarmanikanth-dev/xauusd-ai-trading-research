# XAUUSD AI RESEARCH - one-time setup on Windows (research only; installs nothing that trades).
# Usage (PowerShell, in the project folder):  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
python --version
python -m pip install --user -r requirements.txt
foreach ($d in "data\historical","data\raw","database\backups","logs","reports\daily","reports\monthly","reports\rankings") {
    New-Item -ItemType Directory -Force $d | Out-Null
}
python -m pytest -q tests
python main.py status
