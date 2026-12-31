# Phase 3 Verification Report — Multi-Agent Gemini AI Brain & Autonomous Dashboard Architect

**Project:** APEX BI  
**Phase:** 3  
**Status:** Complete & Verified  
**Date:** 2026-12-31

---

## 1. Files Created / Modified

### Dependencies, Config & Storage
- `apps/api/pyproject.toml` — Added `google-genai==3.12.0`, promoted `httpx>=0.28.0` to runtime dependencies, registered `@pytest.mark.live_llm` marker (deselected by default). Installing `google-genai` also pulled in `httpx2==2.18.4`, eliminating the previous Starlette testclient warning.
- `apps/api/core/config.py` — Added `llm_timeout_sec`, `llm_max_retries`, `dashboard_max_sql_concurrency`, `openai_compat_fast_model`, and `openai_compat_reasoning_model` (falling back cleanly to `openai_compat_model`).
- `apps/api/engine/errors.py` — Added `LLMNotConfiguredError` (`503`) and `LLMProviderError` (`502`).
- `apps/api/engine/storage.py` — Added `dashboards` table in `meta.sqlite` plus `save_dashboard_spec()` and `load_dashboard_spec()`.
- `.env.example` — Documented the new LLM timeout, retry, concurrency, and dual-tier OpenAI-compatible env keys.

### AI Orchestration Engine (`apps/api/ai/`)
- `apps/api/ai/__init__.py`
- `apps/api/ai/schemas.py` — Planning, narrative, and audit models: `DomainStrategy`, `KPIBlueprint`, `ChartBlueprint`, `DashboardBlueprint`, `SelfHealedSQL`, `NarrativeDraft`, `FactCheckClaim`, `FactCheckReport`, `DashboardEnvelope`.
- `apps/api/ai/provider.py` — `LLMProvider` protocol with:
  - `GeminiProvider`: official **`google-genai` v3.12.0** SDK (`client.aio.models.generate_content` / `generate_content_stream`, verified `GenerateContentConfig.response_json_schema`), dual tiers (`GEMINI_FAST_MODEL` / `GEMINI_REASONING_MODEL`).
  - `OpenAICompatProvider`: pluggable `httpx.AsyncClient` adapter supporting `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`, and dual model tiers (`resolved_openai_fast_model` / `resolved_openai_reasoning_model`).
  - Resilience: CSPRNG-jittered exponential backoff (`secrets.randbelow`, zero `S311`/`B311`) honoring `Retry-After` on HTTP `429`/`500`/`502`/`503`/`504` and network timeouts; 3-tier structured-output fallback (`json_schema` -> `json_object` -> `plain` + fenced/brace-balanced JSON extraction + Pydantic v2 validation).
  - Secret hygiene: zero logging of API keys, auth headers, or raw PII.
- `apps/api/ai/context_builder.py` — Builds a compact `DatasetContext` strictly from `DatasetProfile`, `DataHealthReport`, DuckDB `DESCRIBE dataset_cleaned`, and max 5 sample rows. Every column flagged in `pii_warnings` (plus defense-in-depth name patterns) is masked with `[REDACTED_<TYPE>]`, inline email/phone/SSN/CC strings are scrubbed, `top_findings` strips masked PII samples so zero domains or last-4 digits leak into prompts, and all metadata is delimited inside `<UNTRUSTED_DATASET_METADATA>` with explicit anti-prompt-injection framing.
- `apps/api/ai/fact_checker.py` — Deterministic numeric verification flattening executed KPI/chart JSON results and verifying every currency, percentage, compact (`K`/`M`/`B`/`T`), comma-formatted, and decimal numeric claim in prose within precision-aware rounding tolerance (handling ratios vs `%` and rounded compact units like `$1.54M` vs `1537197.12`). Includes `scrub_unverified_sentences()` as last-resort guard.
- `apps/api/ai/orchestrator.py` — 5-stage async streaming generator:
  - Stage 1 (`domain_strategy`, FAST tier)
  - Stage 2 (`blueprint_planning`, REASONING tier)
  - Stage 3 (`verified_execution`, bounded-concurrency `sql_sandbox` execution + up to 3 automatic LLM self-healing retries per widget + deterministic Python `delta_abs`/`delta_pct`/`delta_direction` math + graceful per-widget omission after 3 failed retries)
  - Stage 4 (`executive_narration`, REASONING tier over verified JSON pool only + deterministic fact-check + 1 automatic correction pass + deterministic sentence scrubbing if still unverified)
  - Stage 5 (`persistence`, strict canonical `contracts.models.DashboardSpec` validation and SQLite save)

### API Routes (`apps/api/api/v1/dashboard.py` & `apps/api/main.py`)
- `POST /api/v1/workspaces/{workspace_id}/dashboard/generate` — Fail-closed `404`/`503` pre-check before opening `text/event-stream` SSE (`stage_started`, `stage_completed`, `self_heal_retry`, `kpi_ready`, `chart_ready`, `fact_check_result`, `dashboard_complete`, `error`).
- `GET /api/v1/workspaces/{workspace_id}/dashboard` — Loads persisted `DashboardEnvelope` with live `is_stale` check comparing saved vs. current `dataset_version_hash`.
- Mounted `dashboard_router` in `apps/api/main.py`.

