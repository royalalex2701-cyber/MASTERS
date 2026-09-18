from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
S2A_DIR = ROOT / "output" / "标准数据模型_v1" / "tashiro_S2a_transverse"


def test_s2a_input_restricts_cell_to_transverse_lengths() -> None:
    text = (S2A_DIR / "tashiro_pe_S2a_transverse.in").read_text(encoding="utf-8")
    assert "calculation = 'vc-relax'" in text
    assert "cell_dofree = 'xy'" in text
    assert "press_conv_thr = 0.5" in text


def test_real_s2a_result_preserves_chain_period_and_symmetry() -> None:
    path = S2A_DIR / "S2a_transverse_record.json"
    if not path.exists():
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    structure = record["structure_validation"]
    assert record["status"] == "complete"
    assert structure["fixed_c_pass"]
    assert structure["orthogonal_angles_pass"]
    assert math.isclose(structure["final_cell"]["c_angstrom"], 2.545, abs_tol=1e-12)
    assert structure["detected_space_group_number"] == 62
    assert structure["periodic_bond_status"] == "pass"
    assert record["qe_run"]["controlled_transverse_stress_pass"]


def test_real_s2a_recomputes_diffraction_with_relaxed_cell() -> None:
    path = S2A_DIR / "S2a_transverse_record.json"
    if not path.exists():
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    diffraction = record["diffraction_validation"]
    assert diffraction["reflection_count"] == 59
    assert diffraction["d_spacing_max_absolute_relative_error"] > 0
    assert diffraction["delta_R1_from_S0"] < diffraction["provisional_warning_threshold_absolute_R1"]
    assert record["decision"]["proceed_to_S2b"]
