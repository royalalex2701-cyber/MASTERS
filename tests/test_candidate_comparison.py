from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from polycrystal_data.candidate_comparison import (
    RY_TO_EV,
    build_candidate_stage_comparison,
    discover_candidate_comparisons,
    record_known_structure_choice,
    record_candidate_structure_choice,
)
from polycrystal_data.candidate_screening import (
    append_energy_evaluation,
    discover_candidates,
    register_candidate,
    screen_candidates,
)
from polycrystal_data.candidate_stages import prepare_candidate_stage_queue
from polycrystal_data.diffraction_scoring import score_candidate_reflections
from polycrystal_data.search_planning import build_search_plan, save_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SOURCE_CIF = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_full_cell_P1.cif"
PLAN_SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"
CANDIDATE_SCHEMA = ROOT / "schemas" / "masters_candidate_record_v1.schema.json"
DIFFRACTION_SCHEMA = ROOT / "schemas" / "masters_diffraction_batch_v1.schema.json"
QUEUE_SCHEMA = ROOT / "schemas" / "masters_candidate_stage_queue_v1.schema.json"
COMPARISON_SCHEMA = ROOT / "schemas" / "masters_candidate_stage_comparison_v1.schema.json"
CHOICE_SCHEMA = ROOT / "schemas" / "masters_structure_choice_v1.schema.json"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _queue(tmp_path: Path) -> dict:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=51)
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    candidate_root = tmp_path / "candidates"
    registered = register_candidate(SOURCE_CIF, plan_path, candidate_root, CANDIDATE_SCHEMA)
    relaxed, dump, manifest = tmp_path / "relaxed.cif", tmp_path / "relaxed.dump", tmp_path / "energy.json"
    relaxed.write_bytes(SOURCE_CIF.read_bytes()); dump.write_text("dump\n"); manifest.write_text("{}\n")
    append_energy_evaluation(
        registered["path"],
        {
            "evaluation_id": "energy_for_comparison", "kind": "fast_energy_fixed_cell_relax",
            "model": "LAMMPS AIREBO (C/H only)", "status": "complete",
            "input_structure_sha256": registered["record"]["structure"]["sha256"],
            "task_manifest_path": str(manifest), "task_manifest_sha256": _hash(manifest),
            "energy_total_ev": -100.0, "energy_per_repeat_ev": -25.0,
            "repeat_units_supercell": 4, "pressure_bar": 0.0, "final_fmax_ev_per_angstrom": 0.0,
            "relaxed_dump_path": str(dump), "relaxed_dump_sha256": _hash(dump),
            "relaxed_cif_path": str(relaxed), "relaxed_cif_sha256": _hash(relaxed),
        },
    )
    screen_candidates(registered["record"]["case_id"], candidate_root)
    score_candidate_reflections(CASE, candidate_root, tmp_path / "diff", CANDIDATE_SCHEMA, DIFFRACTION_SCHEMA)
    return prepare_candidate_stage_queue(CASE, candidate_root, tmp_path / "queues", QUEUE_SCHEMA)


def _complete_fake_stage(folder: Path, stage: str, energy: float, mismatch: float, source_cif: Path, s0_path: Path) -> None:
    definitions = {
        "S1": ("01_S1", "S1_input_manifest.json", "S1_fixed_cell_record.json", "S1_fixed_cell_full_cell_P1.cif"),
        "S2a": ("02_S2a", "S2a_input_manifest.json", "S2a_transverse_record.json", "S2a_transverse_full_cell_P1.cif"),
        "S2b": ("03_S2b", "S2b_input_manifest.json", "S2b_full_lengths_record.json", "S2b_full_lengths_full_cell_P1.cif"),
    }
    subdir, manifest_name, record_name, cif_name = definitions[stage]
    stage_dir = folder / subdir; stage_dir.mkdir(parents=True, exist_ok=True)
    output = stage_dir / f"{stage}.out"; output.write_text("JOB DONE.\n", encoding="utf-8")
    input_path, runner = stage_dir / f"{stage}.in", stage_dir / f"run_{stage}.sh"
    input_path.write_text("input\n"); runner.write_text("runner\n")
    (stage_dir / manifest_name).write_text(
        json.dumps({"stage": {"S1": "S1_fixed_cell", "S2a": "S2a_transverse_relax", "S2b": "S2b_full_lengths_relax"}[stage],
                    "artifacts": {"qe_input": str(input_path), "runner": str(runner), "expected_output": str(output)}}),
        encoding="utf-8",
    )
    cif = stage_dir / cif_name; shutil.copy2(source_cif, cif)
    cell = {"a_angstrom": 7.432, "b_angstrom": 4.929, "c_angstrom": 2.545,
            "alpha_deg": 90.0, "beta_deg": 90.0, "gamma_deg": 90.0}
    structure_validation = {"cif": str(cif), "periodic_bond_status": "pass"}
    if stage != "S1":
        structure_validation["final_cell"] = cell
    record = {
        "stage": {"S1": "S1_fixed_cell", "S2a": "S2a_transverse_relax", "S2b": "S2b_full_lengths_relax"}[stage],
        "status": "complete", "parents": {"S0_record": {"path": str(s0_path)}},
        "qe_run": {"final_energy_Ry": energy, "final_max_atom_force_Ry_per_Bohr": 1e-5},
        "structure_validation": structure_validation,
        "diffraction_validation": {"R1_vs_Fobs_overlap_intensity_grouped": mismatch},
        "warnings": [], "advisories": [],
    }
    (stage_dir / record_name).write_text(json.dumps(record), encoding="utf-8")


