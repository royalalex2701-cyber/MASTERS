from __future__ import annotations

import copy
import json
from pathlib import Path

from polycrystal_data.energy_models import (
    build_energy_model_assessment,
    save_energy_model_assessment,
    save_energy_model_decision,
    validate_energy_model_assessment,
)


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "masters_energy_model_assessment_v1.schema.json"
DECISION_SCHEMA = ROOT / "schemas" / "masters_energy_model_decision_v1.schema.json"


def _tool(report: dict, code: str) -> dict:
    return next(item for item in report["tools"] if item["code"] == code)


def test_neutral_ch_polymer_recommends_airebo_but_keeps_dft_final(tmp_path: Path) -> None:
    report = build_energy_model_assessment(CASE)
    assert validate_energy_model_assessment(report, SCHEMA) == []
    assert report["chemical_profile"]["hydrocarbon_only"] is True
    assert report["recommendation"]["preferred_fast_model"] == "lammps_airebo"
    assert report["recommendation"]["required_final_model"] == "qe_pbe_d3"
    assert _tool(report, "lammps_airebo")["status"] == "recommended"
    assert "no fixed weighted score" in report["recommendation"]["selection_method"]
    saved = save_energy_model_assessment(CASE, tmp_path / "models", SCHEMA)
    assert Path(saved["path"]).exists()
    assert save_energy_model_assessment(CASE, tmp_path / "models", SCHEMA)["created"] is False


def test_heteroatom_polymer_blocks_airebo_and_requires_general_model_setup(tmp_path: Path) -> None:
    case = json.loads(CASE.read_text(encoding="utf-8"))
    graph = case["chemistry"]["repeat_graph"]
    graph["atoms"].append({"atom_id": "O_test", "element": "O", "formal_charge": 0})
    graph["bonds"].append({"bond_id": "bond_O_test", "atom_1": "C1", "atom_2": "O_test", "order": 1.0, "aromatic": False})
    graph["formula"] = "C2H4O"
    changed = tmp_path / "heteroatom_case.json"
    changed.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    report = build_energy_model_assessment(changed)
    assert _tool(report, "lammps_airebo")["status"] == "incompatible"
    assert report["recommendation"]["preferred_fast_model"] == "xtb_mcgfnff"
    assert _tool(report, "xtb_mcgfnff")["status"] == "recommended_after_setup"


def test_charged_repeat_is_a_blocking_condition(tmp_path: Path) -> None:
    case = json.loads(CASE.read_text(encoding="utf-8"))
    case["chemistry"]["repeat_graph"]["net_charge"] = 1
    changed = tmp_path / "charged_case.json"
    changed.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    report = build_energy_model_assessment(changed)
    assert _tool(report, "lammps_airebo")["status"] == "incompatible"
    assert any("电中性晶胞" in message for message in report["blocking_conditions"])


def test_energy_model_decision_is_immutable_and_preserves_blockers(tmp_path: Path) -> None:
    result = save_energy_model_decision(
        CASE, "lammps_airebo", "聚乙烯仅含C/H，先用AIREBO快速初筛，再用PBE-D3验证。",
        tmp_path / "models", SCHEMA, DECISION_SCHEMA,
    )
    assert Path(result["path"]).exists()
    assert result["decision"]["selected_final_model"] == "qe_pbe_d3"
    assert result["decision"]["status"] == "blocked"
    assert result["decision"]["unresolved_blocking_conditions"]
    repeated = save_energy_model_decision(
        CASE, "lammps_airebo", "聚乙烯仅含C/H，先用AIREBO快速初筛，再用PBE-D3验证。",
        tmp_path / "models", SCHEMA, DECISION_SCHEMA,
    )
    assert repeated["created"] is False


def test_incompatible_fast_model_cannot_be_confirmed(tmp_path: Path) -> None:
    case = json.loads(CASE.read_text(encoding="utf-8"))
    case["chemistry"]["repeat_graph"]["atoms"].append(
        {"atom_id": "O_test", "element": "O", "formal_charge": 0}
    )
    changed = tmp_path / "oxygen_case.json"
    changed.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    try:
        save_energy_model_decision(
            changed, "lammps_airebo", "错误选择测试", tmp_path / "models", SCHEMA, DECISION_SCHEMA,
        )
    except ValueError as exc:
        assert "不兼容" in str(exc)
    else:
        raise AssertionError("含O体系不应允许确认CH.airebo")
