from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.dft import (
    append_s1_structure_validation,
    complete_tashiro_s1,
    prepare_tashiro_s1,
    refresh_completed_s1_audit,
    register_s1_precheck,
)
from polycrystal_data.models import DerivedRecord
from polycrystal_data.provenance import sha256_file


ROOT = Path(__file__).resolve().parents[1]
S0_RECORD = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0_v1" / "derived" / "tashiro_1997_pe_S0_reported_v1.json"
CUTOFF = ROOT / "output" / "两阶段混合路线_实施包" / "examples" / "polyethylene" / "qe_stage" / "01_cutoff_convergence" / "cutoff_results.csv"
KPOINT = ROOT / "output" / "两阶段混合路线_实施包" / "examples" / "polyethylene" / "qe_stage" / "02_kpoint_convergence" / "kpoint_results.csv"
AUDIT = ROOT / "output" / "标准数据模型_v1" / "runtime_audits" / "qe_runtime_audit_20260916.json"
REAL_RELAX_OUTPUT = ROOT / "output" / "标准数据模型_v1" / "tashiro_S1_v1" / "run" / "relax" / "tashiro_PE_S1_fixed_cell_relax.out"


def _load_s0() -> DerivedRecord:
    return DerivedRecord.model_validate_json(S0_RECORD.read_text(encoding="utf-8"))


def test_prepare_s1_creates_independent_traceable_inputs(tmp_path: Path) -> None:
    before_text = S0_RECORD.read_text(encoding="utf-8")
    record = prepare_tashiro_s1(_load_s0(), tmp_path / "s1", CUTOFF, KPOINT, AUDIT)
    assert S0_RECORD.read_text(encoding="utf-8") == before_text
    assert record.parent_record_id == "tashiro_1997_orthorhombic_pe_S0_reported_v1"
    assert record.results.s0.status == "complete"
    assert record.results.s1.status == "ready"
    assert record.results.s2a.status == "not_started"
    assert record.processing.dft_calibration.status == "passed"
    assert record.processing.validation.can_continue

    manifest = record.results.s1.dft_calculation
    relax = Path(manifest.input_artifact.snapshot_path)
    precheck = Path(manifest.precheck_input_artifact.snapshot_path)
    assert sha256_file(relax) == manifest.input_artifact.sha256
    assert sha256_file(precheck) == manifest.precheck_input_artifact.sha256
    text = relax.read_text(encoding="utf-8")
    assert "calculation = 'relax'" in text
    assert "ecutwfc = 70.0" in text
    assert "ecutrho = 560.0" in text
    assert "2 3 6 0 0 0" in text
    assert "nat = 12" in text
    assert text.count("\nC ") == 5  # 1 species line + 4 position lines
    assert text.count("\nH ") == 9  # 1 species line + 8 position lines


def test_runtime_audit_is_valid_json_and_has_verified_hashes() -> None:
    payload = json.loads(AUDIT.read_text(encoding="utf-8"))
    assert payload["engine_version"] == "6.7MaX"
    assert {item["element"] for item in payload["pseudopotentials"]} == {"C", "H"}
    assert all(len(item["sha256"]) == 64 for item in payload["pseudopotentials"])
    assert all(item["integrity_status"] == "verified" for item in payload["pseudopotentials"])


def test_register_precheck_requires_convergence_and_job_done(tmp_path: Path) -> None:
    record = prepare_tashiro_s1(_load_s0(), tmp_path / "s1", CUTOFF, KPOINT, AUDIT)
    output = tmp_path / "precheck.out"
    output.write_text(
        "!    total energy = -83.29905057 Ry\n"
        "convergence has been achieved in 13 iterations\n"
        "Total force = 0.079648 Total SCF correction = 0.000054\n"
        "JOB DONE.\n",
        encoding="utf-8",
    )
    checked, summary = register_s1_precheck(record, output)
    assert summary["status"] == "passed"
    assert summary["scf_iterations"] == 13
    assert checked.results.s1.dft_calculation.status == "precheck_passed"
    assert checked.processing.dft_calibration.compatibility_checks["current_input_precheck"] == "pass"


def test_complete_real_s1_output_without_mutating_s0(tmp_path: Path) -> None:
    if not REAL_RELAX_OUTPUT.exists():
        return
    prepared = prepare_tashiro_s1(_load_s0(), tmp_path / "prepared", CUTOFF, KPOINT, AUDIT)
    fake_precheck = tmp_path / "precheck.out"
    fake_precheck.write_text(
        "! total energy = -83.299 Ry\nconvergence has been achieved in 13 iterations\n"
        "Total force = 0.079648\nJOB DONE.\n",
        encoding="utf-8",
    )
    checked, _ = register_s1_precheck(prepared, fake_precheck)
    completed, summary = complete_tashiro_s1(checked, REAL_RELAX_OUTPUT, tmp_path / "completed")
    assert completed.results.s1.status == "complete"
    assert completed.results.s2a.status == "not_started"
    assert summary["bfgs_steps"] == 8
    assert summary["diffraction"]["row_count"] == 59
    assert completed.normalized.polymer_working_representation.coordinates == _load_s0().normalized.polymer_working_representation.coordinates
    refreshed = refresh_completed_s1_audit(completed, REAL_RELAX_OUTPUT)
    codes = {item.code for item in refreshed.processing.validation.issues}
    assert "DIFFRACTION_MATCH_WORSENED_AFTER_S1" in codes
    assert "S2a" in refreshed.processing.route_decision.recommended_route
    assert Path(refreshed.results.s1.dft_calculation.working_directory) == REAL_RELAX_OUTPUT.parent
    validated = append_s1_structure_validation(refreshed, tmp_path / "structure_validation.json")
    assert validated.results.s1.structure_validation["detected_space_group_number"] == 62
    assert validated.results.s1.structure_validation["periodic_bond_status"] == "pass"
    assert validated.results.s1.structure_validation["periodic_bond_count"] == 12
