from __future__ import annotations

from pathlib import Path

from polycrystal_data.candidate_screening import (
    discover_candidates,
    read_cif_structure,
    register_candidate,
    screen_candidates,
    update_candidate_metrics,
    validate_candidate_record,
)
from polycrystal_data.search_planning import build_search_plan, save_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SOURCE_CIF = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_full_cell_P1.cif"
PLAN_SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"
CANDIDATE_SCHEMA = ROOT / "schemas" / "masters_candidate_record_v1.schema.json"


def _configured_plan(tmp_path: Path) -> str:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=7)
    return save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]


def test_cif_candidate_registration_and_geometry_checks(tmp_path: Path) -> None:
    plan_path = _configured_plan(tmp_path)
    result = register_candidate(SOURCE_CIF, plan_path, tmp_path / "candidates", CANDIDATE_SCHEMA)
    record = result["record"]
    assert result["created"] is True
    assert record["structure"]["composition"] == {"C": 4, "H": 8}
    assert record["geometry_checks"]["repeat_stoichiometry_status"] == "pass"
    assert record["geometry_checks"]["severe_overlap_count"] == 0
    assert record["geometry_checks"]["periodic_topology_status"] == "pending"
    assert validate_candidate_record(record, CANDIDATE_SCHEMA) == []


def test_duplicate_group_and_pareto_screening(tmp_path: Path) -> None:
    plan_path = _configured_plan(tmp_path)
    original_text = SOURCE_CIF.read_text(encoding="utf-8")
    same_geometry = tmp_path / "same_geometry.cif"
    same_geometry.write_text(original_text + "# different provenance\n", encoding="utf-8")
    changed_cell = tmp_path / "changed_cell.cif"
    changed_cell.write_text(original_text.replace("_cell_length_a 7.43200000", "_cell_length_a 8.20000000"), encoding="utf-8")
    root = tmp_path / "candidates"
    first = register_candidate(SOURCE_CIF, plan_path, root, CANDIDATE_SCHEMA)
    duplicate = register_candidate(same_geometry, plan_path, root, CANDIDATE_SCHEMA)
    third = register_candidate(changed_cell, plan_path, root, CANDIDATE_SCHEMA)
    update_candidate_metrics(first["path"], energy_per_repeat_ev=0.0, diffraction_mismatch=0.2)
    update_candidate_metrics(duplicate["path"], energy_per_repeat_ev=0.0, diffraction_mismatch=0.2)
    update_candidate_metrics(third["path"], energy_per_repeat_ev=0.1, diffraction_mismatch=0.1)
    result = screen_candidates(first["record"]["case_id"], root)
    assert result["summary"]["input_candidates"] == 3
    assert result["summary"]["duplicate_groups"] == 2
    assert result["summary"]["pareto_ranked"] == 2
    assert result["summary"]["pareto_retained"] == 2
    records = [item["record"] for item in discover_candidates(first["record"]["case_id"], root)]
    assert sum(item["selection"]["retention_status"] == "duplicate" for item in records) == 1
    assert sum(item["selection"]["pareto_status"] == "pareto" for item in records) == 2
    assert all((Path(item["structure"]["snapshot_path"])).exists() for item in records)


def test_read_cif_requires_fractional_coordinates(tmp_path: Path) -> None:
    broken = tmp_path / "broken.cif"
    broken.write_text("data_x\n_cell_length_a 1\n", encoding="utf-8")
    try:
        read_cif_structure(broken)
    except ValueError as exc:
        assert "晶胞参数" in str(exc)
    else:
        raise AssertionError("incomplete CIF should be rejected")

