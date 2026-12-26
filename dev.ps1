# D4-AutoCraft Phase 1 一键开发启动脚本
$ErrorActionPreference = "Stop"
$env:Path = "C:\Program Files\nodejs;$env:USERPROFILE\.cargo\bin;" + $env:Path

Write-Host "[D4-AutoCraft] 正在启动 Tauri 桌面端 (将自动拉起项目内轻量 Python 3.12 引擎)..." -ForegroundColor Cyan
Set-Location "$PSScriptRoot\apps\desktop"
npm run tauri dev
