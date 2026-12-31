# APEX BI — Phase 9 Completion Report
**Scope:** Zero-Terminal Frontend AI Setup Hub, Smart Provider Cards, Multi-Key 429 Failover, SSRF-Safe Live Probe API, Hot-Reload Runtime Store & 1-Click Desktop Launchers  
**Date:** 2026-12-31  
**Status:** Verified & Complete (100% Green)

---

## 1. Deliverables Summary

### Deliverable 1 — Canonical AI Settings Contracts (`packages/contracts/`)
Single-source-of-truth pipeline updated from `apps/api/contracts/models.py` → `packages/contracts/schemas/` → `packages/contracts/ts/src/index.ts` → `packages/contracts/fixtures/` (now **18** canonical schemas, **19/19** Zod v4 parity tests):
- `AISettingsStatus` (`status`, `source`, `provider`, `masked_keys`, `key_count`, `base_url`, `fast_model`, `reasoning_model`, `available_models`, `offline_features_ready`, `ai_features_ready`, `updated_at`)
- `AISettingsTestRequest` (`provider`, `api_keys` max 5, `base_url`, `fast_model`, `reasoning_model`)
- `AISettingsTestResult` (`ok`, `provider`, `http_status`, `headline`, `guidance`, `detected_models`, `recommended_fast_model`, `recommended_reasoning_model`, `verified_key_count`, `per_key_results`)
- `AISettingsSaveRequest` (`provider`, `api_keys` max 5, `base_url`, `fast_model`, `reasoning_model`, `keep_existing_keys`)
- Sub-model: `AIKeyCheckResult` (strictly masked previews — never plaintext secrets)

### Deliverable 2 — Backend Runtime Settings Store, Live Probe & Hot-Reload (`apps/api/`)
- **`apps/api/ai/settings_store.py`** *(new)*:
  - Atomic temp-file + `atomic_replace()` UTF-8 no-BOM persistence at `<workspace_root>/_system/ai_settings.json` (excluded by `.gitignore` under `data/workspaces/`, POSIX `0600` mode).
  - Resolution precedence: frontend saved file (`ai_settings.json`) → `.env` environment variables → Offline Analytics Mode (`disabled`).
  - `mask_api_key()` (`AQ.A...oFcg` / `AIza...Ub6Q` / `****`), `get_masked_status()` (zero plaintext secret egress), `save_ai_settings()` (supports `keep_existing_keys=true`), and `delete_ai_settings()`.
  - `validate_openai_base_url()` SSRF guard: blocks non-HTTP(S) schemes (`file://`, `ftp://`, `gopher://`), embedded URL credentials, remote unencrypted `http://`, link-local/unspecified/multicast IPs, query/fragment components, and cloud metadata hosts (`169.254.169.254`, `169.254.170.2`, `metadata.google.internal`, `fd00:ec2::254`); explicitly allows `http://localhost:*`, `http://127.0.0.1:*`, `http://[::1]:*`, and valid `https://` endpoints.
- **`apps/api/ai/provider.py`** *(modified)*:
  - Added dynamic `get_llm_provider(settings)` resolving from `settings_store` on every request so Save/Update/Disconnect hot-reloads with **zero server restart**.
  - Preserved `llm_disabled` error code when `settings.llm_provider == "disabled"` for Phase 3 backward compatibility (and `llm_not_configured` otherwise).
  - Verified `GeminiProvider` rotates across backup keys immediately on HTTP `401`/`403`/`429` before backoff.
- **`apps/api/api/v1/settings.py`** *(new)*:
  - `GET /api/v1/settings/ai`, `POST /api/v1/settings/ai/test`, `PUT /api/v1/settings/ai`, `DELETE /api/v1/settings/ai`.
  - Gemini live probe sends native `x-goog-api-key` header (never `Authorization: Bearer`, never `?key=` query param) to `GET https://generativelanguage.googleapis.com/v1beta/models?pageSize=100` + `POST .../models/{probe_model}:generateContent` (`maxOutputTokens: 16`, model ID regex allowlisted `^[A-Za-z0-9._-]{1,120}$`), preferring newer `3.x` / `flash-lite` models over deprecated `2.5` models, with plain-English `401`/`403`/`429`/`404` guidance.
  - OpenAI-compatible probe SSRF-validates `base_url` and auto-discovers models via `GET <base_url>/models`.
