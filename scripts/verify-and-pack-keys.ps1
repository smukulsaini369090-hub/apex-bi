param(
    [switch]$SkipPush,
    [switch]$SkipOpen
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host "[APEX BI] Reading keys from clipboard (zero plaintext echo)..."
$clip = ""
try { $clip = (Get-Clipboard -Raw -ErrorAction SilentlyContinue) } catch {}
$candidates = @()
if ($clip) {
    $candidates = @($clip -split '[\r\n,]+' | ForEach-Object { $_.Trim() } | Where-Object { $_ -match '^(AQ\.|AIza)[A-Za-z0-9._-]{16,}$' } | Select-Object -Unique)
}

if ($candidates.Count -eq 0) {
    $sec = Read-Host "Clipboard had no Gemini keys. Paste comma-separated keys (hidden)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try {
        $raw = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $candidates = @($raw -split '[\r\n,]+' | ForEach-Object { $_.Trim() } | Where-Object { $_.Length -ge 16 } | Select-Object -Unique)
}

if ($candidates.Count -eq 0) {
    Write-Host "[APEX BI] No valid-looking keys found. Copy your keys (Ctrl+C) and re-run." -ForegroundColor Red
    exit 1
}

Write-Host "[APEX BI] Verifying $($candidates.Count) key(s) live via structured JSON probe..."
$pyScript = @'
import asyncio, json, sys, httpx
sys.path.insert(0, ".")
from ai.settings_store import mask_api_key
from api.v1.settings import _probe_gemini_key

async def main() -> None:
    keys = [ln.strip() for ln in sys.stdin.read().splitlines() if ln.strip()]
    valid_indices: list[int] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        for i, k in enumerate(keys):
            chk, _, fast, _ = await _probe_gemini_key(client, k, None, None)
            print(f"  [{i + 1}] {mask_api_key(k)} -> {chk.status} (HTTP {chk.http_status}) {chk.reason}")
            if chk.status == "valid":
                valid_indices.append(i)
    print("__VALID_INDICES__=" + json.dumps(valid_indices))

asyncio.run(main())
'@

$tmpPy = Join-Path $env:TEMP "apex_verify_keys_$([Guid]::NewGuid().ToString('N').Substring(0,8)).py"
[System.IO.File]::WriteAllText($tmpPy, $pyScript, [System.Text.UTF8Encoding]::new($false))
$joinedStdin = ($candidates -join "`n")
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $probeOut = $joinedStdin | uv run --directory "$RepoRoot\apps\api" python $tmpPy 2>&1
    $probeExit = $LASTEXITCODE
} finally {
    Remove-Item $tmpPy -Force -ErrorAction SilentlyContinue
    $ErrorActionPreference = $prevEap
}

$validIndices = @()
foreach ($line in $probeOut) {
    $txt = $line.ToString()
    if ($txt.StartsWith("__VALID_INDICES__=")) {
        $jsonPart = $txt.Substring("__VALID_INDICES__=".Length)
        $validIndices = @($jsonPart | ConvertFrom-Json)
    } else {
        Write-Host $txt
    }
}

if ($probeExit -ne 0 -or $validIndices.Count -eq 0) {
    Write-Host "[APEX BI] Zero keys passed verification. Nothing copied to clipboard." -ForegroundColor Red
    exit 1
}

$validKeys = @($validIndices | ForEach-Object { $candidates[[int]$_] })
($validKeys -join ",") | Set-Clipboard
Write-Host ""
Write-Host "[APEX BI] SUCCESS: $($validKeys.Count) of $($candidates.Count) key(s) verified!" -ForegroundColor Green
Write-Host "[APEX BI] Verified comma-separated pool copied to clipboard (zero echo)." -ForegroundColor Green
Write-Host "[APEX BI] Paste into Render GEMINI_API_KEYS (Ctrl+V) and first key into GEMINI_API_KEY."

if (-not $SkipPush) {
    Write-Host ""
    Write-Host "[APEX BI] Pushing latest fixes to GitHub (triggers Render auto-rebuild)..."
    git push origin main
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[APEX BI] git push failed — run 'git push origin main' manually." -ForegroundColor Yellow
    }
}

if (-not $SkipOpen) {
    Start-Process "https://dashboard.render.com/web/srv-dcrt5gcs728c73duem7g/env"
}
