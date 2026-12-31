# APEX BI — Phase 10 Report: Bulletproof Post-API-Key AI Pipeline

**Status:** Complete & Verified (Live 4-Dataset Gemini E2E + Full Regression Gate Green)
**Scope:** Key verification, circuit breaker & schema sanitization, semantic BI math validation, deterministic narrative fallback, SSE resilience, and UX hardening.

---

## 1. Files Created / Modified

### Backend (`apps/api/`)
- `ai/settings_store.py` — Added monotonic settings generation counter (`get_settings_generation()`) bumped on save/delete so circuit-breaker state resets cleanly on hot-reload.
- `ai/provider.py` — Added non-reversible SHA-256 key fingerprinting (`_key_fingerprint()`), `_GeminiCircuitBreaker` (permanent skip on `400 API_KEY_INVALID` / `401` / `403`, 50s cooldown on `429`), `reset_gemini_circuit_breaker()`, `sanitize_json_schema_for_gemini()` (dereferences `$defs`/`$ref`, flattens `anyOf [T, null]` to `nullable: true`, strips `$schema`, `$id`, `$defs`, `definitions`, `title`, `description`, `default`, `additionalProperties`, `examples`, `minLength`, `maxLength`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `minItems`, `maxItems`, `pattern`), schema-only HTTP `400` downgrade fallback, and `reasoning_model -> fast_model` automatic fallback on `404`/`408`/`500`/`502`/`503`/`504`/timeout.
- `api/v1/settings.py` — Upgraded `_probe_gemini_key()` to run a **structured JSON probe** (`{"status":"ok"}`, `responseMimeType: "application/json"`, `maxOutputTokens: 32`) via native `x-goog-api-key` and strictly parse JSON before marking a key valid. *(Note: `_test_openai_compat()` at line 443 continues to verify `GET /models` only so zero-cost local routers without strict JSON mode remain connectable.)*
- `ai/sql_guard.py` *(New)* — Added `classify_semantic_role()`, `validate_semantic_sql()` (blocks `SUM()` on `identifier` / `non_additive_measure`, flags unguarded division and percentage `SUM` mismatches), `rewrite_safe_divisions()` (AST `a / b` -> `a / NULLIF(b, 0)`), `has_finite_numeric_rows()`, and `build_deterministic_fallback_blueprint()`.
- `ai/context_builder.py` — Added `column_roles` and enriched schema context with quoted identifiers, DuckDB types, semantic roles, and `null_pct`.
- `ai/schemas.py` — Added `repaired_claims_count`, `fallback_used`, and `verified` to `FactCheckReport`; added `ChartBlueprint._clamp_presentation_bounds()` (`@model_validator(mode="before")`) to defensively clamp LLM-emitted visual indices (`color_slot` 1..8, `axis_index` 0..1, `col_span` 1..12, `row_span` 1..6, `order >= 0`) without modifying SQL or math.
- `ai/fact_checker.py` — Added word scale suffixes (`thousand`/`million`/`billion`/`trillion`), multipliers (`x`), strict sign parity (`+12%` rejected against `-12%`), rounding tolerance (`<= 0.5%` relative / `<= 0.01` absolute), and `build_deterministic_summary()` (omits unpooled row counts so deterministic fallback prose self-verifies at 100%).
- `ai/orchestrator.py` — Wired grounded quoted-identifier/role Stage 2 prompt + presentation-bound guidance, `rewrite_safe_divisions()`, `validate_semantic_sql()`, `has_finite_numeric_rows()`, safety-floor activation when 0 widgets survive, Pass 3 `build_deterministic_summary()`, and **graceful Stage 4 fallback** (`narration_provider_error_fallback`) when narration hits transient provider errors (`503`/`429`) so verified Stage 3 KPIs and charts are never discarded.
- `ai/copilot.py` — Wired semantic SQL guard, `rewrite_safe_divisions()`, finite-value check, and Pass 3 `build_deterministic_summary()`.
- `api/v1/dashboard.py` & `api/v1/chat.py` — Added `_ACTIVE_BUILDS` per-workspace lock (`409 build_already_running`), `: keepalive\n\n` SSE heartbeats every `10s`, and `request.is_disconnected()` cleanup.
- `tests/test_phase9_ai_settings.py` — Updated mocked Gemini `generateContent` probe response from `"OK"` to `'{"status":"ok"}'`.
- `tests/test_phase10_ai_accuracy_stability.py` *(New)* — Added 10 regression tests covering schema sanitization, semantic SQL guard + division rewrite, fact-checker sign/scale/word/deterministic summary, circuit breaker dead-key skip + reasoning-to-fast fallback, schema `400` downgrade, non-JSON probe rejection, messy-header self-heal + broken-chart isolation + fallback summary, tiny all-categorical safety floor, concurrent build `409` lock, and `ChartBlueprint` presentation-bound clamping.