- **`apps/api/core/logging.py`, `apps/api/engine/storage.py`, `apps/api/api/v1/dashboard.py`, `apps/api/api/v1/chat.py`, `apps/api/main.py`** *(modified)*:
  - Added `api_keys` and `x-goog-api-key` to `_SECRET_FIELD_NAMES`.
  - Explicitly skipped `_`-prefixed directories in `list_workspaces()`.
  - Wired `get_llm_provider()` in dashboard & chat routes; mounted `settings_router` and reflected live effective provider in `GET /health`.
- **`apps/api/tests/test_phase9_ai_settings.py`** *(new — 22 tests)*: covers masking, SSRF matrix (12 blocked / 4 allowed URLs), JSON log redaction, cold-start → save → hot-reload → `keep_existing_keys` → masked GET → DELETE lifecycle, Gemini `x-goog-api-key` header & `401`/`403`/`429` guidance, OpenAI-compat `/models` auto-discovery + SSRF `400` block, and multi-key `429` rotation failover.

### Deliverable 3 — Frontend Smart Setup Cards, Header Status & Zero-503 UX (`apps/web/src/`)
- **`apps/web/src/components/settings/AiStatusBadge.tsx`** *(new)*: persistent header pill next to `Ask AI` (`AI Ready` emerald dot vs `Connect AI` neutral dot, hover tooltip with active provider/model).
- **`apps/web/src/components/settings/AiSetupCards.tsx`** *(new)*:
  - **Card 1 — Google Gemini:** external AI Studio link (`target="_blank" rel="noopener noreferrer"`), 3-step micro-guide, password-masked key input + Show/Hide + Clipboard Paste (graceful fallback), collapsible `+ Add backup keys` (up to 5 keys), collapsible `Advanced: Choose Models`, `Test & Connect` with per-key masked badges and plain-English error guidance.
  - **Card 2 — Local AI / Custom Router:** presets (`LiteLLM` 4000, `Ollama` 11434, `LM Studio` 1234, `Custom HTTPS`), optional Bearer key with masking + Paste, `Detect Models & Connect` with detected Fast/Reasoning model dropdowns.
  - **Card 3 — Offline Analytics Mode:** local zero-key feature checklist + `Continue Offline`.
  - **Connected State Management View:** masked key previews (`translate="no"`), editable Fast/Reasoning model selects/inputs (`keep_existing_keys: true`), `Save Models`, `Re-test`, `Update Keys / Switch Provider`, and `Disconnect` / `Reset UI Override`.
- **`apps/web/src/components/settings/AiSetupDialog.tsx`** *(new)*: `shadcn/ui` `Dialog` (`z-[400]`, `overscroll-contain`) showing contextual resume copy for `Build Dashboard` / `Ask AI` auto-intercepts.
- **Wiring (`ApexWorkspace.tsx`, `CommandPalette.tsx`, `CopilotDrawer.tsx`, `client.ts`, `workspaceStore.ts`, `uxCopy.ts`, `popover.tsx`, `sonner.tsx`):**
  - Proactive offline check + HTTP `503` catch in both `Build Dashboard` and `Ask AI` opens `AiSetupDialog` and **auto-resumes** the pending action once connected (zero raw 503 errors).
  - Optional collapsible `Step 0 (Optional): Connect AI in 30 seconds` banner on onboarding (`max-w-5xl` balanced width).
  - `AI Settings & API Keys` entry in `Ctrl+K` Command Palette.
  - `apps/web/src/components/__tests__/phase9AiSetup.test.tsx` *(new — 5 tests)*.

### Deliverable 4 — 1-Click Local Launchers & Docs
- **`Start APEX BI.bat`** *(new, CRLF)*: checks `uv`/`node` with download URLs, performs first-run `uv sync` / `npm install` only if missing, invokes `"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"` explicitly (zero bare `powershell` invocations — immune to `PATH` shadowing), launches `scripts\dev.ps1 -SkipInstall`, and opens `http://localhost:3000` once HTTP 200 responds.
- **`Start APEX BI.command`** *(new, POSIX LF)*: checks `uv`/`node`, auto-installs if missing, opens `http://localhost:3000` via `open`/`xdg-open`, and runs `scripts/dev.sh --skip-install`.
- **`README.md`** *(modified)*: promoted 1-click launchers to Quickstart #1 and updated contract count (`18` schemas).

