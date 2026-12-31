"""Deterministic numeric fact-checker verifying narrative claims against JSON query outputs."""

from __future__ import annotations

import math
import re

from ai.schemas import FactCheckClaim, FactCheckReport

_SUFFIX_SCALE = {
    "k": 1_000.0,
    "m": 1_000_000.0,
    "b": 1_000_000_000.0,
    "t": 1_000_000_000_000.0,
    "thousand": 1_000.0,
    "million": 1_000_000.0,
    "billion": 1_000_000_000.0,
    "trillion": 1_000_000_000_000.0,
}

# Match currency, percentages, multipliers, compact suffixes, word scales, comma ints & decimals.
_CLAIM_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?P<sign>[+\-])?"
    r"(?P<curr>[$₹€£¥])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<suffix>thousand|million|billion|trillion|[KMBTkmbt]))?"
    r"(?P<mult>x)?"
    r"(?P<pct>%)?"
    r"(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z)?)?\b")
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
_QUARTER_RE = re.compile(r"\bQ[1-4]\b")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def flatten_numeric_pool(verified_results: dict[str, object]) -> dict[str, float]:
    """Flatten executed KPI/Chart JSON outputs into ``{dotted_key: finite_float}``."""
    pool: dict[str, float] = {}

    def _walk(prefix: str, obj: object) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            val = float(obj)
            if math.isfinite(val):
                pool[prefix] = val
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                next_key = f"{prefix}.{k}" if prefix else str(k)
                _walk(next_key, v)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(f"{prefix}[{idx}]", item)

    _walk("", verified_results)
    return pool


def _mask_non_claim_tokens(text: str) -> str:
    """Replace ISO dates and Q1-Q4 markers with spaces so their digits are not flagged."""
    masked = _ISO_DATE_RE.sub(lambda m: " " * len(m.group(0)), text)
    return _QUARTER_RE.sub(lambda m: " " * len(m.group(0)), masked)


def _match_claim_to_pool(
    *,
    value: float,
    explicit_sign: str | None,
    decimals: int,
    unit_kind: str,
    suffix_scale: float,
    pool: dict[str, float],
) -> tuple[bool, str | None, float | None]:
    """Match a single parsed claim against the exact executed numeric pool with sign parity."""
    half_step = 0.5 * (10.0 ** (-decimals)) * suffix_scale
    rel_tol = abs(value) * 0.005  # <= 0.5% relative display rounding tolerance
    base_tol = max(0.01, rel_tol, half_step * 1.15)

    def _sign_compatible(ref_val: float) -> bool:
        if explicit_sign == "+":
            return ref_val >= -1e-9
        if explicit_sign == "-":
            return ref_val <= 1e-9
        return True

    for key, ref in pool.items():
        # Exact signed match (strictly catches +12% vs -12% sign inversion).
        if abs(ref - value) <= base_tol and _sign_compatible(ref):
            return True, key, ref
        if (
            explicit_sign is None
            and abs(abs(ref) - abs(value)) <= base_tol
            and unit_kind in ("currency", "percent", "compact")
        ):
            # Unsigned prose like "dropped 4.5%" may cite stored -4.5 without explicit sign.
            return True, key, ref
        if unit_kind == "percent":
            ref_pct = ref * 100.0
            if abs(ref_pct - value) <= base_tol and _sign_compatible(ref_pct):
                return True, key, ref
            if explicit_sign is None and abs(abs(ref_pct) - abs(value)) <= base_tol:
                return True, key, ref

    return False, None, None


