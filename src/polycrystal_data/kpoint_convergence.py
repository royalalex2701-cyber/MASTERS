"""由已收敛截断能生成、运行并判定 Quantum ESPRESSO k 点收敛测试。"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .compute_setup import _qe_cutoff_input, _working_structure
from .cutoff_convergence import DEFAULT_THRESHOLDS, RY_TO_EV, parse_qe_scf_output
from .task_control import output_has_job_done, probe_qe_runtime, windows_to_wsl_path


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def generate_kpoint_convergence_inputs(
    cutoff_result_path: str | Path, output_root: str | Path, schema_path: str | Path,
) -> dict[str, Any]:
    cutoff_source = Path(cutoff_result_path).resolve(strict=True)
    cutoff = _load(cutoff_source)
    recommended = (cutoff.get("decision") or {}).get("recommended")
    if cutoff.get("schema_id") != "urn:masters:schema:cutoff-convergence-result:1.0.0" or not recommended:
        raise ValueError("截断能尚未形成可采用的收敛结论。")
    cutoff_plan_path = Path(cutoff["plan"]["path"])
    if not cutoff_plan_path.is_file() or _sha256(cutoff_plan_path) != cutoff["plan"]["sha256"]:
        raise ValueError("截断能计划缺失或内容已改变。")
    cutoff_plan = _load(cutoff_plan_path)
    case_path = Path(cutoff_plan["source"]["path"])
    selection_path = Path(cutoff_plan["upf_selection"]["path"])
    selection = _load(selection_path)
    setup_path = Path(selection["compute_setup"]["path"])
    setup = _load(setup_path)
    case = _load(case_path)
    cell, atoms = _working_structure(case)
    grids = [list(item["grid"]) for item in setup["qe_calibration"]["kpoint_plan"]["candidates"]]
    if len(grids) < 3 or len({tuple(grid) for grid in grids}) != len(grids):
        raise ValueError("计算准备记录没有至少三组互不重复的 k 点网格。")
    functional = selection["functional_consistency"]["normalized_functionals"][0]
    pseudo_dir = setup["qe_calibration"]["pseudopotential_policy"]["pseudo_dir"]
    ecutwfc, ecutrho = recommended["ecutwfc_Ry"], recommended["ecutrho_Ry"]
    identity = {"cutoff_sha256": _sha256(cutoff_source), "grids": grids}
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan_id = "kpoint_plan_" + digest[:16]
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in cutoff["case_id"])
    folder = Path(output_root).resolve() / safe_case / plan_id
    input_dir = folder / "inputs"
    points = []
    for grid in grids:
        tag = "x".join(str(value) for value in grid)
        path = input_dir / f"kgrid_{tag}.in"
        points.append({"k_grid": grid, "k_offset": [0, 0, 0], "path": str(path.resolve())})
    payload = {
        "schema_id": "urn:masters:schema:kpoint-convergence-plan:1.0.0", "schema_version": "1.0.0",
        "plan_id": plan_id, "case_id": cutoff["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
        "upf_selection": {"path": str(selection_path.resolve()), "sha256": _sha256(selection_path)},
        "cutoff_result": {"path": str(cutoff_source), "sha256": _sha256(cutoff_source)},
        "method": {
            "engine": "Quantum ESPRESSO pw.x", "calculation": "scf", "functional": functional,
            "dispersion": "Grimme D3", "dispersion_version": 3, "pseudo_dir": pseudo_dir,
            "fixed_ecutwfc_Ry": ecutwfc, "fixed_ecutrho_Ry": ecutrho, "structure_fixed": True,
        },
        "kpoint_series": {
            "basis": "使用计算准备阶段根据三个倒易矢量长度生成的粗、中、细网格；所有其他设置保持一致。",
            "points": points,
        },
        "status": "inputs_generated",
        "selection_rule": "分别比较每原子总能、最大原子力和压力；只在全部指标满足阈值时采用最低稳定网格。",
        "warnings": ["本阶段只生成输入，不代表 k 点已经收敛。", "最密网格仅作为本批参考；若较疏网格均未通过，必须追加更密网格。"],
    }
    schema = _load(schema_path)
    errors = sorted(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload), key=lambda error: list(error.absolute_path))
    if errors:
        messages = ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]
        raise ValueError("k 点测试计划未通过 Schema：\n" + "\n".join(messages[:8]))
    manifest_path = folder / "manifest.json"
    created = not manifest_path.exists()
    if created:
        input_dir.mkdir(parents=True, exist_ok=True)
        for point in points:
            Path(point["path"]).write_text(_qe_cutoff_input(
                case_id=cutoff["case_id"], cell=cell, atoms=atoms, selected=selection["elements"],
                ecutwfc=int(ecutwfc), ecutrho=int(ecutrho), functional=functional,
                pseudo_dir=pseudo_dir, k_grid=point["k_grid"],
            ), encoding="utf-8")
        script = ["#!/usr/bin/env bash", "set -euo pipefail", "mkdir -p outputs scratch"]
        for point in points:
            name = Path(point["path"]).name
            script.append(f"pw.x -in inputs/{name} | tee outputs/{Path(name).stem}.out")
        (folder / "run_kpoint_convergence.sh").write_text("\n".join(script) + "\n", encoding="utf-8", newline="\n")
        manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(manifest_path.resolve()), "folder": str(folder), "plan": _load(manifest_path)}


def discover_kpoint_plans(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("kpoint_plan_*/manifest.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            payload = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload.get("schema_id") == "urn:masters:schema:kpoint-convergence-plan:1.0.0":
            result.append({"path": str(path.resolve()), "plan": payload})
    return result


def kpoint_task_from_manifest(manifest_path: str | Path) -> dict[str, Any]:
    source = Path(manifest_path).resolve(strict=True)
    manifest = _load(source)
    if manifest.get("schema_id") != "urn:masters:schema:kpoint-convergence-plan:1.0.0":
        raise ValueError("文件不是 MASTERS k 点收敛测试计划。")
    folder = source.parent
    outputs = [folder / "outputs" / (Path(point["path"]).stem + ".out") for point in manifest["kpoint_series"]["points"]]
    result_path = folder / "kpoint_convergence_result.json"
    if result_path.exists():
        status, label = "complete", "k 点收敛分析已完成"
    elif all(output_has_job_done(path) for path in outputs):
        status, label = "analysis_ready", "k 点计算完成，待分析"
    elif any(path.exists() for path in outputs):
        status, label = "output_exists", "存在未完成或部分输出，禁止覆盖"
    else:
        status, label = "ready", "k 点测试可运行"
    return {
        "task_kind": "kpoint_convergence", "stage": "k 点收敛测试", "manifest_path": str(source),
        "working_directory": str(folder.resolve()), "runner": str((folder / "run_kpoint_convergence.sh").resolve()),
        "inputs": [str(Path(point["path"]).resolve()) for point in manifest["kpoint_series"]["points"]],
        "outputs": [str(path.resolve()) for path in outputs], "result_path": str(result_path.resolve()),
        "status": status, "status_label": label, "can_start": status == "ready", "can_analyze": status == "analysis_ready",
    }


def preflight_kpoint_task(task: dict[str, Any], *, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})
    inputs = [Path(path) for path in task["inputs"]]
    existing = [path for path in task["outputs"] if Path(path).exists()]
    add("测试计划", Path(task["manifest_path"]).is_file(), task["manifest_path"])
    add("全部 QE 输入", bool(inputs) and all(path.is_file() and path.stat().st_size > 0 for path in inputs), f"{len(inputs)} 个输入")
    add("批量运行脚本", Path(task["runner"]).is_file(), task["runner"])
    add("输出保护", not existing, "没有旧输出" if not existing else "已有：" + "；".join(existing))
    runtime_result = runtime if runtime is not None else probe_qe_runtime()
    add("QE 运行环境", bool(runtime_result.get("ok")), str(runtime_result.get("message", "")))
    return {"ok": all(item["ok"] for item in checks), "checks": checks, "runtime": runtime_result}


def write_kpoint_task_state(task: dict[str, Any], status: str, **extra: Any) -> Path:
    path = Path(task["working_directory"]) / "gui_kpoint_task_state.json"
    payload = {"record_type": "masters_kpoint_gui_task_state", "status": status, "updated_at": datetime.now(timezone.utc).isoformat(), "manifest_path": task["manifest_path"], **extra}
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path


def start_kpoint_task(task: dict[str, Any]) -> subprocess.Popen[str]:
    existing = [path for path in task["outputs"] if Path(path).exists()]
    if existing:
        raise FileExistsError("已有输出，拒绝覆盖：" + "；".join(existing))
    working = windows_to_wsl_path(task["working_directory"])
    command = ["wsl.exe", "bash", "-lc", f"cd {shlex.quote(working)} && exec bash {shlex.quote('./' + Path(task['runner']).name)}"]
    process = subprocess.Popen(command, cwd=task["working_directory"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    write_kpoint_task_state(task, "running", pid=process.pid, command=command)
    return process


def analyze_kpoint_convergence(
    manifest_path: str | Path, schema_path: str | Path, *, thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    source = Path(manifest_path).resolve(strict=True)
    manifest = _load(source)
    task = kpoint_task_from_manifest(source)
    if task["status"] not in {"analysis_ready", "complete"}:
        raise ValueError("全部 k 点计算尚未正常完成。")
    result_path = Path(task["result_path"])
    if result_path.exists():
        return {"created": False, "path": str(result_path), "result": _load(result_path)}
    case = _load(manifest["source"]["path"])
    _, atoms = _working_structure(case)
    points = []
    for planned, output in zip(manifest["kpoint_series"]["points"], task["outputs"]):
        points.append({"k_grid": planned["k_grid"], "k_offset": planned["k_offset"], **parse_qe_scf_output(output, atom_count=len(atoms))})
    limits = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        limits.update({key: float(value) for key, value in thresholds.items()})
    reference = points[-1]
    comparisons = []
    for point in points[:-1]:
        de = abs(point["total_energy_per_atom_Ry"] - reference["total_energy_per_atom_Ry"]) * RY_TO_EV * 1000.0
        df = abs(point["maximum_force_Ry_per_bohr"] - reference["maximum_force_Ry_per_bohr"])
        dp = abs(point["pressure_kbar"] - reference["pressure_kbar"])
        checks = {"energy": de <= limits["energy_meV_per_atom"], "maximum_force": df <= limits["maximum_force_Ry_per_bohr"], "pressure": dp <= limits["pressure_kbar"]}
        comparisons.append({"k_grid": point["k_grid"], "reference_k_grid": reference["k_grid"], "delta_energy_meV_per_atom": de, "delta_maximum_force_Ry_per_bohr": df, "delta_pressure_kbar": dp, "checks": checks, "pass": all(checks.values())})
    recommended = None
    for index, comparison in enumerate(comparisons):
        if all(item["pass"] for item in comparisons[index:]):
            recommended = {"k_grid": points[index]["k_grid"], "k_offset": points[index]["k_offset"], "reason": "该网格及其后的更密非参考网格相对最密参考均满足全部阈值。"}
            break
    payload = {
        "schema_id": "urn:masters:schema:kpoint-convergence-result:1.0.0", "schema_version": "1.0.0",
        "result_id": "kpoint_result_" + hashlib.sha256((manifest["plan_id"] + json.dumps(limits, sort_keys=True)).encode()).hexdigest()[:16],
        "case_id": manifest["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "plan": {"path": str(source), "sha256": _sha256(source)}, "thresholds": limits,
        "reference": {"k_grid": reference["k_grid"], "k_offset": reference["k_offset"]},
        "points": points, "comparisons_to_finest_grid": comparisons,
        "decision": {"status": "converged" if recommended else "needs_denser_grid", "recommended": recommended},
        "warnings": [] if recommended else ["最密测试网格没有更密参考；必须追加更密网格后再判定。"],
    }
    errors = sorted(Draft202012Validator(_load(schema_path), format_checker=FormatChecker()).iter_errors(payload), key=lambda error: list(error.absolute_path))
    if errors:
        messages = ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]
        raise ValueError("k 点结果未通过 Schema：\n" + "\n".join(messages[:8]))
    result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = result_path.with_name("kpoint_convergence_results.csv")
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ["kx", "ky", "kz", "total_energy_Ry", "total_energy_per_atom_Ry", "maximum_force_Ry_per_bohr", "pressure_kbar", "scf_iterations"]
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for point in points:
            writer.writerow({"kx": point["k_grid"][0], "ky": point["k_grid"][1], "kz": point["k_grid"][2], **{key: point[key] for key in fields[3:]}})
    return {"created": True, "path": str(result_path), "csv_path": str(csv_path), "result": payload}
