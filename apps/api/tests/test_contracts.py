"""Parity tests enforcing identical schemas across Pydantic v2 and JSON Schema Draft 2020-12."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from contracts.models import CONTRACT_REGISTRY

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMAS_DIR = REPO_ROOT / "packages" / "contracts" / "schemas"
FIXTURES_DIR = REPO_ROOT / "packages" / "contracts" / "fixtures"


def _load_schema(contract_name: str) -> dict[str, object]:
    index = json.loads((SCHEMAS_DIR / "index.json").read_text(encoding="utf-8"))
    filename = index["contracts"][contract_name]
    return json.loads((SCHEMAS_DIR / filename).read_text(encoding="utf-8"))


def test_exported_schemas_match_pydantic_models_exactly() -> None:
    index = json.loads((SCHEMAS_DIR / "index.json").read_text(encoding="utf-8"))
    assert sorted(index["contracts"].keys()) == sorted(CONTRACT_REGISTRY.keys())

    for contract_name, model_cls in CONTRACT_REGISTRY.items():
        on_disk = _load_schema(contract_name)
        Draft202012Validator.check_schema(on_disk)

        expected = model_cls.model_json_schema(mode="validation")
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        expected["$id"] = on_disk["$id"]
        assert on_disk == expected, f"Schema drift detected for {contract_name}"


@pytest.mark.parametrize("contract_name", sorted(CONTRACT_REGISTRY.keys()))
def test_fixtures_match_pydantic_and_json_schema(contract_name: str) -> None:
    model_cls = CONTRACT_REGISTRY[contract_name]
    schema = _load_schema(contract_name)
    validator = Draft202012Validator(schema)

    fixture_path = FIXTURES_DIR / f"{contract_name}.json"
    assert fixture_path.is_file(), f"Missing fixture file for {contract_name}"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))

    assert fixture["contract"] == contract_name
    assert len(fixture["valid"]) >= 1
    assert len(fixture["invalid"]) >= 1

    for case in fixture["valid"]:
        payload_json = json.dumps(case["payload"])
        # Validate Pydantic v2 JSON parsing
        model_cls.model_validate_json(payload_json)
        # Validate JSON Schema Draft 2020-12
        validator.validate(case["payload"])

    for case in fixture["invalid"]:
        payload_json = json.dumps(case["payload"])
        pydantic_rejected = False
        try:
            model_cls.model_validate_json(payload_json)
        except ValidationError:
            pydantic_rejected = True

        assert pydantic_rejected, (
            f"{contract_name} invalid fixture '{case['name']}' unexpectedly passed Pydantic v2"
        )

        # Invariant validators (custom Python/Zod checks) may not be expressible in JSON Schema
        if not case.get("semantic_invariant_only", False):
            with pytest.raises(jsonschema.ValidationError):
                validator.validate(case["payload"])
