from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.dft_baseline import freeze_dft_baseline
from polycrystal_data.qe import build_s2b_full_lengths_qe
from polycrystal_data.workflow_control import build_s0_step, prepare_dft_input_step


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
BASELINE_SCHEMA = ROOT / "schemas" / "masters_dft_baseline_v1.schema.json"
S0_SCHEMA = ROOT / "schemas" / "polycryst_s0_record_v1.schema.json"


def _kpoint_result() -> Path:
    return next((ROOT / "output" / "gui_kpoint_tests").glob("**/kpoint_convergence_result.json"))


def test_freeze_baseline_from_live_convergence_evidence(tmp_path: Path) -> None:
    frozen = freeze_dft_baseline(_kpoint_result(), tmp_path / "baselines", BASELINE_SCHEMA)
    baseline = frozen["baseline"]
    assert baseline["status"] == "frozen"
    assert baseline["method"]["ecutwfc_Ry"] == 70
    assert baseline["method"]["ecutrho_Ry"] == 570
    assert baseline["method"]["k_grid"] == [2, 3, 5]
    assert {item["element"] for item in baseline["pseudopotentials"]} == {"C", "H"}


def test_s1_gui_workflow_uses_frozen_baseline(tmp_path: Path) -> None:
    baseline = freeze_dft_baseline(_kpoint_result(), tmp_path / "baselines", BASELINE_SCHEMA)
    s0 = build_s0_step(CASE, tmp_path / "workflow", S0_SCHEMA)
    s1 = prepare_dft_input_step(
        "S1", CASE, s0["record_path"], tmp_path / "workflow", baseline["path"],
    )
    manifest = s1["manifest"]
    text = Path(manifest["artifacts"]["qe_input"]).read_text(encoding="utf-8")
    runner = Path(manifest["artifacts"]["runner"]).read_text(encoding="utf-8")
    assert "ecutwfc = 70.0" in text
    assert "ecutrho = 570.0" in text
    assert "2 3 5 0 0 0" in text
    assert "nosym = .true." in text
    assert "outdir = './scratch/masters_S1_fixed_cell'" in text
    assert 'mkdir -p "scratch/masters_S1_fixed_cell"' in runner
    assert manifest["dft_baseline"]["path"] == baseline["path"]
    assert manifest["method"]["k_points"] == [2, 3, 5]


def test_s2_stages_inherit_frozen_baseline_from_parent_chain(tmp_path: Path) -> None:
    live_s1_records = list((ROOT / "output" / "gui_workflows").glob("**/04_S1/S1_fixed_cell_record.json"))
    if not live_s1_records:
        return
    s1_record = live_s1_records[0]
    s2a = prepare_dft_input_step("S2a", CASE, s1_record, tmp_path / "workflow")
    s2a_manifest = s2a["manifest"]
    s2a_text = Path(s2a_manifest["artifacts"]["qe_input"]).read_text(encoding="utf-8")
    assert s2a_manifest["method"]["ecutrho_Ry"] == 570
    assert s2a_manifest["method"]["k_points"] == [2, 3, 5]
    assert "2 3 5 0 0 0" in s2a_text
    assert "nosym = .true." in s2a_text
    assert s2a_manifest["dft_baseline"]["path"].endswith(".json")

    old_s2a = next((ROOT / "output" / "标准数据模型_v1").glob("**/S2a_transverse_record.json"))
    s2a_record = json.loads(old_s2a.read_text(encoding="utf-8"))
    s2a_record["parents"]["S2a_input_manifest"] = {"path": s2a["manifest_path"]}
    inherited_record = tmp_path / "inherited_S2a_record.json"
    inherited_record.write_text(json.dumps(s2a_record, ensure_ascii=False), encoding="utf-8")
    s2b_manifest = build_s2b_full_lengths_qe(CASE, inherited_record, tmp_path / "s2b")
    s2b_text = Path(s2b_manifest["artifacts"]["qe_input"]).read_text(encoding="utf-8")
    assert s2b_manifest["method"]["ecutrho_Ry"] == 570
    assert s2b_manifest["method"]["k_points"] == [2, 3, 5]
    assert "2 3 5 0 0 0" in s2b_text
    assert "nosym = .true." in s2b_text
