from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

from polycrystal_data.candidate_screening import (
    append_energy_evaluation,
    discover_candidates,
    register_candidate,
    screen_candidates,
)
from polycrystal_data.diffraction_scoring import score_candidate_reflections, validate_diffraction_batch
from polycrystal_data.search_planning import build_search_plan, save_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SOURCE_CIF = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_full_cell_P1.cif"
PLAN_SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"
CANDIDATE_SCHEMA = ROOT / "schemas" / "masters_candidate_record_v1.schema.json"
DIFFRACTION_SCHEMA = ROOT / "schemas" / "masters_diffraction_batch_v1.schema.json"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _candidate_with_relaxed_energy(tmp_path: Path, case_path: Path = CASE) -> tuple[Path, str]:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=31)
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    root = tmp_path / "candidates"
    registered = register_candidate(SOURCE_CIF, plan_path, root, CANDIDATE_SCHEMA)
    screen_candidates(registered["record"]["case_id"], root)
    relaxed = tmp_path / "relaxed.cif"
    relaxed.write_bytes(SOURCE_CIF.read_bytes())
    dump = tmp_path / "relaxed.dump"
    dump.write_text("synthetic test dump\n", encoding="ascii")
    manifest = tmp_path / "energy_manifest.json"
    manifest.write_text("{}\n", encoding="ascii")
    evaluation = {
        "evaluation_id": "evaluation_test_energy", "kind": "fast_energy_fixed_cell_relax",
        "model": "LAMMPS AIREBO (C/H only)", "status": "complete",
        "input_structure_sha256": registered["record"]["structure"]["sha256"],
        "task_manifest_path": str(manifest), "task_manifest_sha256": _hash(manifest),
        "energy_total_ev": -100.0, "energy_per_repeat_ev": -25.0, "repeat_units_supercell": 4,
        "pressure_bar": 0.0, "final_fmax_ev_per_angstrom": 0.0,
        "relaxed_dump_path": str(dump), "relaxed_dump_sha256": _hash(dump),
        "relaxed_cif_path": str(relaxed), "relaxed_cif_sha256": _hash(relaxed),
    }
    append_energy_evaluation(registered["path"], evaluation)
    return root, registered["record"]["case_id"]


def test_score_relaxed_candidate_and_write_pareto_metrics(tmp_path: Path) -> None:
    candidate_root, case_id = _candidate_with_relaxed_energy(tmp_path)
    result = score_candidate_reflections(
        CASE, candidate_root, tmp_path / "diffraction", CANDIDATE_SCHEMA, DIFFRACTION_SCHEMA
    )
    batch = result["batch"]
    assert validate_diffraction_batch(batch, DIFFRACTION_SCHEMA) == []
    assert batch["dataset"]["kind"] == "hkl_fobs"
    assert len(batch["results"]) == 1
    # The candidate CIF stores coordinates to 10 decimals, so its result may
    # differ from the in-memory case coordinates by a few 1e-5 in R1.
    assert math.isclose(batch["results"][0]["r1_overlap_grouped"], 0.11214806798978717, abs_tol=1e-4)
    assert batch["pareto_summary"] == {"pareto_ranked": 1, "pareto_retained": 1}
    record = discover_candidates(case_id, candidate_root)[0]["record"]
    assert math.isclose(record["metrics"]["diffraction_mismatch"], 0.11214806798978717, abs_tol=1e-4)
    assert record["selection"]["pareto_status"] == "pareto"
    assert record["selection"]["retention_status"] == "retained_for_s0_s1_s2"
    assert record["diffraction_evaluations"][0]["input_structure_path"].endswith("relaxed.cif")


def test_iobs_is_compared_as_sqrt_intensity_without_fixed_weight(tmp_path: Path) -> None:
    candidate_root, _case_id = _candidate_with_relaxed_energy(tmp_path)
    case = json.loads(CASE.read_text(encoding="utf-8"))
    dataset = next(item for item in case["diffraction_inputs"] if item["kind"] == "hkl_fobs")
    dataset["kind"] = "hkl_iobs"
    for row in dataset["reflections"]:
        row["i_observed"] = row["f_observed"] ** 2
        row["f_observed"] = None
        row["reported_f_calculated"] = None
    changed = tmp_path / "case_iobs.json"
    changed.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    result = score_candidate_reflections(
        changed, candidate_root, tmp_path / "diffraction_i", CANDIDATE_SCHEMA, DIFFRACTION_SCHEMA
    )
    assert result["batch"]["dataset"]["kind"] == "hkl_iobs"
    assert math.isclose(result["batch"]["results"][0]["diffraction_mismatch"], 0.11214806798978717, abs_tol=1e-4)


def test_scoring_requires_traceable_relaxed_structure(tmp_path: Path) -> None:
    plan = build_search_plan(CASE, mode="blind_benchmark")
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    root = tmp_path / "candidates"
    registered = register_candidate(SOURCE_CIF, plan_path, root, CANDIDATE_SCHEMA)
    screen_candidates(registered["record"]["case_id"], root)
    record_path = Path(registered["path"])
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["metrics"]["energy_per_repeat_ev"] = -25.0
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        score_candidate_reflections(CASE, root, tmp_path / "diffraction", CANDIDATE_SCHEMA, DIFFRACTION_SCHEMA)
    except ValueError as exc:
        assert "缺少可追溯的松弛结构" in str(exc)
    else:
        raise AssertionError("scoring must not silently use an unrelaxed CIF")
