from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.compute_setup import (
    build_compute_setup,
    generate_cutoff_convergence_inputs,
    inspect_upf_selections,
    parse_upf_metadata,
    save_compute_setup,
    save_upf_selection,
    validate_compute_setup,
)


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "masters_compute_setup_v1.schema.json"
UPF_SCHEMA = ROOT / "schemas" / "masters_upf_selection_v1.schema.json"
CUTOFF_SCHEMA = ROOT / "schemas" / "masters_cutoff_convergence_plan_v1.schema.json"
GOOD_XTB = {"ok": True, "message": "xTB ok", "version_text": "xtb version 6.x"}
GOOD_QE = {"ok": True, "message": "QE ok", "details": "Program PWSCF v.6.7"}


def _inventory(elements: list[str]) -> dict:
    return {
        "ok": True, "pseudo_dir": "/pseudos", "message": "ok",
        "files": [
            {"filename": f"{element}.pbe-test.UPF", "installed_path": f"/pseudos/{element}.pbe-test.UPF", "sha256": (str(index + 1) * 64)[:64]}
            for index, element in enumerate(elements)
        ],
    }


def test_pe_compute_setup_finds_elements_and_generates_kpoint_candidates() -> None:
    setup = build_compute_setup(CASE, xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_inventory(["C", "H"]))
    assert validate_compute_setup(setup, SCHEMA) == []
    assert setup["chemical_scope"]["elements"] == ["C", "H"]
    assert setup["status"] == "ready_for_calibration"
    assert setup["xtb_plan"]["status"] == "ready_for_fixed_cell_trial"
    grids = [item["grid"] for item in setup["qe_calibration"]["kpoint_plan"]["candidates"]]
    assert len(grids) == 3
    assert all(all(value >= 1 for value in grid) for grid in grids)
    assert setup["qe_calibration"]["cutoff_plan"]["candidate_ecutwfc_Ry"] == []


def test_missing_heteroatom_pseudopotential_blocks_setup(tmp_path: Path) -> None:
    case = json.loads(CASE.read_text(encoding="utf-8"))
    case["chemistry"]["repeat_graph"]["atoms"].append({"atom_id": "O1", "element": "O", "formal_charge": 0})
    changed = tmp_path / "oxygen_case.json"
    changed.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    setup = build_compute_setup(changed, xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_inventory(["C", "H"]))
    assert setup["status"] == "blocked"
    assert any("O" in item for item in setup["blocking_conditions"])
    oxygen = next(item for item in setup["qe_calibration"]["required_elements"] if item["element"] == "O")
    assert oxygen["status"] == "missing"


def test_compute_setup_save_is_immutable(tmp_path: Path) -> None:
    first = save_compute_setup(
        CASE, tmp_path / "setups", SCHEMA,
        xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_inventory(["C", "H"]),
    )
    second = save_compute_setup(
        CASE, tmp_path / "setups", SCHEMA,
        xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_inventory(["C", "H"]),
    )
    assert first["created"] is True
    assert second["created"] is False
    assert first["path"] == second["path"]


def _write_upf(path: Path, element: str, pseudo_type: str, wfc: float, rho: float) -> None:
    path.write_text(
        f'''<UPF version="2.0.1">
<PP_INFO>
Generated using test generator
Element: {element}
Functional: PBE
Suggested minimum cutoff for wavefunctions: {wfc} Ry
Suggested minimum cutoff for charge density: {rho} Ry
</PP_INFO>
<PP_HEADER generated="test generator" author="MASTERS" date="20260917"
 element="{element}" pseudo_type="{pseudo_type}" functional="PBE"
 wfc_cutoff="{wfc}" rho_cutoff="{rho}"/>
</UPF>''',
        encoding="utf-8",
    )