### Frontend (`apps/web/src/`)
- `lib/api/schemas.ts` — Added optional `repaired_claims_count`, `fallback_used`, and `verified` to strict `FactCheckReportSchema` so Zod v4 validates Phase 10 payloads without rejecting SSE/dashboard envelopes.
- `components/workspace/PipelineStepper.tsx` — Added **Retry Build** and **Check AI Settings** error recovery actions.
- `components/copilot/CopilotDrawer.tsx` — Prioritized true business revenue/profit/MRR/ARR metrics over `unit_price`/rates/IDs in starter chips.
- `components/ui/sonner.tsx` — Made toast placement responsive (`top-center`, `visibleToasts={1}`, collapsed on `<640px`; `bottom-right`, `expand`, `visibleToasts={3}` on desktop).

---

## 2. Verification Commands & Exact Results

| Check | Command | Result |
| :--- | :--- | :--- |
| Ruff Format | `uv run --directory apps/api ruff format .` | `53 files left unchanged` |
| Ruff Lint | `uv run --directory apps/api ruff check .` | `All checks passed!` |
| Backend Pytest (solo) | `uv run --directory apps/api pytest -v` | **`162 passed, 1 deselected in 36.89s`** (includes `10/10` Phase 10 tests) |
| Bandit SAST | `uv run --directory apps/api bandit -r . -ll -x ./tests,./.venv` | `12,569` LOC scanned, **`High: 0`**, `Medium: 27` (`B608` dynamic DuckDB identifier templates confined inside `sqlglot` sandbox), `Low: 11`, `#nosec: 0` |
| Canonical Contracts | `npm run test:contracts` | **`19/19` pass** (`473.8ms`) |
| Frontend Unit Tests | `npm run test:web` | **`42/42` pass** across `9` test files (`9.14s`) |
| TypeScript | `npm run typecheck` | Exit `0` (`@apex-bi/contracts` + `@apex-bi/web`) |
| ESLint | `npm run lint` | Exit `0` |
| Production Build | `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000 npm run build` | Next.js `16.5.3` Turbopack clean exit `0` |
| 5-Metric Purity Scan | PowerShell scan on `apps/web/src` (`63` files) | `RAW_COLOR: 0`, `DANGER/TS_IGNORE: 0`, `TS_ANY: 0`, `CONTAIN_LABEL: 0`, `UNMAPPED_TW: 0` |

---

## 3. Live 4-Dataset Gemini E2E Verification (`gemini-3.5-flash-lite`)

Executed via temporary workspace root (zero secret output; `2` masked env keys: `AQ.A...oFcg`, `AQ.A...bzBw`; `LIVE_ALL_OK=TRUE`, `LIVE_EXIT=0`):

