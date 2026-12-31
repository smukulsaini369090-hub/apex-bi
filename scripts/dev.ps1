<#
.SYNOPSIS
    Starts APEX BI local development servers (FastAPI API + Next.js 16 Web).
    Compatible with Windows PowerShell 5.1 and PowerShell 7+.
#>
[CmdletBinding()]
param(
    [switch]$ApiOnly,
    [switch]$WebOnly,
    [switch]$SkipInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$ApiDir = Join-Path $RepoRoot "apps\api"
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"

function Assert-Command {
    param([Parameter(Mandatory = $true)][string]$Name)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found on PATH."
    }
}

Write-Host "[APEX BI] Repository root: $RepoRoot"

if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item -Path $EnvExample -Destination $EnvFile
    Write-Host "[APEX BI] Created .env from .env.example"
}

if (-not $WebOnly) {
    Assert-Command -Name "uv"
    if (-not $SkipInstall) {
        Write-Host "[APEX BI] Syncing Python environment with uv..."
        & uv sync --directory $ApiDir
        if ($LASTEXITCODE -ne 0) {
            throw "uv sync failed with exit code $LASTEXITCODE"
        }
    }
}

if (-not $ApiOnly) {
    Assert-Command -Name "node"
    Assert-Command -Name "npm"
    if (-not $SkipInstall -and -not (Test-Path (Join-Path $RepoRoot "node_modules"))) {
        Write-Host "[APEX BI] Installing workspace npm dependencies..."
        Push-Location $RepoRoot
        try {
            & npm install
            if ($LASTEXITCODE -ne 0) {
                throw "npm install failed with exit code $LASTEXITCODE"
            }
        } finally {
            Pop-Location
        }
    }
}

$ApiProc = $null
$WebProc = $null

try {
    if (-not $WebOnly) {
        Write-Host "[APEX BI] Starting FastAPI on http://127.0.0.1:8000 ..."
        $ApiProc = Start-Process -FilePath "uv" `
            -ArgumentList @("run", "--directory", "`"$ApiDir`"", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000", "--reload") `
            -WorkingDirectory $RepoRoot `
            -PassThru `
            -NoNewWindow
    }

    if (-not $ApiOnly) {
        Write-Host "[APEX BI] Starting Next.js 16 on http://127.0.0.1:3000 ..."
        $WebProc = Start-Process -FilePath "cmd.exe" `
            -ArgumentList @("/c", "npm", "run", "dev:web") `
            -WorkingDirectory $RepoRoot `
            -PassThru `
            -NoNewWindow
    }

    Write-Host "[APEX BI] Running. Press Ctrl+C to stop both services."
    while ($true) {
        Start-Sleep -Milliseconds 500
        if ($null -ne $ApiProc -and $ApiProc.HasExited) {
            Write-Warning "[APEX BI] API process exited with code $($ApiProc.ExitCode)."
            break
        }
        if ($null -ne $WebProc -and $WebProc.HasExited) {
            Write-Warning "[APEX BI] Web process exited with code $($WebProc.ExitCode)."
            break
        }
    }
} finally {
    if ($null -ne $ApiProc -and -not $ApiProc.HasExited) {
        Write-Host "[APEX BI] Stopping API process..."
        Stop-Process -Id $ApiProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $WebProc -and -not $WebProc.HasExited) {
        Write-Host "[APEX BI] Stopping Web process..."
        Stop-Process -Id $WebProc.Id -Force -ErrorAction SilentlyContinue
    }
}
