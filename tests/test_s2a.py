from __future__ import annotations

from pathlib import Path

from polycrystal_data.models import DerivedRecord
from polycrystal_data.s2a import complete_tashiro_s2a, prepare_tashiro_s2a, register_s2a_precheck


ROOT = Path(__file__).resolve().parents[1]
S1_V3 = ROOT / "output" / "标准数据模型_v1" / "tashiro_S1_v1" / "derived" / "tashiro_1997_pe_S1_complete_v3.json"
S2A_OUTPUT = ROOT / "output" / "标准数据模型_v1" / "tashiro_S2a_v1" / "run" / "vc_relax" / "tashiro_PE_S2a_transverse_vc_relax.out"


def _load() -> DerivedRecord:
    return DerivedRecord.model_validate_json(S1_V3.read_text(encoding="utf-8"))


def test_s2a_input_fixes_c_and_only_moves_xy(tmp_path: Path) -> None:
    source = _load()
    prepared = prepare_tashiro_s2a(source, tmp_path / "s2a")
    assert prepared.results.s1.status == "complete"
    assert prepared.results.s2a.status == "ready"
    assert prepared.results.s2b.status == "not_started"
    manifest = prepared.results.s2a.dft_calculation
    assert manifest.parent_record_id == source.record_id
    assert manifest.cell_control.cell_dofree == "xy"
    assert manifest.cell_control.fixed_axis == "c"
    assert manifest.cell_control.fixed_axis_length_angstrom == 2.545
    text = Path(manifest.input_artifact.snapshot_path).read_text(encoding="utf-8")
    assert "calculation = 'vc-relax'" in text
    assert "cell_dofree = 'xy'" in text
    assert "nosym = .false." in text
    assert "0.0000000000 0.0000000000 2.5450000000" in text


def test_s2a_precheck_registration(tmp_path: Path) -> None:
    prepared = prepare_tashiro_s2a(_load(), tmp_path / "s2a")
    output = tmp_path / "precheck.out"
    output.write_text(
        "! total energy = -83.30123002 Ry\n"
        "convergence has been achieved in 7 iterations\nJOB DONE.\n",
        encoding="utf-8",
    )
    checked, summary = register_s2a_precheck(prepared, output)
    assert summary["status"] == "passed"
    assert checked.results.s2a.dft_calculation.status == "precheck_passed"


def test_complete_real_s2a_output(tmp_path: Path) -> None:
    if not S2A_OUTPUT.exists():
        return
    prepared = prepare_tashiro_s2a(_load(), tmp_path / "prepared")
    precheck = tmp_path / "precheck.out"
    precheck.write_text(
        "! total energy = -83.30123002 Ry\n"
        "convergence has been achieved in 14 iterations\nJOB DONE.\n",
        encoding="utf-8",
    )
    checked, _ = register_s2a_precheck(prepared, precheck)
    completed, summary = complete_tashiro_s2a(checked, S2A_OUTPUT, tmp_path / "completed")
    assert completed.results.s2a.status == "complete"
    assert completed.results.s2b.status == "not_started"
    assert summary["bfgs_steps"] == 22
    assert summary["final_cell"]["c_angstrom"] == 2.545
    assert summary["structure_validation"]["detected_space_group_number"] == 62
    assert summary["structure_validation"]["periodic_bond_count"] == 12
    assert summary["maximum_allowed_transverse_stress_kbar"] <= 0.5
    assert "S2b" in completed.processing.route_decision.recommended_route
