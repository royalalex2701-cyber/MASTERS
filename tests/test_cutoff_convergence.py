from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.cutoff_convergence import (
    analyze_cutoff_convergence,
    cutoff_task_from_manifest,
    parse_qe_scf_output,
    preflight_cutoff_task,
)


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "masters_cutoff_convergence_result_v1.schema.json"


def _qe_output(energy: float, force: float, pressure: float, iterations: int = 8) -> str:
    force_lines = "\n".join(
        f"     atom {index:4d} type  1   force = {force:.8f} 0.00000000 0.00000000"
        for index in range(1, 13)
    )
    return (
        f"!    total energy = {energy:.10f} Ry\n"
        f"convergence has been achieved in {iterations} iterations\n"
        f"{force_lines}\nTotal force = {force * 12:.8f} Total SCF correction = 0.000000\n"
        f"total stress  (Ry/bohr**3)                   (kbar)     P= {pressure:.4f}\n"
        "JOB DONE.\n"
    )


def _plan(tmp_path: Path) -> Path:
    inputs = tmp_path / "inputs"
    outputs = tmp_path / "outputs"
    inputs.mkdir(); outputs.mkdir()
    points = []
    for wfc, rho in ((50, 410), (60, 490), (70, 570), (80, 650)):
        path = inputs / f"ecutwfc_{wfc:03d}_ecutrho_{rho:04d}.in"
        path.write_text("&CONTROL\n/\n", encoding="utf-8")
        points.append({"ecutwfc_Ry": wfc, "ecutrho_Ry": rho, "path": str(path)})
    (tmp_path / "run_cutoff_convergence.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    manifest = {
        "schema_id": "urn:masters:schema:cutoff-convergence-plan:1.0.0",
        "plan_id": "test_plan", "case_id": "test_case",
        "source": {"path": str(CASE)}, "cutoff_series": {"points": points},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_qe_scf_parser_reads_energy_force_pressure_and_iterations(tmp_path: Path) -> None:
    output = tmp_path / "test.out"
    output.write_text(_qe_output(-100.0, 0.002, 1.25), encoding="utf-8")
    result = parse_qe_scf_output(output, atom_count=12)
    assert result["total_energy_Ry"] == -100.0
    assert result["maximum_force_Ry_per_bohr"] == 0.002
    assert result["pressure_kbar"] == 1.25
    assert result["scf_iterations"] == 8


def test_cutoff_analysis_recommends_lowest_stable_point(tmp_path: Path) -> None:
    manifest = _plan(tmp_path)
    values = [
        (-99.9970, 0.0030, 2.0),
        (-99.9996, 0.0022, 1.2),
        (-99.99985, 0.0021, 1.1),
        (-100.0, 0.0020, 1.0),
    ]
    for output, values_for_point in zip(cutoff_task_from_manifest(manifest)["outputs"], values):
        Path(output).write_text(_qe_output(*values_for_point), encoding="utf-8")
    result = analyze_cutoff_convergence(manifest, SCHEMA)["result"]
    assert result["decision"]["status"] == "converged"
    assert result["decision"]["recommended"]["ecutwfc_Ry"] == 60
    assert result["decision"]["recommended"]["ecutrho_Ry"] == 490
    assert result["comparisons_to_highest_cutoff"][0]["pass"] is False
    assert result["comparisons_to_highest_cutoff"][1]["pass"] is True


def test_cutoff_preflight_protects_existing_outputs(tmp_path: Path) -> None:
    manifest = _plan(tmp_path)
    task = cutoff_task_from_manifest(manifest)
    runtime = {"ok": True, "message": "QE ok"}
    assert preflight_cutoff_task(task, runtime=runtime)["ok"] is True
    Path(task["outputs"][0]).write_text("partial", encoding="utf-8")
    task = cutoff_task_from_manifest(manifest)
    report = preflight_cutoff_task(task, runtime=runtime)
    assert report["ok"] is False
    assert any(item["name"] == "输出保护" and not item["ok"] for item in report["checks"])