def check_narrative_facts(
    text: str,
    verified_results: dict[str, object],
    *,
    cited_keys: list[str] | None = None,
    correction_attempts: int = 0,
    repaired_claims_count: int = 0,
    fallback_used: bool = False,
) -> FactCheckReport:
    """Deterministically audit every numeric claim in narrative prose against executed JSON."""
    pool = flatten_numeric_pool(verified_results)
    top_keys = set(verified_results.keys())
    all_keys = set(pool.keys()) | top_keys

    cited_valid: list[str] = []
    cited_missing: list[str] = []
    for ck in cited_keys or []:
        if ck in all_keys or any(k.startswith(ck) for k in pool):
            cited_valid.append(ck)
        else:
            cited_missing.append(ck)

    masked_text = _mask_non_claim_tokens(text)
    verified_claims: list[FactCheckClaim] = []
    unverified_claims: list[FactCheckClaim] = []

    for match in _CLAIM_RE.finditer(masked_text):
        raw = match.group(0).strip()
        num_str = match.group("num")
        curr = match.group("curr")
        suffix = match.group("suffix")
        mult = match.group("mult")
        pct = match.group("pct")
        sign = match.group("sign")

        plain = num_str.replace(",", "")
        has_decimal = "." in plain
        if not curr and not pct and not suffix and not mult:
            if _YEAR_RE.fullmatch(plain) and "," not in num_str:
                continue
            if not has_decimal and "," not in num_str and len(plain) == 1:
                continue

        base_num = float(plain)
        scale = _SUFFIX_SCALE[suffix.lower()] if suffix else 1.0
        signed_num = -base_num if sign == "-" else base_num
        scaled_val = signed_num * scale
        decimals = len(plain.split(".", 1)[1]) if has_decimal else 0

        if curr:
            unit_kind = "currency"
        elif pct:
            unit_kind = "percent"
        elif suffix:
            unit_kind = "compact"
        else:
            unit_kind = "number"

        ok, matched_key, matched_val = _match_claim_to_pool(
            value=scaled_val,
            explicit_sign=sign,
            decimals=decimals,
            unit_kind=unit_kind,
            suffix_scale=scale,
            pool=pool,
        )
        claim = FactCheckClaim(
            raw_text=raw,
            parsed_value=round(scaled_val, 6),
            unit_kind=unit_kind,
            verified=ok,
            matched_key=matched_key,
            matched_value=round(matched_val, 6) if matched_val is not None else None,
        )
        if ok:
            verified_claims.append(claim)
        else:
            unverified_claims.append(claim)

    if unverified_claims:
        status = "flagged"
    elif correction_attempts > 0 or fallback_used:
        status = "corrected"
    else:
        status = "passed"

    return FactCheckReport(
        status=status,
        correction_attempts=correction_attempts,
        total_claims_checked=len(verified_claims) + len(unverified_claims),
        verified_claims=verified_claims,
        unverified_claims=unverified_claims,
        cited_keys_valid=cited_valid,
        cited_keys_missing=cited_missing,
        repaired_claims_count=repaired_claims_count,
        fallback_used=fallback_used,
        verified=(len(unverified_claims) == 0),
    )


def build_deterministic_summary(
    *,
    dataset_name: str,
    row_count: int,
    verified_results: dict[str, object],
) -> tuple[str, list[str]]:
    """Generate 100% grounded narrative strictly from executed DuckDB JSON outputs."""
    highlights: list[str] = []
    cited: list[str] = []

    for key, obj in verified_results.items():
        if not isinstance(obj, dict):
            continue
        if (
            "value" in obj
            and isinstance(obj["value"], (int, float))
            and not isinstance(obj["value"], bool)
        ):
            title = str(obj.get("title") or key)
            val = float(obj["value"])
            if math.isfinite(val):
                formatted = f"{val:,.2f}" if abs(val - round(val)) > 1e-6 else f"{round(val):,}"
                highlights.append(f"{title} is {formatted}")
                cited.append(key)
        elif "total_delta" in obj and isinstance(obj["total_delta"], (int, float)):
            delta = float(obj["total_delta"])
            if math.isfinite(delta):
                highlights.append(f"Total variance delta is {delta:,.2f}")
                cited.append(key)
        elif (
            "rows" in obj and isinstance(obj["rows"], list) and obj["rows"] and len(highlights) < 5
        ):
            first_row = obj["rows"][0]
            if isinstance(first_row, dict) and len(first_row) >= 2:
                items = list(first_row.items())
                label = str(items[0][1])
                raw_metric = items[1][1]
                if isinstance(raw_metric, (int, float)) and not isinstance(raw_metric, bool):
                    val_f = float(raw_metric)
                    if math.isfinite(val_f):
                        num_txt = (
                            f"{val_f:,.2f}"
                            if abs(val_f - round(val_f)) > 1e-6
                            else f"{round(val_f):,}"
                        )
                        title = str(obj.get("title") or key)
                        highlights.append(f"Top entry for {title} is {label} ({num_txt})")
                        cited.append(key)
        if len(highlights) >= 5:
            break

    if highlights:
        summary = f"Verified DuckDB summary for {dataset_name}: " + "; ".join(highlights) + "."
        return summary, cited

    return (
        f"Verified DuckDB results are ready for {dataset_name}. "
        "Inspect the KPI cards and chart query lineage below for exact figures.",
        list(verified_results.keys())[:3],
    )


def scrub_unverified_sentences(text: str, unverified_claims: list[FactCheckClaim]) -> str:
    """Deterministically remove sentences holding unverified numbers as last-resort guard."""
    if not unverified_claims:
        return text
    bad_tokens = [c.raw_text for c in unverified_claims if c.raw_text]
    sentences = _SENTENCE_SPLIT_RE.split(text.strip())
    kept = [s for s in sentences if not any(tok in s for tok in bad_tokens)]
    if kept:
        return " ".join(kept).strip()
    return (
        "Summary withheld unverified numeric statements. "
        "Inspect the verified KPI cards and chart query lineage below for exact figures."
    )
