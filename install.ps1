# Dictator v2.1 Windows Installer (PowerShell, uv-powered)
# Usage: .\install.ps1  (or: irm https://raw.githubusercontent.com/faisalahmedsifat/dictator/main/install.ps1 | iex)
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

$VenvDir = Join-Path $ScriptDir ".venv"
$Model = if ($env:DICTATOR_MODEL) { $env:DICTATOR_MODEL } else { "moonshine-small" }

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host " Dictator v2.1 Windows Installer" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# 1. Ensure uv is installed
Write-Host "`n[1/4] Checking uv..."
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "  Installing uv..."
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
Write-Host "  Using: $((Get-Command uv).Source)"

# 2. Provision Python 3.12 venv & install Dictator
Write-Host "`n[2/4] Setting up Python 3.12 environment..."
if (-not (Test-Path $VenvDir)) {
    uv venv --python 3.12 $VenvDir
} else {
    Write-Host "  Reusing existing virtual environment."
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$DictatorExe = Join-Path $VenvDir "Scripts\dictator.exe"
$ConfigExe = Join-Path $VenvDir "Scripts\dictator-config.exe"

uv pip install --python $VenvPython -e $ScriptDir
uv pip install --python $VenvPython openwakeword --no-deps

# 3. Download default speech model
Write-Host "`n[3/4] Preparing speech model ($Model)..."
& $DictatorExe setup --model $Model --no-service

# 4. Register Startup + Start Menu Shortcuts
Write-Host "`n[4/4] Creating Start Menu shortcuts & enabling Windows Startup..."
$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Dictator"
New-Item -ItemType Directory -Force -Path $StartMenu | Out-Null

$WshShell = New-Object -ComObject WScript.Shell
$AppShortcut = $WshShell.CreateShortcut((Join-Path $StartMenu "Dictator.lnk"))
$AppShortcut.TargetPath = $DictatorExe
$AppShortcut.Arguments = "run"
$AppShortcut.WorkingDirectory = $ScriptDir
$AppShortcut.WindowStyle = 7
$AppShortcut.Save()

$CfgShortcut = $WshShell.CreateShortcut((Join-Path $StartMenu "Dictator Settings.lnk"))
$CfgShortcut.TargetPath = $ConfigExe
$CfgShortcut.WorkingDirectory = $ScriptDir
$CfgShortcut.Save()

& $DictatorExe service install

Write-Host "`n=========================================" -ForegroundColor Green
Write-Host " Dictator v2.1 Installed on Windows!" -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green
Write-Host "  Open Settings:  Click tray icon, press Ctrl+Alt+,, or search 'Dictator Settings' in Start Menu"
Write-Host "  Hotkeys:        F9 / Ctrl+Space (Dictate) | F8 hold (Push-to-Talk) | F10 (Agent)"
