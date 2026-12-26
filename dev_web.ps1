# 仅启动本地 Python 引擎 + React 网页控制台（无需编译 Rust/MSVC，可立即在浏览器测试 BD 与截图 OCR）
$ErrorActionPreference = "Stop"
$env:Path = "C:\Program Files\nodejs;" + $env:Path

$engineProc = Start-Process -FilePath "$PSScriptRoot\services\engine\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18420", "--log-level", "warning" `
    -WorkingDirectory "$PSScriptRoot\services\engine" -PassThru -WindowStyle Hidden

try {
    Write-Host "[D4-AutoCraft] Python 引擎已启动 (PID=$($engineProc.Id), http://127.0.0.1:18420)" -ForegroundColor Green
    Write-Host "[D4-AutoCraft] 正在启动 React 前端 (http://localhost:1420)..." -ForegroundColor Cyan
    Set-Location "$PSScriptRoot\apps\desktop"
    npm run dev
} finally {
    if ($engineProc -and !$engineProc.HasExited) {
        Stop-Process -Id $engineProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "[D4-AutoCraft] 已自动关闭 Python 引擎。" -ForegroundColor Yellow
    }
}
