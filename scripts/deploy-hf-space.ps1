param(
    [Parameter(Mandatory = $false)]
    [string]$SpaceName = "apex-bi-api"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not (Get-Command hf -ErrorAction SilentlyContinue)) {
    Write-Host "[APEX BI] Hugging Face CLI ('hf') not found. Install via: pip install huggingface_hub" -ForegroundColor Red
    exit 1
}

Write-Host "[APEX BI] Checking Hugging Face login..."
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$whoami = hf auth whoami 2>&1
$whoamiExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($whoamiExit -ne 0) {
    Write-Host "[APEX BI] Not logged in yet. Run: hf auth login (choose 'Enter a token')." -ForegroundColor Yellow
    exit 1
}
$hfUser = ($whoami | Where-Object { $_ -notmatch '^Hint:|^To update,' } | Select-Object -First 1).ToString().Trim()
if ($hfUser -match 'user:\s*(\S+)') { $hfUser = $Matches[1] }
$repoId = "$hfUser/$SpaceName"
Write-Host "[APEX BI] Target Space: $repoId"

# Build lean staging folder matching apps/api/Dockerfile context
$stage = Join-Path $env:TEMP "apex_hf_space_stage_$([Guid]::NewGuid().ToString('N').Substring(0,8))"
New-Item -ItemType Directory -Path "$stage\apps\api" -Force | Out-Null
New-Item -ItemType Directory -Path "$stage\data\benchmarks" -Force | Out-Null

Copy-Item "$RepoRoot\deploy\hf-space\README.md" "$stage\README.md" -Force
Copy-Item "$RepoRoot\apps\api\Dockerfile" "$stage\Dockerfile" -Force
Copy-Item "$RepoRoot\apps\api\*" "$stage\apps\api" -Recurse -Force
Get-ChildItem "$stage\apps\api" -Recurse -Force | Where-Object {
    $_.Name -in @('.venv', '__pycache__', '.pytest_cache', '.ruff_cache', 'tests', 'data')
} | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

foreach ($f in @("ecommerce_dirty.csv", "finance_multisheet.xlsx", "saas_metrics_dirty.csv")) {
    Copy-Item "$RepoRoot\data\benchmarks\$f" "$stage\data\benchmarks\$f" -Force
}

hf repos create $repoId --type space --sdk docker --public --flavor cpu-basic --exist-ok
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
hf upload $repoId $stage . --type space
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue

$spaceUrl = "https://$($hfUser.ToLower())-$($SpaceName.ToLower()).hf.space"
Write-Host "[APEX BI] Uploaded! Space URL (once built): $spaceUrl" -ForegroundColor Green
Write-Host "[APEX BI] Set these Space Variables/Secrets in HF Settings:"
Write-Host "  APEX_PUBLIC_MODE = true"
Write-Host "  APEX_ENV         = production"
Write-Host "  PORT             = 7860"
Write-Host "  APEX_CORS_ORIGINS = https://apex-bi.vercel.app"
Write-Host "  GEMINI_API_KEY   = <optional Secret>"
Write-Host "[APEX BI] Then wire Vercel:"
Write-Host "  npx vercel env add NEXT_PUBLIC_API_BASE_URL production  (value: $spaceUrl)"
Write-Host "  npx vercel deploy --prod --yes"
