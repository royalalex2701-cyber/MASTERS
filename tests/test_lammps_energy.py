from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.candidate_screening import discover_candidates, read_cif_structure, register_candidate, screen_candidates
from polycrystal_data.lammps_energy import analyze_airebo_batch, prepare_airebo_batch, validate_energy_manifest
from polycrystal_data.search_planning import build_search_plan, save_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SOURCE_CIF = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_full_cell_P1.cif"
PLAN_SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"
CANDIDATE_SCHEMA = ROOT / "schemas" / "masters_candidate_record_v1.schema.json"
ENERGY_SCHEMA = ROOT / "schemas" / "masters_energy_batch_v1.schema.json"


def _one_representative(tmp_path: Path) -> tuple[Path, str]:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=19)
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    root = tmp_path / "candidates"
    result = register_candidate(SOURCE_CIF, plan_path, root, CANDIDATE_SCHEMA)
    screen_candidates(result["record"]["case_id"], root)
    return root, result["record"]["case_id"]


def _fake_runtime(tmp_path: Path) -> tuple[Path, Path]:
    executable = tmp_path / "lmp.exe"
    executable.write_bytes(b"test executable")
    potential = tmp_path / "CH.airebo"
    potential.write_text("test AIREBO parameters", encoding="ascii")
    return executable, potential


def test_prepare_airebo_batch_uses_only_representatives_and_normalizes_per_repeat(tmp_path: Path) -> None:
    candidate_root, case_id = _one_representative(tmp_path)
    executable, potential = _fake_runtime(tmp_path)
    result = prepare_airebo_batch(
        CASE, candidate_root, tmp_path / "energy", ENERGY_SCHEMA,
        executable_path=executable, potential_path=potential,
    )
    manifest = result["manifest"]
    assert validate_energy_manifest(manifest, ENERGY_SCHEMA) == []
    assert manifest["case_id"] == case_id
    assert len(manifest["candidates"]) == 1
    item = manifest["candidates"][0]
    assert item["replication"] == [3, 5, 9]
    assert item["unit_cells_supercell"] == 135
    assert item["repeat_units_per_cell"] == 2
    assert item["repeat_units_supercell"] == 270
    data_text = Path(item["data_path"]).read_text(encoding="ascii")
    assert "1620 atoms" in data_text
    input_text = Path(manifest["files"]["input_script"]).read_text(encoding="utf-8")
    assert "variable repeat_e equal pe/270.0" in input_text
    assert "pair_style airebo 3.0 1 1" in input_text


def test_prepare_requires_completed_deduplication(tmp_path: Path) -> None:
    plan = build_search_plan(CASE, mode="blind_benchmark")
    plan_path = save_search_plan(plan, tmp_path / "plans", PLAN_SCHEMA)["path"]
    root = tmp_path / "candidates"
    register_candidate(SOURCE_CIF, plan_path, root, CANDIDATE_SCHEMA)
    executable, potential = _fake_runtime(tmp_path)
    try:
        prepare_airebo_batch(CASE, root, tmp_path / "energy", ENERGY_SCHEMA, executable_path=executable, potential_path=potential)
    except ValueError as exc:
        assert "先执行候选去重" in str(exc)
    else:
        raise AssertionError("energy preparation must require representative selection")


def test_analyze_writes_traceable_energy_and_relaxed_cif(tmp_path: Path) -> None:
    candidate_root, case_id = _one_representative(tmp_path)
    executable, potential = _fake_runtime(tmp_path)
    prepared = prepare_airebo_batch(
        CASE, candidate_root, tmp_path / "energy", ENERGY_SCHEMA,
        executable_path=executable, potential_path=potential,
    )
    manifest = prepared["manifest"]
    item = manifest["candidates"][0]
    structure = read_cif_structure(item["input_cif_path"])
    a, b, c = (structure["cell"][key] for key in ("a", "b", "c"))
    dump_lines = [
        "ITEM: TIMESTEP", "0", "ITEM: NUMBER OF ATOMS", str(len(structure["atoms"])),
        "ITEM: BOX BOUNDS pp pp pp", f"0 {3*a}", f"0 {5*b}", f"0 {9*c}",
        "ITEM: ATOMS id type element x y z",
    ]
    for index, atom in enumerate(structure["atoms"], start=1):
        x, y, z = atom["fractional_xyz"]
        dump_lines.append(f"{index} {1 if atom['element']=='C' else 2} {atom['element']} {x*a} {y*b} {z*c}")
    Path(item["relaxed_dump_path"]).write_text("\n".join(dump_lines) + "\n", encoding="ascii")
    Path(manifest["files"]["run_log"]).write_text(manifest["files"]["success_marker"] + "\n", encoding="ascii")
    Path(manifest["files"]["energy_csv"]).write_text(
        "candidate_id,total_energy_eV,energy_per_repeat_eV,pressure_bar,fmax_eV_per_A\n"
        f"{item['candidate_id']},-13500.0,-50.0,12.5,0.0001\n",
        encoding="utf-8",
    )
    analyzed = analyze_airebo_batch(prepared["path"], CANDIDATE_SCHEMA)
    assert analyzed["summary"]["candidate_count"] == 1
    records = discover_candidates(case_id, candidate_root)
    record = records[0]["record"]
    assert record["metrics"]["energy_per_repeat_ev"] == -50.0
    assert record["evaluations"][0]["model"] == "LAMMPS AIREBO (C/H only)"
    assert Path(record["evaluations"][0]["relaxed_cif_path"]).exists()
    assert read_cif_structure(record["evaluations"][0]["relaxed_cif_path"])["composition"] == {"C": 4, "H": 8}
