from __future__ import annotations

from pathlib import Path

from polycrystal_data.kpoint_convergence import (
    analyze_kpoint_convergence,
    generate_kpoint_convergence_inputs,
    kpoint_task_from_manifest,
    preflight_kpoint_task,
)


ROOT = Path(__file__).resolve().parents[1]
PLAN_SCHEMA = ROOT / "schemas" / "masters_kpoint_convergence_plan_v1.schema.json"
RESULT_SCHEMA = ROOT / "schemas" / "masters_kpoint_convergence_result_v1.schema.json"


def _cutoff_result() -> Path:
    return next((ROOT / "output" / "gui_cutoff_tests").glob("**/cutoff_convergence_result.json"))


def _qe_output(energy: float, force: float, pressure: float) -> str:
    atoms = "\n".join(f"atom {index} type 1 force = {force:.8f} 0.0 0.0" for index in range(1, 13))
    return (
        f"! total energy = {energy:.10f} Ry\nconvergence has been achieved in 9 iterations\n"
        f"{atoms}\nTotal force = {force * 12:.8f}\n"
        f"total stress (Ry/bohr**3) (kbar) P= {pressure:.4f}\nJOB DONE.\n"
    )


def test_generate_kpoint_inputs_from_confirmed_cutoff(tmp_path: Path) -> None:
    generated = generate_kpoint_convergence_inputs(_cutoff_result(), tmp_path / "kpoints", PLAN_SCHEMA)
    plan = generated["plan"]
    assert plan["method"]["fixed_ecutwfc_Ry"] == 70
    assert plan["method"]["fixed_ecutrho_Ry"] == 570
    grids = [point["k_grid"] for point in plan["kpoint_series"]["points"]]
    assert grids == [[2, 3, 5], [3, 4, 8], [4, 6, 10]]
    content = Path(plan["kpoint_series"]["points"][1]["path"]).read_text(encoding="utf-8")
    assert "ecutwfc = 70.0" in content
    assert "ecutrho = 570.0" in content
    assert "3 4 8 0 0 0" in content


def test_kpoint_analysis_recommends_medium_grid(tmp_path: Path) -> None:
    manifest = generate_kpoint_convergence_inputs(_cutoff_result(), tmp_path / "kpoints", PLAN_SCHEMA)["path"]
    task = kpoint_task_from_manifest(manifest)
    values = [(-83.295, 0.0390, 7.0), (-83.29855, 0.0382, 6.5), (-83.29870, 0.0381, 6.3)]
    for output, triple in zip(task["outputs"], values):
        path = Path(output); path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_qe_output(*triple), encoding="utf-8")
    result = analyze_kpoint_convergence(manifest, RESULT_SCHEMA)["result"]
    assert result["decision"]["status"] == "converged"
    assert result["decision"]["recommended"]["k_grid"] == [3, 4, 8]
    assert result["comparisons_to_finest_grid"][0]["pass"] is False
    assert result["comparisons_to_finest_grid"][1]["pass"] is True


def test_kpoint_preflight_accepts_clean_generated_plan(tmp_path: Path) -> None:
    manifest = generate_kpoint_convergence_inputs(_cutoff_result(), tmp_path / "kpoints", PLAN_SCHEMA)["path"]
    task = kpoint_task_from_manifest(manifest)
    report = preflight_kpoint_task(task, runtime={"ok": True, "message": "QE ok"})
    assert report["ok"] is True
