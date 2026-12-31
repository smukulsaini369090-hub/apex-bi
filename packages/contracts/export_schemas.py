"""Export canonical Draft 2020-12 JSON Schemas from Pydantic v2 models."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"


def _to_kebab(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def export_all() -> dict[str, str]:
    """Generate deterministic schema files and return contract -> filename map."""
    if str(API_DIR) not in sys.path:
        sys.path.insert(0, str(API_DIR))
    from contracts.models import CONTRACT_REGISTRY

    SCHEMAS_DIR.mkdir(parents=True, exist_ok=True)
    index: dict[str, str] = {}

    for contract_name, model_cls in CONTRACT_REGISTRY.items():
        schema = model_cls.model_json_schema(mode="validation")
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"https://apex-bi.local/contracts/{_to_kebab(contract_name)}.schema.json"
        filename = f"{_to_kebab(contract_name)}.schema.json"
        out_path = SCHEMAS_DIR / filename
        out_path.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        index[contract_name] = filename

    index_path = SCHEMAS_DIR / "index.json"
    index_path.write_text(
        json.dumps(
            {
                "draft": "https://json-schema.org/draft/2020-12/schema",
                "contracts": dict(sorted(index.items())),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return index


if __name__ == "__main__":
    exported = export_all()
    print(f"Exported {len(exported)} canonical JSON Schemas to {SCHEMAS_DIR}")