def test_completed_candidate_queue_builds_unweighted_stage_pareto_comparison(tmp_path: Path) -> None:
    prepared = _queue(tmp_path)
    entry = prepared["queue"]["candidates"][0]
    folder = Path(entry["stages"]["S0"]["record_path"]).parent.parent
    s0_path = Path(entry["stages"]["S0"]["record_path"])
    source_cif = Path(entry["stages"]["S0"]["structure_path"])
    _complete_fake_stage(folder, "S1", -83.30, 0.12, source_cif, s0_path)
    _complete_fake_stage(folder, "S2a", -83.31, 0.13, source_cif, s0_path)
    _complete_fake_stage(folder, "S2b", -83.32, 0.14, source_cif, s0_path)
    result = build_candidate_stage_comparison(
        prepared["path"], tmp_path / "comparisons", COMPARISON_SCHEMA
    )
    comparison = result["comparison"]
    candidate_id = entry["candidate_id"]
    assert comparison["stage_rankings"]["S1"]["pareto_candidates"] == [candidate_id]
    assert comparison["recommendations"]["experimental_anchored_unique"] == candidate_id
    assert comparison["recommendations"]["zero_pressure_unique"] == candidate_id
    s1 = next(row for row in comparison["candidates"][0]["stages"] if row["stage"] == "S1")
    assert abs(s1["energy_per_repeat_ev"] - (-83.30 * RY_TO_EV / 2.0)) < 1e-10
    assert comparison["interpretation_rules"][0].startswith("AIREBO S0")
    assert Path(comparison["artifacts"]["summary_csv"]).exists()
    assert len(discover_candidate_comparisons(comparison["case_id"], tmp_path / "comparisons")) == 1
    choice = record_candidate_structure_choice(
        result["path"], "experimental_anchored_properties", candidate_id,
        "采用S1保持实验晶胞，用于实验条件附近的性质计算。",
        tmp_path / "choices", CHOICE_SCHEMA,
    )
    assert choice["decision"]["selected_stage"] == "S1"
    assert Path(choice["decision"]["selected_structure"]["path"]).exists()


def test_comparison_requires_every_retained_candidate_to_finish(tmp_path: Path) -> None:
    prepared = _queue(tmp_path)
    try:
        build_candidate_stage_comparison(prepared["path"], tmp_path / "comparisons", COMPARISON_SCHEMA)
    except ValueError as exc:
        assert "尚未全部完成" in str(exc)
    else:
        raise AssertionError("final comparison must not silently omit unfinished retained candidates")


def test_known_structure_route_records_purpose_specific_stage_choice(tmp_path: Path) -> None:
    comparison = ROOT / "output" / "标准数据模型_v1" / "tashiro_stage_comparison" / "S0_S1_S2a_S2b_comparison.json"
    s1_record = ROOT / "output" / "标准数据模型_v1" / "tashiro_S1_fixed_cell" / "S1_fixed_cell_record.json"
    result = record_known_structure_choice(
        comparison,
        "experimental_anchored_properties",
        s1_record,
        "保持实验晶胞，用于实验条件附近的性质计算。",
        tmp_path / "choices",
        CHOICE_SCHEMA,
    )
    decision = result["decision"]
    assert decision["selection_scope"] == "known_structure_stage_chain"
    assert decision["selected_stage"] == "S1"
    assert decision["case_id"] == "case_record_tashiro_1997_orthorhombic_pe_state_pe_as_measured"
    assert Path(decision["selected_structure"]["path"]).exists()
