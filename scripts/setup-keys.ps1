<#
.SYNOPSIS
    Automated, zero-echo Gemini API key setup, live verification, and APEX BI launcher.
    Compatible with Windows PowerShell 5.1 and PowerShell 7+.
#>
[CmdletBinding()]
param(
    [switch]$NoStart,
    [switch]$SkipTest
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"
$ApiDir = Join-Path $RepoRoot "apps\api"

function ConvertFrom-SecurePlain {
    param([Parameter(Mandatory = $true)][System.Security.SecureString]$SecureValue)
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureValue)
    try {
        return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    } finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

Write-Host "[APEX BI] Repo: $RepoRoot"

if (-not (Test-Path $EnvFile)) {
    if (-not (Test-Path $EnvExample)) {
        throw "Missing .env.example at $EnvExample"
    }
    Copy-Item -Path $EnvExample -Destination $EnvFile
    Write-Host "[APEX BI] Created .env from .env.example"
}

Write-Host ""
Write-Host "Paste your PRIMARY Gemini API key (AIza...) and press Enter (input is hidden):"
$primarySec = Read-Host -AsSecureString
$primary = (ConvertFrom-SecurePlain $primarySec).Trim()
if (-not $primary) {
    throw "Primary Gemini API key cannot be empty."
}

Write-Host "Paste BACKUP keys comma-separated (or press Enter to skip; input is hidden):"
$backupSec = Read-Host -AsSecureString
$backupRaw = (ConvertFrom-SecurePlain $backupSec).Trim()

$pool = New-Object System.Collections.Generic.List[string]
$pool.Add($primary)
if ($backupRaw) {
    foreach ($part in ($backupRaw -split ",")) {
        $clean = $part.Trim()
        if ($clean -and (-not $pool.Contains($clean))) {
            $pool.Add($clean)
        }
    }
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$existing = [System.IO.File]::ReadAllLines($EnvFile, $utf8NoBom)
$updated = New-Object System.Collections.Generic.List[string]
$seenProvider = $false
$seenPrimary = $false
$seenPool = $false

foreach ($line in $existing) {
    if ($line -match "^LLM_PROVIDER=") {
        $updated.Add("LLM_PROVIDER=gemini")
        $seenProvider = $true
    } elseif ($line -match "^GEMINI_API_KEY=") {
        $updated.Add("GEMINI_API_KEY=$primary")
        $seenPrimary = $true
    } elseif ($line -match "^GEMINI_API_KEYS=") {
        $updated.Add("GEMINI_API_KEYS=$($pool -join ',')")
        $seenPool = $true
    } else {
        $updated.Add($line)
    }
}

if (-not $seenProvider) { $updated.Add("LLM_PROVIDER=gemini") }
if (-not $seenPrimary) { $updated.Add("GEMINI_API_KEY=$primary") }
if (-not $seenPool) { $updated.Add("GEMINI_API_KEYS=$($pool -join ',')") }

[System.IO.File]::WriteAllLines($EnvFile, $updated, $utf8NoBom)
Write-Host "[APEX BI] Saved $($pool.Count) key(s) to local .env (gitignored, zero echo)."

if (-not $SkipTest) {
    Write-Host "[APEX BI] Running live Gemini connectivity test..."
    Push-Location $RepoRoot
    try {
        $env:RUN_LIVE_LLM_TESTS = "1"
        & uv run --directory $ApiDir pytest tests/test_phase3_ai_pipeline.py -m live_llm -v
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "[APEX BI] Live Gemini test exited with code $LASTEXITCODE. Check key quota/type before generating dashboards."
        } else {
            Write-Host "[APEX BI] Live Gemini test PASSED!"
        }
    } finally {
        Remove-Item Env:RUN_LIVE_LLM_TESTS -ErrorAction SilentlyContinue
        Pop-Location
    }
}

if (-not $NoStart) {
    Write-Host "[APEX BI] Launching FastAPI (8000) + Next.js (3000)..."
    & (Join-Path $PSScriptRoot "dev.ps1")
}