---

## 2. `impeccable` & `web-design-guidelines` Findings Fixed During Phase 9

| File & Location | Issue | Fix Applied |
| :--- | :--- | :--- |
| `apps/web/src/components/settings/AiSetupCards.tsx` (7 inputs/selects) | `focus:outline-none` without `:focus-visible` ring replacement | Switched all controls to `focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring` |
| `apps/web/src/components/settings/AiSetupCards.tsx` (masked keys, inputs) | Missing `name`/`autoComplete="url"`/`spellCheck={false}`/`translate="no"` | Added semantic attributes and `translate="no"` on masked key pills |
| `apps/web/src/components/settings/AiSetupCards.tsx` (`Recommended` badge & active preset chip) | Axe `[serious] color-contrast` on Porcelain Light (`text-accent-fg` over `bg-accent-subtle`) | Mapped foreground to `text-ink` on `bg-accent-subtle` and added `whitespace-nowrap shrink-0` |
| `apps/web/src/components/workspace/ApexWorkspace.tsx` (onboarding container) | `max-w-4xl` squeezed 3 Smart Setup Cards, wrapping `Google Gemini` | Widened onboarding container to `max-w-5xl` + `flex-wrap` header on Card 1 |
| `apps/web/src/components/ui/popover.tsx` | `z-50` risked clipping inside `z-[400]` Dialog/Sheet | Raised to `z-[500]` matching Tooltip/DropdownMenu hierarchy |
| `apps/web/src/components/ui/sonner.tsx` | Collapsed toast stack faded background toast text below WCAG AA contrast | Enabled `expand visibleToasts={3}` so stacked toasts remain at full contrast |
| `apps/web/e2e/apex-e2e.spec.ts` | `document.getAnimations({ subtree: true })` failed strict `tsc` (`TS2554`) | Changed to zero-arg `document.getAnimations()` |

---

## 3. Verification Results (All Executed After Final Edits)

| Gate | Command | Result |
| :--- | :--- | :--- |
| **Contracts Parity** | `npm run test:contracts` | **19/19 passed** (`18` canonical schemas) |
| **Frontend Tests** | `npm run test:web` | **9/9 files, 41/41 passed** |
| **TypeScript Strict** | `npm run typecheck` | **0 errors** (contracts + web) |
| **ESLint** | `npm run lint` | **0 errors, 0 warnings** |
| **Next.js 16 Prod Build** | `npm run build` (`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`) | **Clean** (Turbopack, static prerender) |
| **Frontend Purity Scan** | `apps/web/src` (`63` files) | `RAW_COLOR_MATCHES: 0`, `DANGEROUS_HTML_OR_TSIGNORE_MATCHES: 0`, `TS_ANY_MATCHES: 0`, `RUNTIME_CONTAIN_LABEL_MATCHES: 0`, `UNMAPPED_TW_COLOR_MATCHES: 0` |
| **Playwright + Axe E2E** | Isolated cold-start runner (`apex-e2e.spec.ts`) | **1 passed (`19.4s`)** — `0` critical/serious Axe WCAG 2.2 AA violations across all views (including Smart Setup Cards & Dialog) in both `oled` & `light` (`1440×900` & `390×844`), `0` console/page/overflow errors |
| **Backend Format** | `uv run --directory apps/api ruff format --check .` | **51 files already formatted** |
| **Backend Lint** | `uv run --directory apps/api ruff check .` | **All checks passed** |
| **Backend Security** | `bandit -r apps/api -ll -x apps/api/tests,apps/api/.venv` | **0 High** (`19` pre-existing Medium Low-conf `B608`, `11` Low, `0` `#nosec`, `0` new Phase 9 findings) |
| **Backend Tests (Solo)** | `uv run --directory apps/api pytest -v` | **150 passed, 1 deselected (`34.10s`)** |
| **Launchers Check** | CRLF/LF + bare `powershell` scan | `Start APEX BI.bat` = CRLF (explicit `powershell.exe` only); `Start APEX BI.command` = LF |
| **Teardown Hygiene** | Temp ports `18010`, `18011`, `13010` + `test-results/` | `BUSY_E2E_PORTS: []`; temp artifacts removed |
