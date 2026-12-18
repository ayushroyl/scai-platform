param(
    [ValidateSet("ngrok", "cloudflare")]
    [string]$Provider = "ngrok",
    [string]$NgrokDomain = $env:NGROK_DOMAIN,
    [string]$TunnelName = $env:CLOUDFLARE_TUNNEL_NAME,
    [string]$TunnelToken = $env:CLOUDFLARE_TUNNEL_TOKEN,
    [string]$Protocol = "http2",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"

$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $AltPython = Join-Path $RootDir "data-science\.venv\Scripts\python.exe"
    if (Test-Path $AltPython) {
        $VenvPython = $AltPython
    } else {
        Write-Error "Python virtual environment not found at $VenvPython"
        exit 1
    }
}

if (-not (Test-Path (Join-Path $BackendDir ".env")) -and (Test-Path (Join-Path $BackendDir ".env.example"))) {
    Copy-Item (Join-Path $BackendDir ".env.example") (Join-Path $BackendDir ".env")
    Write-Host "[INFO] Created backend\.env from backend\.env.example" -ForegroundColor Yellow
}

Write-Host "[INFO] Applying Alembic migrations (preserving existing SQLite records)..." -ForegroundColor Cyan
Push-Location $BackendDir
try {
    & $VenvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic migration failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

$OutLog = Join-Path $BackendDir "uvicorn.out.log"
$ErrLog = Join-Path $BackendDir "uvicorn.err.log"

Write-Host "[INFO] Starting FastAPI backend on http://127.0.0.1:$Port ..." -ForegroundColor Cyan
$BackendProc = Start-Process `
    -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $OutLog `
    -RedirectStandardError $ErrLog `
    -PassThru `
    -NoNewWindow

try {
    $Healthy = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($BackendProc.HasExited) {
            Write-Host "[ERROR] FastAPI exited unexpectedly. Check $ErrLog" -ForegroundColor Red
            if (Test-Path $ErrLog) { Get-Content $ErrLog -Tail 30 }
            exit 1
        }
        try {
            $Resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2
            if ($Resp.StatusCode -eq 200) {
                $Healthy = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }

    if (-not $Healthy) {
        throw "Backend health check at http://127.0.0.1:$Port/api/health did not respond within 30s."
    }

    Write-Host "[OK] FastAPI backend is healthy at http://127.0.0.1:$Port/api/health" -ForegroundColor Green

    if ($Provider -eq "ngrok" -and -not $TunnelName -and -not $TunnelToken) {
        $NgrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
        if (-not $NgrokCmd) {
            throw "ngrok CLI not found on PATH. Install with: winget install --id Ngrok.Ngrok -e"
        }
        Write-Host "[INFO] Starting ngrok tunnel -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
        Write-Host "[TIP] Once connected, set in Vercel or Settings -> Backend API Base URL:" -ForegroundColor Yellow
        Write-Host "      VITE_API_BASE_URL=https://<your-ngrok-domain>/api" -ForegroundColor Yellow
        Write-Host ""
        if ($NgrokDomain) {
            & $NgrokCmd.Source http "--url=$NgrokDomain" $Port
        } else {
            & $NgrokCmd.Source http $Port
        }
    } else {
        $CloudflaredCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
        if ($CloudflaredCmd) {
            $CloudflaredExe = $CloudflaredCmd.Source
        } else {
            $Candidates = @(
                "$env:ProgramFiles\cloudflared\cloudflared.exe",
                "${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe",
                "$env:LOCALAPPDATA\Microsoft\WinGet\Links\cloudflared.exe"
            )
            $CloudflaredExe = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
        }
        if (-not $CloudflaredExe) {
            throw "cloudflared.exe not found. Install it with: winget install --id Cloudflare.cloudflared -e"
        }

        if ($TunnelToken) {
            Write-Host "[INFO] Starting Cloudflare Tunnel via token (--protocol $Protocol) -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
            & $CloudflaredExe tunnel --no-autoupdate --protocol $Protocol run --token $TunnelToken
        } elseif ($TunnelName) {
            Write-Host "[INFO] Starting named Cloudflare Tunnel '$TunnelName' (--protocol $Protocol) -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
            & $CloudflaredExe tunnel --no-autoupdate --protocol $Protocol run $TunnelName
        } else {
            Write-Host "[INFO] Starting Cloudflare Quick Tunnel (--protocol $Protocol) -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
            & $CloudflaredExe tunnel --no-autoupdate --protocol $Protocol --url "http://127.0.0.1:$Port"
        }
    }
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "`n[INFO] Stopping FastAPI backend (PID $($BackendProc.Id))..." -ForegroundColor Cyan
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