| Dataset / Query | Rows (Cleaned) | Upload (s) | Total (s) | KPIs / Charts | Self-Heal Retries | Omitted | Lineage OK | Fact-Check | Unverified Claims |
| :--- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :--- | ---: |
| `ecommerce_dirty.csv` | 24,250 | 0.42 | 15.13 | 5 / 6 | 0 | 0 | Yes | `passed` (12 claims) | 0 |
| `finance_multisheet.xlsx` | 5,000 | 0.19 | 18.67 | 5 / 6 | 0 | 0 | Yes | `corrected` (Pass 3 fallback, 2 repaired) | 0 |
| `saas_metrics_dirty.csv` | 10,000 | 0.20 | 19.24 | 6 / 7 | 0 | 0 | Yes | `passed` (15 claims) | 0 |
| `messy_headers_torture.csv` | 1,300 | 0.14 | 11.60 | 4 / 6 | 0 | 0 | Yes | `passed` (14 claims) | 0 |
| Copilot Q1 (`aggregation_top_category`) | — | — | 8.32 | inline chart | 0 | — | Yes | `passed` | 0 |
| Copilot Q2 (`root_cause_latest_month`) | — | — | 7.55 | waterfall + root cause | 0 | — | Yes | `passed` | 0 |

**Live Resilience Telemetry:** `SCHEMA_DOWNGRADES=0`, `PARSE_FALLBACKS=0`, `KEY_ROTATIONS=1` (live `429` rotated cleanly to backup key), `TRANSIENT_RETRIES=5` (live `503`/`429` absorbed automatically), `NARRATION_FALLBACKS=0`.

---

## 4. Key Discoveries Fixed During Verification
1. **Gemini Schema Grammar Limit (`400 INVALID_ARGUMENT`):** Even after dereferencing `$defs`/`$ref`, `minLength`/`maxLength`/`minItems`/`maxItems`/`minimum`/`maximum`/`pattern`/`description` caused Gemini's serving grammar to reject `DashboardBlueprint` on every first call. Stripping those constraints reduced schema downgrades from `4/4` to **`0/4`** (`RESULT=OK_NATIVE_SCHEMA`), with Pydantic v2 still enforcing all bounds locally.
2. **Zero-Indexed Presentation Fields:** Stripping `minimum`/`maximum` let Gemini occasionally emit `color_slot: 0`, triggering parse retries on `saas_metrics_dirty.csv`. Adding `ChartBlueprint._clamp_presentation_bounds()` eliminated all parse fallbacks (`PARSE_FALLBACKS=0`) without weakening `contracts/models.py` or analytical SQL validation.
3. **Stage 4 Narration Availability:** Previously, a transient `503`/`429` spike during initial Stage 4 narration aborted an already-verified Stage 3 dashboard. Stage 4 now logs `narration_provider_error_fallback` and delivers the verified `build_deterministic_summary()` report instead.
4. **Deterministic Summary Self-Verification:** `build_deterministic_summary()` previously embedded `row_count` prose even when `row_count` was not inside the `verified_results` pool, causing strict fact-checking to flag it. Removing unpooled `row_count` prose guarantees 100% self-verification (`verified: true`, `unverified_count: 0`).
5. **Strict Zod Envelope Parity:** Added optional Phase 10 `FactCheckReport` fields (`repaired_claims_count`, `fallback_used`, `verified`) to `apps/web/src/lib/api/schemas.ts`.

---

## 5. Definition of Done Checklist
- [x] Structured JSON probe during Gemini key verification + permanent/cooldown circuit breaker + reasoning-to-fast fallback.
- [x] Gemini JSON Schema sanitization verified live with `SCHEMA_DOWNGRADES=0`.
- [x] Semantic BI math validation (`sql_guard.py`), `NULLIF` division rewrite, finite checks, and deterministic safety-floor dashboard.
- [x] Upgraded numeric fact-checker (word scales, multipliers, strict sign parity, rounding tolerance, Pass 3 deterministic verified fallback).
- [x] SSE keepalives, disconnect cleanup, per-workspace `409` build lock, `PipelineStepper` recovery CTAs, revenue-prioritized starter chips, and responsive mobile toasts.
- [x] Zero secret leakage (all previews masked; zero raw keys printed or logged).
- [x] All backend, contract, frontend, purity, Bandit (`0 High`), and live 4-dataset Gemini E2E checks passing.
