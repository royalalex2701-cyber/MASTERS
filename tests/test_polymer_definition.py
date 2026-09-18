from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.polymer_definition import (
    polyethylene_template,
    register_polymer_definition,
    validate_polymer_definition,
)


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas" / "masters_polymer_definition_v1.schema.json"


def test_polyethylene_template_passes_schema_and_graph_checks() -> None:
    report = validate_polymer_definition(polyethylene_template(), SCHEMA)
    assert report["valid"]
    assert report["errors"] == []
    assert report["summary"]["formula"] == "C2H4"
    assert report["summary"]["atom_count"] == 6
    assert report["summary"]["port_count"] == 2


def test_unknown_connection_atom_is_rejected() -> None:
    payload = polyethylene_template()
    payload["repeat_graph"]["connection_ports"][0]["atom_id"] = "C404"
    report = validate_polymer_definition(payload, SCHEMA)
    assert not report["valid"]
    assert any("连接原子不存在" in error for error in report["errors"])


def test_formula_and_port_translation_are_cross_checked() -> None:
    payload = polyethylene_template()
    payload["repeat_graph"]["formula"] = "C2H6"
    payload["repeat_graph"]["connection_ports"][1]["cell_translation_working"] = [0, 0, -1]
    report = validate_polymer_definition(payload, SCHEMA)
    assert not report["valid"]
    assert any("分子式" in error for error in report["errors"])
    assert any("互为相反数" in error for error in report["errors"])


def test_registry_is_content_addressed_and_reused(tmp_path: Path) -> None:
    source = tmp_path / "definition.json"
    source.write_text(json.dumps(polyethylene_template(), ensure_ascii=False), encoding="utf-8")
    registry = tmp_path / "registry"
    first = register_polymer_definition(source, SCHEMA, registry)
    second = register_polymer_definition(source, SCHEMA, registry)
    assert first["created"] is True
    assert second["created"] is False
    assert first["path"] == second["path"]