def _local_inventory(tmp_path: Path) -> dict:
    tmp_path.mkdir(parents=True, exist_ok=True)
    files = []
    for index, (element, pseudo_type, wfc, rho) in enumerate((("C", "PAW", 48.0, 384.0), ("H", "USPP", 46.0, 221.0))):
        path = tmp_path / f"{element}.pbe-test.UPF"
        _write_upf(path, element, pseudo_type, wfc, rho)
        files.append({"filename": path.name, "installed_path": str(path), "sha256": (str(index + 1) * 64)[:64]})
    return {"ok": True, "pseudo_dir": str(tmp_path), "message": "ok", "files": files}


def test_parse_upf_v2_metadata() -> None:
    text = '''<UPF version="2.0.1"><PP_HEADER element=" C" pseudo_type="PAW" functional="PBE"
      generated="atomic 6.3" author="ADC" date="2026" wfc_cutoff="4.8E+1" rho_cutoff="3.84E+2"/></UPF>'''
    result = parse_upf_metadata(text, filename="C.test.UPF")
    assert result["element"] == "C"
    assert result["pseudopotential_type"] == "PAW"
    assert result["exchange_correlation"] == "PBE"
    assert result["suggested_ecutwfc_Ry"] == 48.0
    assert result["suggested_ecutrho_Ry"] == 384.0


def test_legacy_qe_pbe_component_code_is_normalized() -> None:
    text = '''<UPF version="2.0.1"><PP_HEADER element="C" pseudo_type="PAW"
      functional="SLA  PW   PBX  PBC" wfc_cutoff="40.0" rho_cutoff="326.0"/></UPF>'''
    result = parse_upf_metadata(text, filename="C.test.UPF")
    assert result["exchange_correlation"] == "PBE"
    assert result["exchange_correlation_raw"] == "SLA  PW   PBX  PBC"


def test_confirm_upfs_and_generate_cutoff_inputs(tmp_path: Path) -> None:
    setup_result = save_compute_setup(
        CASE, tmp_path / "setups", SCHEMA,
        xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_local_inventory(tmp_path / "pseudos"),
    )
    selected = {"C": "C.pbe-test.UPF", "H": "H.pbe-test.UPF"}
    review = inspect_upf_selections(setup_result["path"], selected)
    assert review["status"] == "ready_for_confirmation"
    assert review["functional_consistency"] == "pass"
    saved = save_upf_selection(
        setup_result["path"], selected, {"C", "H"}, tmp_path / "selections", UPF_SCHEMA,
    )
    assert saved["selection"]["status"] == "confirmed"
    generated = generate_cutoff_convergence_inputs(
        CASE, saved["path"], tmp_path / "cutoff", CUTOFF_SCHEMA,
    )
    plan = generated["plan"]
    assert plan["status"] == "inputs_generated"
    assert [point["ecutwfc_Ry"] for point in plan["cutoff_series"]["points"]] == [50, 60, 70, 80]
    assert [point["ecutrho_Ry"] for point in plan["cutoff_series"]["points"]] == [400, 480, 560, 640]
    first_input = Path(plan["cutoff_series"]["points"][0]["path"]).read_text(encoding="utf-8")
    assert "ecutwfc = 50.0" in first_input
    assert "ecutrho = 400.0" in first_input
    assert "C 12.01100000 C.pbe-test.UPF" in first_input
    assert "H 1.00800000 H.pbe-test.UPF" in first_input


def test_unconfirmed_element_blocks_upf_selection(tmp_path: Path) -> None:
    setup_result = save_compute_setup(
        CASE, tmp_path / "setups", SCHEMA,
        xtb_runtime=GOOD_XTB, qe_runtime=GOOD_QE, pseudo_inventory=_local_inventory(tmp_path / "pseudos"),
    )
    try:
        save_upf_selection(
            setup_result["path"], {"C": "C.pbe-test.UPF", "H": "H.pbe-test.UPF"}, {"C"},
            tmp_path / "selections", UPF_SCHEMA,
        )
    except ValueError as exc:
        assert "H" in str(exc)
    else:
        raise AssertionError("未确认全部元素时不应保存选择记录")