### Tests (`apps/api/tests/test_phase3_ai_pipeline.py`)
- 6 deterministic integration/unit tests (executed against real Phase 1+2 DuckDB sandboxes with `ecommerce_dirty.csv`, `finance_multisheet.xlsx`, and `saas_metrics_dirty.csv` using a scripted `LLMProvider` test double in `tests/` only) + 1 opt-in `@pytest.mark.live_llm` test.

---

## 2. Exact Verification Commands & Results

| Check | Command | Result |
| :--- | :--- | :--- |
| Dependency sync | `uv sync --directory apps/api` | **PASS** — `google-genai 3.12.0`, `httpx2 2.18.4` (15 packages installed) |
| Ruff format check | `uv run --directory apps/api ruff format --check .` | **PASS** — 34 files already formatted |
| Ruff lint check | `uv run --directory apps/api ruff check .` | **PASS** — All checks passed |
| Full Pytest suite | `uv run --directory apps/api pytest -v` | **PASS** — **106 passed, 1 deselected (`live_llm`), 0 warnings in 24.26s** |
| Bandit SAST scan | `bandit -r apps/api -ll -x tests,.venv -q` | **PASS (reviewed)** — **0 High, 0 new findings in Phase 3 modules** (`apps/api/ai/` and `api/v1/dashboard.py` clean); 8 pre-existing Medium `B608` and 5 Low from Phases 1–2 unchanged, 0 `# nosec` suppressions |
| Live HTTP SSE Smoke Test (`uvicorn` port `18003` + local OpenAI-compat stub port `18004`) | Upload `ecommerce_dirty.csv` -> stream `POST /dashboard/generate` -> `GET /dashboard` | **PASS** — Events: `stage_started -> stage_completed -> stage_started -> stage_completed -> stage_started -> kpi_ready -> chart_ready -> stage_completed -> stage_started -> fact_check_result -> stage_completed -> stage_started -> stage_completed -> dashboard_complete`; persisted `GET /dashboard`: `domain=ecommerce`, `kpis=1`, `charts=1`, `is_stale=False`, `fact_checked=True`; ports `18003`/`18004` clean |

---

## 3. Definition of Done & Guardrails Checklist

- [x] **Resilient Dual-Provider Abstraction:** Official `google-genai` v3.12.0 + `httpx.AsyncClient` OpenAI-compatible adapter, dual tiers, CSPRNG-jittered backoff on `429`/`503`/network errors, 3-tier JSON fallback, strict secret hygiene.
- [x] **Privacy & Prompt-Injection Boundary:** Never sends full rows; max 5 sample rows, PII columns deterministically replaced with `[REDACTED_<TYPE>]`, `top_findings` PII snippets scrubbed, `<UNTRUSTED_DATASET_METADATA>` delimiters.
- [x] **5-Stage Pipeline & 3x Self-Healing SQL Loop:** Self-heals bad columns and blocked SQLi attempts via sanitized error + schema feedback; gracefully omits permanently failing widgets after 3 retries; never emits fake numbers.
- [x] **Deterministic Fact-Checker:** Catches hallucinated `$99.99M`, triggers automatic correction pass, and scrubs residual unverified sentences if needed.
- [x] **SSE Streaming & Persistence:** Real-time ordered SSE stream ending in canonical `DashboardSpec` persisted in `meta.sqlite` with live `is_stale` version-hash detection.
- [x] **Zero Production Mocks:** Scripted `LLMProvider` exists strictly inside `apps/api/tests/`; live `@pytest.mark.live_llm` test opt-in via `RUN_LIVE_LLM_TESTS=1`.

---

## 4. Discovered Edge Cases & Architectural Decisions

1. **PII Snippet Scrubbing in `health_summary.top_findings`:** The first test run caught `HealthFinding.message` carrying masked email domains (`c***@example.test`) and phone last-4 digits (`***-***-2357`) inside `health_summary.top_findings`. Replaced `pii-*` finding text inside `context_builder.py` with `"Potential PII flagged in column '<col>' (redacted)."` so zero partial domains or phone suffixes ever enter LLM prompts.
2. **Zero-Warning Pytest:** `google-genai 3.12.0` installed `httpx2 2.18.4`, automatically removing the Starlette `TestClient` deprecation warning seen in Phases 0–2.
3. **PEP 695 Generic Syntax:** Adopted `def parse_structured_response[T: BaseModel](...)` to satisfy Ruff `UP047` cleanly.
4. **CSPRNG Backoff Jitter:** Used `secrets.randbelow(300)` instead of `random.uniform` so Bandit `B311` stays completely clean with zero suppressions.
5. **Opt-In Live LLM Verification:** Live Gemini / external OpenAI-compat execution was not invoked in this session (no key configured); opt-in test `test_live_llm_smoke_opt_in` is ready via `RUN_LIVE_LLM_TESTS=1 uv run --directory apps/api pytest -m live_llm`.
