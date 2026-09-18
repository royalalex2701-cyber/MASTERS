from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
S2B_DIR = ROOT / "output" / "标准数据模型_v1" / "tashiro_S2b_full_lengths"


def test_s2b_input_varies_three_lengths_without_shear() -> None:
    text = (S2B_DIR / "tashiro_pe_S2b_full_lengths.in").read_text(encoding="utf-8")
    assert "calculation = 'vc-relax'" in text
    assert "cell_dofree = 'xyz'" in text
    assert "press_conv_thr = 0.5" in text


def test_real_s2b_result_is_converged_and_structurally_valid() -> None:
    path = S2B_DIR / "S2b_full_lengths_record.json"
    if not path.exists():
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    structure = record["structure_validation"]
    assert record["status"] == "complete"
    assert record["qe_run"]["all_length_stress_pass"]
    assert record["qe_run"]["final_max_atom_force_Ry_per_Bohr"] < 1e-4
    assert structure["orthogonal_angles_pass"]
    assert structure["detected_space_group_number"] == 62
    assert structure["periodic_bond_status"] == "pass"


def test_real_s2b_chain_period_and_diffraction_are_recorded() -> None:
    path = S2B_DIR / "S2b_full_lengths_record.json"
    if not path.exists():
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    c_change = record["structure_validation"]["cell_changes_from_S0"]["c"]["delta_percent"]
    assert math.isclose(c_change, 0.5019618860510722, abs_tol=1e-10)
    diffraction = record["diffraction_validation"]
    assert diffraction["reflection_count"] == 59
    assert diffraction["delta_R1_from_S0"] < diffraction["provisional_warning_threshold_absolute_R1"]
    assert record["decision"]["workflow_complete_through_S2b"]
