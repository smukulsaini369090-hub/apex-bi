"""Adversarial security & quantitative analytics tests for the isolated Python sandbox."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from contracts.models import VerifiedQueryResult
from core.config import Settings
from engine.py_sandbox import _build_stripped_env
from main import create_app


def _setup_workspace(tmp_path: Path) -> tuple[TestClient, str]:
    cfg = Settings(
        apex_env="test",
        apex_workspace_root=tmp_path / "workspaces",
        apex_python_timeout_sec=15,
        apex_python_max_memory_mb=1024,
        llm_provider="disabled",
    )
    client = TestClient(create_app(cfg))
    rows = ["x,y,segment"]
    for i in range(1, 51):
        seg = "Enterprise" if i % 2 == 0 else "SMB"
        rows.append(f"{i},{2.5 * i + 10.0},{seg}")
    csv_bytes = "\n".join(rows).encode("utf-8")

    resp = client.post(
        "/api/v1/workspaces/upload",
        files={"file": ("metrics.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return client, str(resp.json()["workspace_id"])


@pytest.mark.parametrize(
    "malicious_code",
    [
        "import os\nresult = os.listdir('.')",
        "import sys\nresult = sys.version",
        "from subprocess import Popen\nresult = 1",
        "import socket\nresult = 1",
        "import pathlib\nresult = 1",
        "import ctypes\nresult = 1",
        "import pickle\nresult = 1",
        "import importlib\nresult = 1",
        "import urllib.request\nresult = 1",
        "from . import secret\nresult = 1",
        "result = ().__class__.__mro__[1].__subclasses__()",
        "result = df.__dict__",
        "result = __import__('os').environ",
        "result = __builtins__",
        "result = open('secret.txt').read()",
        "result = eval('1 + 1')",
        "exec('x = 1')\nresult = x",
        "result = compile('1', 'a', 'eval')",
        "result = getattr(df, 'height')",
        "setattr(df, 'x', 1)\nresult = 1",
        "result = globals()",
        "result = locals()",
        "result = vars(df)",
        "breakpoint()\nresult = 1",
        "result = input('prompt')",
        "result = 'x'\x00",
    ],
)
def test_python_sandbox_blocks_ast_attacks(tmp_path: Path, malicious_code: str) -> None:
    client, ws_id = _setup_workspace(tmp_path)
    resp = client.post(
        "/api/v1/query/python",
        json={"workspace_id": ws_id, "code": malicious_code},
    )
    assert resp.status_code == 403, (
        f"Expected 403 for {malicious_code!r}, got {resp.status_code}: {resp.text}"
    )


def test_python_sandbox_strips_secrets_from_worker_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-sentinel-value-1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-sentinel-value-2")
    monkeypatch.setenv("OPENAI_COMPAT_API_KEY", "test-sentinel-value-3")
    monkeypatch.setenv("CUSTOM_HOST_SECRET", "test-sentinel-value-4")

    env = _build_stripped_env()
    for secret_key in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_COMPAT_API_KEY",
        "CUSTOM_HOST_SECRET",
    ):
        assert secret_key not in env
    assert env["PYTHONNOUSERSITE"] == "1"
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert os.environ.get("GEMINI_API_KEY") == "test-sentinel-value-1"


def test_python_sandbox_kills_infinite_loop(tmp_path: Path) -> None:
    client, ws_id = _setup_workspace(tmp_path)
    t0 = time.perf_counter()
    resp = client.post(
        "/api/v1/query/python",
        json={
            "workspace_id": ws_id,
            "code": "while True:\n    pass\nresult = 1",
            "timeout_sec": 1,
            "use_cache": False,
        },
    )
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 408, resp.text
    assert resp.json()["error"]["code"] == "query_timeout"
    assert elapsed < 4.0


def test_python_sandbox_kills_memory_bomb(tmp_path: Path) -> None:
    client, ws_id = _setup_workspace(tmp_path)
    code = (
        "import numpy as np\n"
        "blocks = [np.ones((64, 1024, 1024), dtype=np.uint8) for _ in range(8)]\n"
        "result = len(blocks)"
    )
    resp = client.post(
        "/api/v1/query/python",
        json={
            "workspace_id": ws_id,
            "code": code,
            "max_memory_mb": 256,
            "timeout_sec": 10,
            "use_cache": False,
        },
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["code"] == "memory_limit_exceeded"


def test_python_sandbox_runs_statsmodels_sklearn_and_cohort_pivot(tmp_path: Path) -> None:
    client, ws_id = _setup_workspace(tmp_path)

    # 1. Correlation + statsmodels OLS regression
    ols_code = (
        "import numpy as np\n"
        "from scipy import stats\n"
        "import statsmodels.api as sm\n"
        "x = df['x'].to_numpy()\n"
        "y = df['y'].to_numpy()\n"
        "r, p_val = stats.pearsonr(x, y)\n"
        "X = sm.add_constant(x)\n"
        "model = sm.OLS(y, X).fit()\n"
        "result = {\n"
        "    'pearson_r': round(float(r), 6),\n"
        "    'p_value': float(p_val),\n"
        "    'intercept': round(float(model.params[0]), 4),\n"
        "    'slope': round(float(model.params[1]), 4),\n"
        "    'r_squared': round(float(model.rsquared), 6),\n"
        "}\n"
    )
    r_ols = client.post(
        "/api/v1/query/python",
        json={"workspace_id": ws_id, "code": ols_code, "use_cache": True},
    )
    assert r_ols.status_code == 200, r_ols.text
    m_ols = VerifiedQueryResult.model_validate(r_ols.json())
    assert m_ols.lineage.engine == "python_sandbox"
    assert m_ols.lineage.code_language == "python"
    assert m_ols.lineage.cache_hit is False
    assert m_ols.lineage.rows_scanned == 50
    row = m_ols.rows[0]
    assert row["pearson_r"] == 1.0
    assert row["intercept"] == 10.0
    assert row["slope"] == 2.5
    assert row["r_squared"] == 1.0

    # Cache hit on identical Python script
    r_ols_cached = client.post(
        "/api/v1/query/python",
        json={"workspace_id": ws_id, "code": ols_code, "use_cache": True},
    )
    assert r_ols_cached.status_code == 200
    assert r_ols_cached.json()["lineage"]["cache_hit"] is True

    # 2. Scikit-learn LinearRegression + Polars cohort summary
    sk_code = (
        "from sklearn.linear_model import LinearRegression\n"
        "X = df.select('x').to_numpy()\n"
        "y = df['y'].to_numpy()\n"
        "reg = LinearRegression().fit(X, y)\n"
        "result = df.group_by('segment').agg(\n"
        "    pl.col('y').mean().alias('avg_y'),\n"
        "    pl.len().alias('n')\n"
        ").sort('segment').with_columns(pl.lit(round(float(reg.coef_[0]), 4)).alias('coef'))\n"
    )
    r_sk = client.post("/api/v1/query/python", json={"workspace_id": ws_id, "code": sk_code})
    assert r_sk.status_code == 200, r_sk.text
    m_sk = VerifiedQueryResult.model_validate(r_sk.json())
    assert m_sk.row_count == 2
    assert m_sk.rows[0]["coef"] == 2.5


def test_python_sandbox_missing_result_returns_422(tmp_path: Path) -> None:
    client, ws_id = _setup_workspace(tmp_path)
    resp = client.post(
        "/api/v1/query/python",
        json={"workspace_id": ws_id, "code": "x = 42"},
    )
    assert resp.status_code == 422
    assert "result" in resp.json()["error"]["message"]
