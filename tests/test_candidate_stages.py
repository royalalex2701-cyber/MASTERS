from __future__ import annotations

import hashlib
import json
from pathlib import Path

from polycrystal_data.candidate_screening import (
    append_energy_evaluation,
    discover_candidates,
    register_candidate,
    screen_candidates,
)
from polycrystal_data.candidate_stages import (
    advance_candidate_stage,
    candidate_queue_progress,
    discover_candidate_stage_queues,
    next_candidate_queue_action,
    prepare_candidate_stage_queue,
    refresh_candidate_stage_queue,
    write_candidate_batch_state,
)
from polycrystal_data.diffraction_scoring import score_candidate_reflections
from polycrystal_data.search_planning import build_search_plan, save_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SOURCE_CIF = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_full_cell_P1.cif"
PLAN_SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"
CANDIDATE_SCHEMA = ROOT / "schemas" / "masters_candidate_record_v1.schema.json"
DIFFRACTION_SCHEMA = ROOT / "schemas" / "masters_diffraction_batch_v1.schema.json"
QUEUE_SCHEMA = ROOT / "schemas" / "masters_candidate_stage_queue_v1.schema.json"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _pareto_candidate(tmp_path: Path) -> tuple[Path, str]:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=41)
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    candidate_root = tmp_path / "candidates"
    registered = register_candidate(SOURCE_CIF, plan_path, candidate_root, CANDIDATE_SCHEMA)
    relaxed = tmp_path / "relaxed.cif"
    relaxed.write_bytes(SOURCE_CIF.read_bytes())
    dump = tmp_path / "relaxed.dump"
    dump.write_text("test dump\n", encoding="ascii")
    energy_manifest = tmp_path / "energy_manifest.json"
    energy_manifest.write_text("{}\n", encoding="ascii")
    append_energy_evaluation(
        registered["path"],
        {
            "evaluation_id": "energy_for_stage_queue", "kind": "fast_energy_fixed_cell_relax",
            "model": "LAMMPS AIREBO (C/H only)", "status": "complete",
            "input_structure_sha256": registered["record"]["structure"]["sha256"],
            "task_manifest_path": str(energy_manifest), "task_manifest_sha256": _hash(energy_manifest),
            "energy_total_ev": -100.0, "energy_per_repeat_ev": -25.0,
            "repeat_units_supercell": 4, "pressure_bar": 0.0,
            "final_fmax_ev_per_angstrom": 0.0,
            "relaxed_dump_path": str(dump), "relaxed_dump_sha256": _hash(dump),
            "relaxed_cif_path": str(relaxed), "relaxed_cif_sha256": _hash(relaxed),
        },
    )
    screen_candidates(registered["record"]["case_id"], candidate_root)
    score_candidate_reflections(
        CASE, candidate_root, tmp_path / "diffraction", CANDIDATE_SCHEMA, DIFFRACTION_SCHEMA
    )
    record = discover_candidates(registered["record"]["case_id"], candidate_root)[0]["record"]
    assert record["selection"]["pareto_status"] == "pareto"
    return candidate_root, record["case_id"]


def test_pareto_candidates_receive_immutable_s0_and_individual_s1(tmp_path: Path) -> None:
    candidate_root, case_id = _pareto_candidate(tmp_path)
    result = prepare_candidate_stage_queue(
        CASE, candidate_root, tmp_path / "queues", QUEUE_SCHEMA
    )
    queue = result["queue"]
    assert queue["selection_policy"] == "all_pareto_retained_candidates"
    assert queue["candidate_count"] == 1
    entry = queue["candidates"][0]
    assert entry["stages"]["S0"]["status"] == "complete"
    assert entry["stages"]["S1"]["status"] == "ready_to_run"
    assert entry["stages"]["S2a"]["status"] == "blocked"
    assert Path(entry["stages"]["S0"]["structure_path"]).read_bytes() == SOURCE_CIF.read_bytes()
    candidate_case = json.loads(Path(entry["candidate_case"]["path"]).read_text(encoding="utf-8"))
    assert candidate_case["candidate_context"]["candidate_id"] == entry["candidate_id"]
    qe_input = Path(entry["stages"]["S1"]["manifest_path"]).parent / "candidate_S1_fixed_cell.in"
    assert qe_input.exists()
    assert "ATOMIC_POSITIONS crystal" in qe_input.read_text(encoding="utf-8")
    assert len(discover_candidate_stage_queues(case_id, tmp_path / "queues")) == 1
    reused = prepare_candidate_stage_queue(CASE, candidate_root, tmp_path / "queues", QUEUE_SCHEMA)
    assert reused["status"] == "reused"


def test_s2a_cannot_unlock_before_s1_is_analyzed(tmp_path: Path) -> None:
    candidate_root, _case_id = _pareto_candidate(tmp_path)
    prepared = prepare_candidate_stage_queue(CASE, candidate_root, tmp_path / "queues", QUEUE_SCHEMA)
    queue = refresh_candidate_stage_queue(prepared["path"])
    candidate_id = queue["candidates"][0]["candidate_id"]
    try:
        advance_candidate_stage(prepared["path"], candidate_id, "S2a")
    except ValueError as exc:
        assert "S1 尚未完成" in str(exc)
    else:
        raise AssertionError("S2a must remain blocked until S1 has a completed analysis record")


def test_batch_planner_runs_then_analyzes_without_overwriting(tmp_path: Path) -> None:
    candidate_root, _case_id = _pareto_candidate(tmp_path)
    prepared = prepare_candidate_stage_queue(CASE, candidate_root, tmp_path / "queues", QUEUE_SCHEMA)
    action = next_candidate_queue_action(prepared["path"])
    assert action["kind"] == "run"
    assert action["stage"] == "S1"
    assert action["task"]["candidate_queue_path"] == prepared["path"]
    progress = candidate_queue_progress(prepared["path"])
    assert progress["completed_stage_units"] == 1
    assert progress["total_stage_units"] == 4

    output = Path(action["task"]["expected_output"])
    output.write_text("synthetic\nJOB DONE.\n", encoding="utf-8")
    followup = next_candidate_queue_action(prepared["path"])
    assert followup["kind"] == "analyze"
    state_path = write_candidate_batch_state(
        prepared["path"], "running", current_action=followup, message="test"
    )
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["status"] == "running"
    assert state["current_action"]["task_manifest_path"].endswith("S1_input_manifest.json")
