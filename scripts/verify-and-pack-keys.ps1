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
    best_fast = ""
    best_reason = ""
    async with httpx.AsyncClient(timeout=15.0) as client:
        for i, k in enumerate(keys):
            chk, _, fast, reason = await _probe_gemini_key(client, k, None, None)
            print(f"  [{i + 1}] {mask_api_key(k)} -> {chk.status} (HTTP {chk.http_status}) {chk.reason}")
            if chk.status == "valid":
                valid_indices.append(i)
                if not best_fast and fast:
                    best_fast = fast
                if not best_reason and reason:
                    best_reason = reason
    print("__VALID_META__=" + json.dumps({
        "indices": valid_indices,
        "fast": best_fast,
        "reasoning": best_reason,
    }))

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
$bestFast = ""
$bestReason = ""
foreach ($line in $probeOut) {
    $txt = $line.ToString()
    if ($txt.StartsWith("__VALID_META__=")) {
        $meta = ($txt.Substring("__VALID_META__=".Length) | ConvertFrom-Json)
        $validIndices = @($meta.indices)
        $bestFast = [string]$meta.fast
        $bestReason = [string]$meta.reasoning
    } else {
        Write-Host $txt
    }
}

if ($probeExit -ne 0 -or $validIndices.Count -eq 0) {
    Write-Host "[APEX BI] Zero keys passed verification. Nothing written or copied." -ForegroundColor Red
    exit 1
}

$validKeys = @($validIndices | ForEach-Object { $candidates[[int]$_] })
$joinedValid = ($validKeys -join ",")
$primaryKey = $validKeys[0]

# Update local gitignored .env atomically (zero plaintext echoed)
$envPath = Join-Path $RepoRoot ".env"
$envExample = Join-Path $RepoRoot ".env.example"
if (-not (Test-Path $envPath) -and (Test-Path $envExample)) {
    Copy-Item $envExample $envPath -Force
}
if (Test-Path $envPath) {
    $envLines = [System.Collections.Generic.List[string]]::new()
    $existing = [System.IO.File]::ReadAllLines($envPath, [System.Text.UTF8Encoding]::new($false))
    $updates = @{
        "LLM_PROVIDER"           = "gemini"
        "GEMINI_API_KEY"         = $primaryKey
        "GEMINI_API_KEYS"        = $joinedValid
    }
    if ($bestFast)   { $updates["GEMINI_FAST_MODEL"] = $bestFast }
    if ($bestReason) { $updates["GEMINI_REASONING_MODEL"] = $bestReason }
    $seen = @{}
    foreach ($ln in $existing) {
        $matched = $false
        foreach ($k in $updates.Keys) {
            if ($ln -match "^\s*$k\s*=") {
                $envLines.Add("$k=$($updates[$k])")
                $seen[$k] = $true
                $matched = $true
                break
            }
        }
        if (-not $matched) { $envLines.Add($ln) }
    }
    foreach ($k in $updates.Keys) {
        if (-not $seen.ContainsKey($k)) { $envLines.Add("$k=$($updates[$k])") }
    }
    $tmpEnv = "$envPath.tmp"
    [System.IO.File]::WriteAllText($tmpEnv, (($envLines -join "`n") + "`n"), [System.Text.UTF8Encoding]::new($false))
    Move-Item -Path $tmpEnv -Destination $envPath -Force
    Write-Host "[APEX BI] Updated local .env (gitignored, zero echo): $($validKeys.Count) verified key(s), fast=$bestFast" -ForegroundColor Green
}

$joinedValid | Set-Clipboard
Write-Host ""
Write-Host "[APEX BI] SUCCESS: $($validKeys.Count) of $($candidates.Count) key(s) verified & integrated locally!" -ForegroundColor Green
Write-Host "[APEX BI] Verified comma-separated pool copied to clipboard (zero echo)." -ForegroundColor Green
Write-Host "[APEX BI] Render Environment: paste clipboard into GEMINI_API_KEYS, 1st valid key into GEMINI_API_KEY."
if ($bestFast) {
    Write-Host "[APEX BI] Recommended Render models: GEMINI_FAST_MODEL=$bestFast  GEMINI_REASONING_MODEL=$bestReason"
}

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
