from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.workflow_control import (
    build_s0_step,
    confirm_assumptions_step,
    prepare_crystallography_step,
    prepare_dft_input_step,
    workflow_inventory,
)


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_input.json"
CASE_SCHEMA = ROOT / "schemas" / "polycryst_case_input_v1.schema.json"
S0_SCHEMA = ROOT / "schemas" / "polycryst_s0_record_v1.schema.json"


def test_gui_workflow_can_prepare_confirm_and_build_s0(tmp_path: Path) -> None:
    prepared = prepare_crystallography_step(CASE, tmp_path, CASE_SCHEMA)
    report = prepared["report"]
    assert report["automatic_steps_complete"]
    assert report["expanded_atom_count"] == 12
    confirmed = confirm_assumptions_step(
        prepared["case_path"], tmp_path, CASE_SCHEMA,
        accept_full_occupancy=True, accept_polymer_graph=True,
    )
    s0 = build_s0_step(confirmed["case_path"], tmp_path, S0_SCHEMA)
    assert s0["record"]["stage"] == "S0_reported"
    assert s0["record"]["reflection_validation"]["reflection_count"] == 59
    s1 = prepare_dft_input_step("S1", confirmed["case_path"], s0["record_path"], tmp_path)
    assert s1["manifest"]["stage"] == "S1_fixed_cell"
    assert Path(s1["manifest"]["artifacts"]["qe_input"]).exists()
    inventory = workflow_inventory(CASE, tmp_path)
    assert inventory["prepared_case"] is not None
    assert inventory["s0_record"] == s0["record_path"]
    assert inventory["s1_manifest"] == s1["manifest_path"]
    assert inventory["s2a_manifest"] is None
    assert inventory["s2b_manifest"] is None


def test_confirmation_requires_two_explicit_decisions(tmp_path: Path) -> None:
    prepared = prepare_crystallography_step(CASE, tmp_path, CASE_SCHEMA)
    try:
        confirm_assumptions_step(
            prepared["case_path"], tmp_path, CASE_SCHEMA,
            accept_full_occupancy=True, accept_polymer_graph=False,
        )
    except ValueError as exc:
        assert "必须分别确认" in str(exc)
    else:
        raise AssertionError("both review decisions are required")


def test_confirmation_accepts_generic_proposed_assumption_ids(tmp_path: Path) -> None:
    prepared = prepare_crystallography_step(CASE, tmp_path, CASE_SCHEMA)
    payload = json.loads(Path(prepared["case_path"]).read_text(encoding="utf-8"))
    graph = next(item for item in payload["assumption_manifest"] if "topology_validation" in item["used_in"])
    graph["assumption_id"] = "registry_graph_for_another_polymer"
    graph["subject"] = "another polymer repeat graph and connection ports"
    changed = tmp_path / "generic_prepared_case.json"
    changed.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    proposed = {
        item["assumption_id"] for item in payload["assumption_manifest"]
        if item["status"] == "proposed"
    }
    result = confirm_assumptions_step(
        changed, tmp_path / "generic_workflow", CASE_SCHEMA,
        accepted_assumption_ids=proposed,
    )
    confirmed = json.loads(Path(result["case_path"]).read_text(encoding="utf-8"))
    assert confirmed["chemistry"]["repeat_graph"]["review_status"] == "human_verified"
    assert {item["assumption_id"] for item in confirmed["assumption_manifest"] if item["status"] == "accepted"} >= proposed


def test_crystallography_accepts_already_complete_full_cell_coordinates(tmp_path: Path) -> None:
    prepared = prepare_crystallography_step(CASE, tmp_path / "asu", CASE_SCHEMA)
    payload = json.loads(Path(prepared["case_path"]).read_text(encoding="utf-8"))
    full_cell = json.loads(json.dumps(payload["representations"]["working"]))
    full_cell["representation_id"] = "repr_source"
    full_cell["kind"] = "source_representation"
    full_cell["parent_representation_id"] = None
    full_cell["transform_from_parent"] = None
    payload["representations"]["source"] = full_cell
    payload["representations"]["standard"]["status"] = "pending"
    payload["representations"]["standard"]["atoms"] = []
    payload["representations"]["working"]["status"] = "pending"
    payload["representations"]["working"]["atoms"] = []
    payload["coordinate_assessment"]["source_coordinate_scope"] = "full_cell"
    payload["coordinate_assessment"]["classification"] = "full_cell"
    payload["coordinate_assessment"]["asu_expansion_required"] = False
    payload["coordinate_assessment"]["repair_required"] = "none"
    source = tmp_path / "full_cell_case.json"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    result = prepare_crystallography_step(source, tmp_path / "full", CASE_SCHEMA)
    assert result["report"]["expanded_atom_count"] == 12
    assert result["report"]["duplicate_positions_removed"] == 0
    assert "未重复执行空间群展开" in "".join(result["report"]["messages"])


def test_s0_accepts_hkl_iobs_without_requiring_reported_fcalc(tmp_path: Path) -> None:
    case = json.loads(
        (ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json").read_text(encoding="utf-8")
    )
    dataset = next(item for item in case["diffraction_inputs"] if item["kind"] == "hkl_fobs")
    dataset["kind"] = "hkl_iobs"
    for reflection in dataset["reflections"]:
        reflection["i_observed"] = reflection["f_observed"] ** 2
        reflection["f_observed"] = None
        reflection["reported_f_calculated"] = None
    source = tmp_path / "iobs_case.json"
    source.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    result = build_s0_step(source, tmp_path / "iobs_workflow", S0_SCHEMA)
    metrics = result["record"]["reflection_validation"]
    assert metrics["reflection_count"] == 59
    assert metrics["reported_fcalc_count"] == 0
    assert metrics["R1_vs_Fobs_all_rows"] < 0.13
