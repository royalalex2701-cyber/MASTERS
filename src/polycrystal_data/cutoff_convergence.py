"""运行、解析并判定 Quantum ESPRESSO 截断能收敛测试。"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .task_control import output_has_job_done, probe_qe_runtime, windows_to_wsl_path


RY_TO_EV = 13.605693122994
DEFAULT_THRESHOLDS = {
    "energy_meV_per_atom": 1.0,
    "maximum_force_Ry_per_bohr": 0.001,
    "pressure_kbar": 0.5,
}


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def cutoff_task_from_manifest(manifest_path: str | Path) -> dict[str, Any]:
    manifest_source = Path(manifest_path).resolve(strict=True)
    manifest = _load(manifest_source)
    if manifest.get("schema_id") != "urn:masters:schema:cutoff-convergence-plan:1.0.0":
        raise ValueError("文件不是 MASTERS 截断能收敛测试计划。")
    folder = manifest_source.parent
    outputs = [folder / "outputs" / (Path(point["path"]).stem + ".out") for point in manifest["cutoff_series"]["points"]]
    result_path = folder / "cutoff_convergence_result.json"
    if result_path.exists():
        status, label = "complete", "收敛分析已完成"
    elif all(output_has_job_done(path) for path in outputs):
        status, label = "analysis_ready", "计算完成，待分析"
    elif any(path.exists() for path in outputs):
        status, label = "output_exists", "存在未完成或部分输出，禁止覆盖"
    else:
        status, label = "ready", "可运行"
    return {
        "task_kind": "cutoff_convergence", "stage": "截断能收敛测试",
        "manifest_path": str(manifest_source), "working_directory": str(folder.resolve()),
        "runner": str((folder / "run_cutoff_convergence.sh").resolve()),
        "inputs": [str(Path(point["path"]).resolve()) for point in manifest["cutoff_series"]["points"]],
        "outputs": [str(path.resolve()) for path in outputs], "result_path": str(result_path.resolve()),
        "status": status, "status_label": label, "can_start": status == "ready",
        "can_analyze": status == "analysis_ready", "case_id": manifest["case_id"],
    }


def preflight_cutoff_task(task: dict[str, Any], *, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    manifest = Path(task["manifest_path"])
    runner = Path(task["runner"])
    inputs = [Path(path) for path in task["inputs"]]
    outputs = [Path(path) for path in task["outputs"]]
    add("测试计划", manifest.is_file(), str(manifest))
    add("全部 QE 输入", bool(inputs) and all(path.is_file() and path.stat().st_size > 0 for path in inputs), f"{len(inputs)} 个输入")
    add("批量运行脚本", runner.is_file() and runner.stat().st_size > 0, str(runner))
    existing = [str(path) for path in outputs if path.exists()]
    add("输出保护", not existing, "没有旧输出" if not existing else "已有：" + "；".join(existing))
    runtime_result = runtime if runtime is not None else probe_qe_runtime()
    add("QE 运行环境", bool(runtime_result.get("ok")), str(runtime_result.get("message", "")))
    return {"ok": all(item["ok"] for item in checks), "checks": checks, "runtime": runtime_result}


def write_cutoff_task_state(task: dict[str, Any], status: str, **extra: Any) -> Path:
    destination = Path(task["working_directory"]) / "gui_cutoff_task_state.json"
    payload = {
        "record_type": "masters_cutoff_gui_task_state", "status": status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "manifest_path": task["manifest_path"], **extra,
    }
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, destination)
    return destination


def start_cutoff_task(task: dict[str, Any]) -> subprocess.Popen[str]:
    existing = [path for path in task["outputs"] if Path(path).exists()]
    if existing:
        raise FileExistsError("已有输出，拒绝覆盖：" + "；".join(existing))
    working = windows_to_wsl_path(task["working_directory"])
    runner_name = Path(task["runner"]).name
    command = ["wsl.exe", "bash", "-lc", f"cd {shlex.quote(working)} && exec bash {shlex.quote('./' + runner_name)}"]
    process = subprocess.Popen(
        command, cwd=task["working_directory"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    write_cutoff_task_state(task, "running", pid=process.pid, command=command)
    return process


def parse_qe_scf_output(path: str | Path, *, atom_count: int) -> dict[str, Any]:
    source = Path(path).resolve(strict=True)
    text = source.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE." not in text:
        raise ValueError(f"{source.name} 没有 JOB DONE.")
    if "convergence has been achieved" not in text:
        raise ValueError(f"{source.name} 没有达到电子自洽。")
    if "Error in routine" in text:
        raise ValueError(f"{source.name} 包含 Quantum ESPRESSO 错误。")
    energies = re.findall(r"!\s+total energy\s+=\s+([-+0-9.EeDd]+)\s+Ry", text)
    iterations = re.findall(r"convergence has been achieved in\s+(\d+)\s+iterations", text)
    forces = [
        tuple(float(value.replace("D", "E").replace("d", "e")) for value in match)
        for match in re.findall(
            r"atom\s+\d+\s+type\s+\d+\s+force\s+=\s+([-+0-9.EeDd]+)\s+([-+0-9.EeDd]+)\s+([-+0-9.EeDd]+)", text,
        )
    ]
    pressures = re.findall(r"P=\s*([-+0-9.EeDd]+)", text)
    total_forces = re.findall(r"Total force\s+=\s+([-+0-9.EeDd]+)", text)
    if not energies or not iterations or len(forces) < atom_count or not pressures:
        raise ValueError(f"{source.name} 缺少总能、迭代次数、逐原子力或压力。")
    final_forces = forces[-atom_count:]
    maximum_force = max(math.sqrt(sum(component * component for component in vector)) for vector in final_forces)
    energy = float(energies[-1].replace("D", "E").replace("d", "e"))
    return {
        "output": {"path": str(source), "sha256": _sha256(source)},
        "total_energy_Ry": energy, "total_energy_per_atom_Ry": energy / atom_count,
        "maximum_force_Ry_per_bohr": maximum_force,
        "total_force_Ry_per_bohr": float(total_forces[-1].replace("D", "E").replace("d", "e")) if total_forces else None,
        "pressure_kbar": float(pressures[-1].replace("D", "E").replace("d", "e")),
        "scf_iterations": int(iterations[-1]), "electronic_convergence": True, "job_done": True,
    }


def analyze_cutoff_convergence(
    manifest_path: str | Path,
    schema_path: str | Path,
    *, thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    manifest_source = Path(manifest_path).resolve(strict=True)
    manifest = _load(manifest_source)
    task = cutoff_task_from_manifest(manifest_source)
    if task["status"] not in {"analysis_ready", "complete"}:
        raise ValueError("四个截断能计算尚未全部正常完成。")
    result_path = Path(task["result_path"])
    if result_path.exists():
        return {"created": False, "path": str(result_path), "result": _load(result_path)}
    case = _load(manifest["source"]["path"])
    atoms = next(
        ((case.get("representations") or {}).get(name, {}).get("atoms") or [] for name in ("working", "standard", "source")
         if (case.get("representations") or {}).get(name, {}).get("atoms")),
        [],
    )
    if not atoms:
        raise ValueError("来源结构没有原子坐标，不能换算每原子能量。")
    points = []
    for planned, output in zip(manifest["cutoff_series"]["points"], task["outputs"]):
        parsed = parse_qe_scf_output(output, atom_count=len(atoms))
        points.append({"ecutwfc_Ry": planned["ecutwfc_Ry"], "ecutrho_Ry": planned["ecutrho_Ry"], **parsed})
    limits = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        limits.update({key: float(value) for key, value in thresholds.items()})
    if any(value <= 0 for value in limits.values()):
        raise ValueError("所有收敛阈值都必须大于零。")
    reference = points[-1]
    comparisons = []
    for point in points[:-1]:
        delta_energy = abs(point["total_energy_per_atom_Ry"] - reference["total_energy_per_atom_Ry"]) * RY_TO_EV * 1000.0
        delta_force = abs(point["maximum_force_Ry_per_bohr"] - reference["maximum_force_Ry_per_bohr"])
        delta_pressure = abs(point["pressure_kbar"] - reference["pressure_kbar"])
        checks = {
            "energy": delta_energy <= limits["energy_meV_per_atom"],
            "maximum_force": delta_force <= limits["maximum_force_Ry_per_bohr"],
            "pressure": delta_pressure <= limits["pressure_kbar"],
        }
        comparisons.append({
            "ecutwfc_Ry": point["ecutwfc_Ry"], "reference_ecutwfc_Ry": reference["ecutwfc_Ry"],
            "delta_energy_meV_per_atom": delta_energy, "delta_maximum_force_Ry_per_bohr": delta_force,
            "delta_pressure_kbar": delta_pressure, "checks": checks, "pass": all(checks.values()),
        })
    recommended = None
    for index, comparison in enumerate(comparisons):
        if all(item["pass"] for item in comparisons[index:]):
            recommended = {
                "ecutwfc_Ry": points[index]["ecutwfc_Ry"], "ecutrho_Ry": points[index]["ecutrho_Ry"],
                "reason": "该点及所有更高的非参考测试点相对最高截断能参考均满足全部阈值。",
            }
            break
    decision_status = "converged" if recommended else "needs_higher_cutoff"
    payload = {
        "schema_id": "urn:masters:schema:cutoff-convergence-result:1.0.0", "schema_version": "1.0.0",
        "result_id": "cutoff_result_" + hashlib.sha256((manifest["plan_id"] + json.dumps(limits, sort_keys=True)).encode()).hexdigest()[:16],
        "case_id": manifest["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "plan": {"path": str(manifest_source), "sha256": _sha256(manifest_source)},
        "thresholds": limits, "reference": {"ecutwfc_Ry": reference["ecutwfc_Ry"], "ecutrho_Ry": reference["ecutrho_Ry"]},
        "points": points, "comparisons_to_highest_cutoff": comparisons,
        "decision": {"status": decision_status, "recommended": recommended},
        "warnings": (["最高测试点没有更高截断能参考；若较低点均不满足阈值，必须追加更高测试点。"] if recommended is None else []),
    }
    schema = _load(schema_path)
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload), key=lambda error: list(error.absolute_path))
    if errors:
        messages = ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]
        raise ValueError("截断能结果未通过 Schema：\n" + "\n".join(messages[:8]))
    result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = result_path.with_name("cutoff_convergence_results.csv")
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fieldnames = ["ecutwfc_Ry", "ecutrho_Ry", "total_energy_Ry", "total_energy_per_atom_Ry", "maximum_force_Ry_per_bohr", "pressure_kbar", "scf_iterations"]
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows({key: point[key] for key in fieldnames} for point in points)
    return {"created": True, "path": str(result_path), "csv_path": str(csv_path), "result": payload}
