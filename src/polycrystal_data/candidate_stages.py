"""Pareto 候选的 S0→S1→S2a→S2b 阶段队列。

候选路线与“文献已知坐标路线”分开保存。每个候选都冻结自己的 AIREBO
松弛结构、建立候选专属 case 和 S0 记录，并且只在父阶段完成后解锁下一阶段。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi
from jsonschema import Draft202012Validator, FormatChecker

from .candidate_screening import discover_candidates, read_cif_structure
from .crystallography import _infer_periodic_bonds, _spglib_check
from .qe import build_s1_fixed_cell_qe, build_s2a_transverse_qe, build_s2b_full_lengths_qe
from .task_control import output_has_job_done, task_from_manifest


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def _json_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest().upper()


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in value)


def _write_json_new(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return path


def _copy_new(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"目标快照已存在，拒绝覆盖：{destination}")
    shutil.copy2(source, destination)
    return destination


def _cell_for_case(structure: dict[str, Any]) -> dict[str, Any]:
    cell = structure["cell"]
    system = "orthorhombic" if all(abs(cell[key] - 90.0) < 1e-7 for key in ("alpha", "beta", "gamma")) else "unknown"
    return {
        "a_angstrom": cell["a"], "b_angstrom": cell["b"], "c_angstrom": cell["c"],
        "alpha_deg": cell["alpha"], "beta_deg": cell["beta"], "gamma_deg": cell["gamma"],
        "crystal_system": system, "source_refs": [],
        "derived_fields": ["candidate_AIREBO_relaxed_CIF"],
    }


def _element_displacements(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for key in ("working", "source", "standard"):
        representation = (case.get("representations") or {}).get(key) or {}
        for atom in representation.get("atoms") or []:
            value = atom.get("displacement_parameters")
            if value and atom.get("element") not in result:
                result[str(atom["element"])] = copy.deepcopy(value)
    return result


def _candidate_atoms(structure: dict[str, Any], case: dict[str, Any]) -> list[dict[str, Any]]:
    displacement = _element_displacements(case)
    atoms = []
    for index, atom in enumerate(structure["atoms"], start=1):
        element = atom["element"]
        atoms.append(
            {
                "atom_site_id": f"candidate_atom_{index:04d}",
                "label": atom.get("label") or f"{element}{index}",
                "element": element,
                "fractional_xyz": [float(value) % 1.0 for value in atom["fractional_xyz"]],
                "occupancy": 1.0,
                "displacement_parameters": copy.deepcopy(displacement.get(element) or {
                    "parameterization": "none", "u_iso_angstrom2": None,
                    "u_aniso_angstrom2": None, "component_completeness": "not_reported",
                    "origin": "not_reported",
                }),
                "origin": "candidate_AIREBO_relaxed",
                "source_refs": [],
            }
        )
    return atoms


def _candidate_case(
    base_case: dict[str, Any], candidate_id: str, structure: dict[str, Any], source_cif: Path,
) -> dict[str, Any]:
    case = copy.deepcopy(base_case)
    base_case_id = str(base_case["case_id"])
    case["case_id"] = f"{base_case_id}.candidate.{candidate_id}"
    case["candidate_context"] = {
        "base_case_id": base_case_id,
        "candidate_id": candidate_id,
        "starting_structure_path": str(source_cif.resolve()),
        "starting_structure_sha256": _sha256(source_cif),
        "coordinate_policy": "AIREBO固定实验晶胞松弛后的候选结构；不使用文献报道原子坐标替换候选。",
    }
    working = case["representations"]["working"]
    working.update(
        {
            "status": "available", "cell": _cell_for_case(structure),
            "coordinate_scope": "full_cell", "atoms": _candidate_atoms(structure, base_case),
            "chain_axis": "c",
        }
    )
    case.setdefault("route_decision", {})["status"] = "ready_for_s0"
    case["route_decision"]["next_steps"] = ["候选S0验证", "S1固定候选晶胞原子优化", "S2a", "S2b"]
    counts = Counter(atom["element"] for atom in structure["atoms"])
    case.setdefault("crystallography_preparation", {})["empirical_formula"] = "".join(
        element + (str(count) if count != 1 else "") for element, count in sorted(counts.items())
    )
    return case


def _topology_and_symmetry(case: dict[str, Any]) -> dict[str, Any]:
    working = case["representations"]["working"]
    cell_data = working["cell"]
    atoms = working["atoms"]
    cell = gemmi.UnitCell(
        cell_data["a_angstrom"], cell_data["b_angstrom"], cell_data["c_angstrom"],
        cell_data["alpha_deg"], cell_data["beta_deg"], cell_data["gamma_deg"],
    )
    bonds, bond_status, degrees = _infer_periodic_bonds(cell, atoms)
    number, symbol = _spglib_check(cell_data, atoms, 1e-3)
    periodic_count = sum(bond["bond_type"] == "periodic" for bond in bonds)
    return {
        "periodic_topology_status": bond_status,
        "inferred_bond_count": len(bonds),
        "periodic_bond_count": periodic_count,
        "coordination_numbers": degrees,
        "detected_space_group_number": number,
        "detected_space_group_symbol": symbol,
        "symmetry_tolerance_fractional": 1e-3,
    }


def _s0_record(
    case_path: Path, candidate_record_path: Path, candidate: dict[str, Any],
    snapshot: Path, topology: dict[str, Any],
) -> dict[str, Any]:
    diff = candidate["diffraction_evaluations"][-1]
    energy = candidate["evaluations"][-1]
    status = "complete" if topology["periodic_topology_status"] == "pass" else "complete_with_warnings"
    return {
        "schema_id": "urn:masters:schema:candidate-s0-record:1.0.0",
        "schema_version": "1.0.0",
        "s0_id": f"{candidate['candidate_id']}.S0_generated",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "stage": "S0_generated", "status": status,
        "parent_case": {"case_id": _load(case_path)["case_id"], "path": str(case_path), "sha256": _sha256(case_path)},
        "parent_candidate": {"candidate_id": candidate["candidate_id"], "path": str(candidate_record_path), "sha256": _sha256(candidate_record_path)},
        "structure": {
            "coordinate_policy": "冻结AIREBO松弛后、参与衍射评分的同一CIF；S0不再移动原子或晶胞。",
            "cif_path": str(snapshot), "sha256": _sha256(snapshot),
            "atom_count": candidate["structure"]["atom_count"],
            "composition": candidate["structure"]["composition"],
        },
        "fast_energy_baseline": {
            "model": energy["model"], "energy_per_repeat_ev": energy["energy_per_repeat_ev"],
            "evaluation_id": energy["evaluation_id"],
        },
        "reflection_validation": {
            "dataset_id": diff["dataset_id"], "reflection_count": diff["reflection_count"],
            "R1_vs_Fobs_all_rows": diff["r1_all_rows"],
            "R1_vs_Fobs_nonoverlap_rows": diff["r1_nonoverlap_rows"],
            "R1_vs_Fobs_overlap_intensity_grouped": diff["r1_overlap_grouped"],
            "pearson_Fcalc_vs_Fobs": diff["pearson"],
            "selected_mismatch_name": diff["selected_mismatch_name"],
            "selected_mismatch": diff["selected_mismatch"],
            "details_path": diff["details_path"], "details_sha256": diff["details_sha256"],
        },
        "structure_validation": topology,
        "limitations": [
            "S0能量来自AIREBO快速筛选，不能与后续DFT绝对能量直接混排。",
            "周期成键由共价半径和距离自动推断；警告结构必须人工复核后才能进入S1。",
            "衍射只作独立验证，没有加入AIREBO或DFT目标函数。",
        ],
        "next_step": ["周期拓扑通过后运行S1固定晶胞DFT优化。"],
    }


def _validate(payload: dict[str, Any], schema_path: str | Path) -> None:
    schema = _load(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        error = errors[0]
        location = "/" + "/".join(str(part) for part in error.absolute_path)
        raise ValueError(f"候选阶段队列未通过Schema：{location} {error.message}")


def _eligible_candidates(case_id: str, candidate_root: str | Path) -> list[dict[str, Any]]:
    eligible = []
    for item in discover_candidates(case_id, candidate_root):
        record = item["record"]
        selection = record.get("selection") or {}
        if selection.get("pareto_status") != "pareto" or selection.get("retention_status") != "retained_for_s0_s1_s2":
            continue
        energies = [entry for entry in record.get("evaluations", []) if entry.get("status") == "complete"]
        diffractions = [entry for entry in record.get("diffraction_evaluations", []) if entry.get("status") == "complete"]
        if not energies or not diffractions:
            raise ValueError(f"Pareto候选缺少可追溯的能量或衍射评价：{record['candidate_id']}")
        cif = Path(energies[-1]["relaxed_cif_path"]).resolve(strict=True)
        if _sha256(cif) != str(energies[-1]["relaxed_cif_sha256"]).upper():
            raise ValueError(f"Pareto候选松弛CIF哈希不一致：{record['candidate_id']}")
        if str(diffractions[-1]["input_structure_sha256"]).upper() != _sha256(cif):
            raise ValueError(f"能量松弛结构与衍射评分结构不是同一文件：{record['candidate_id']}")
        eligible.append({**item, "energy": energies[-1], "diffraction": diffractions[-1], "cif": cif})
    return sorted(eligible, key=lambda item: item["record"]["candidate_id"])


def prepare_candidate_stage_queue(
    case_path: str | Path,
    candidate_root: str | Path,
    output_root: str | Path,
    queue_schema_path: str | Path,
) -> dict[str, Any]:
    """冻结所有 Pareto 保留候选的 S0，并为通过拓扑检查者准备 S1。"""

    source_case_path = Path(case_path).resolve(strict=True)
    base_case = _load(source_case_path)
    eligible = _eligible_candidates(base_case["case_id"], candidate_root)
    if not eligible:
        raise ValueError("没有同时满足 Pareto 保留、能量完成和衍射完成的候选。")
    identity = {
        "case_sha256": _sha256(source_case_path),
        "candidates": [
            [item["record"]["candidate_id"], _sha256(item["path"]), _sha256(item["cif"])]
            for item in eligible
        ],
    }
    queue_id = "candidate_stages_" + _json_digest(identity)[:16].lower()
    root = Path(output_root).resolve() / _safe(base_case["case_id"]) / queue_id
    queue_path = root / "candidate_stage_queue.json"
    if queue_path.exists():
        return {"status": "reused", "path": str(queue_path), "queue": refresh_candidate_stage_queue(queue_path)}
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"候选队列目录非空，拒绝覆盖：{root}")

    entries = []
    for item in eligible:
        candidate = item["record"]
        candidate_id = candidate["candidate_id"]
        folder = root / "candidates" / _safe(candidate_id)
        s0_dir = folder / "00_S0"
        snapshot = _copy_new(item["cif"], s0_dir / "S0_candidate_starting_structure.cif")
        structure = read_cif_structure(snapshot)
        derived_case = _candidate_case(base_case, candidate_id, structure, snapshot)
        derived_case_path = _write_json_new(s0_dir / "candidate_case.json", derived_case)
        topology = _topology_and_symmetry(derived_case)
        s0 = _s0_record(derived_case_path, Path(item["path"]).resolve(), candidate, snapshot, topology)
        s0_path = _write_json_new(s0_dir / "candidate_S0_record.json", s0)
        stages: dict[str, Any] = {
            "S0": {"status": s0["status"], "record_path": str(s0_path), "structure_path": str(snapshot)},
            "S1": {"status": "blocked_topology_review", "requires": "S0 periodic topology pass"},
            "S2a": {"status": "blocked", "requires": "S1 complete"},
            "S2b": {"status": "blocked", "requires": "S2a complete"},
        }
        elements = sorted(structure["composition"])
        if topology["periodic_topology_status"] == "pass" and set(elements).issubset({"C", "H"}):
            manifest = build_s1_fixed_cell_qe(derived_case_path, s0_path, folder / "01_S1")
            stages["S1"] = {
                "status": "ready_to_run", "manifest_path": str(folder / "01_S1" / "S1_input_manifest.json"),
                "expected_output": manifest["artifacts"]["expected_output"],
            }
        elif topology["periodic_topology_status"] == "pass":
            stages["S1"] = {
                "status": "blocked_pseudopotential_setup",
                "requires": "为元素 " + ", ".join(elements) + " 完成赝势与截断能校准",
            }
        entries.append(
            {
                "candidate_id": candidate_id,
                "candidate_record": {"path": str(Path(item["path"]).resolve()), "sha256": _sha256(item["path"])},
                "candidate_case": {"path": str(derived_case_path), "sha256": _sha256(derived_case_path)},
                "selection_metrics": {
                    "energy_per_repeat_ev": candidate["metrics"]["energy_per_repeat_ev"],
                    "diffraction_mismatch": candidate["metrics"]["diffraction_mismatch"],
                    "pareto_status": candidate["selection"]["pareto_status"],
                },
                "stages": stages,
            }
        )
    queue = {
        "schema_id": "urn:masters:schema:candidate-stage-queue:1.0.0",
        "schema_version": "1.0.0", "queue_id": queue_id,
        "case_id": base_case["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "ready", "selection_policy": "all_pareto_retained_candidates",
        "case": {"path": str(source_case_path), "sha256": _sha256(source_case_path)},
        "candidate_count": len(entries), "candidates": entries,
        "execution_policy": {
            "sequence": ["S0", "S1", "S2a", "S2b"],
            "parallel_candidates_allowed": True,
            "local_default_concurrency": 1,
            "diffraction_coupling": "recalculate_after_each_stage; never add to DFT objective",
            "overwrite_policy": "immutable stage directories; existing outputs are never overwritten",
        },
    }
    _validate(queue, queue_schema_path)
    _write_json_new(queue_path, queue)
    return {"status": "created", "path": str(queue_path), "queue": queue}


def _task_status(manifest_path: Path, record_name: str) -> str:
    if not manifest_path.exists():
        return "blocked"
    manifest = _load(manifest_path)
    output = Path(manifest["artifacts"]["expected_output"])
    record = manifest_path.parent / record_name
    if record.exists() and output_has_job_done(output):
        return "complete"
    if output_has_job_done(output):
        return "analysis_ready"
    if output.exists():
        return "output_exists"
    return "ready_to_run"


def refresh_candidate_stage_queue(queue_path: str | Path) -> dict[str, Any]:
    """按实际文件刷新队列状态，不把运行时状态写回不可变队列。"""

    queue = _load(queue_path)
    refreshed = copy.deepcopy(queue)
    for entry in refreshed["candidates"]:
        folder = Path(entry["stages"]["S0"]["record_path"]).parent.parent
        definitions = {
            "S1": (folder / "01_S1" / "S1_input_manifest.json", "S1_fixed_cell_record.json"),
            "S2a": (folder / "02_S2a" / "S2a_input_manifest.json", "S2a_transverse_record.json"),
            "S2b": (folder / "03_S2b" / "S2b_input_manifest.json", "S2b_full_lengths_record.json"),
        }
        for stage, (manifest, record_name) in definitions.items():
            if manifest.exists():
                entry["stages"][stage]["status"] = _task_status(manifest, record_name)
                entry["stages"][stage]["manifest_path"] = str(manifest.resolve())
    return refreshed


def advance_candidate_stage(queue_path: str | Path, candidate_id: str, stage: str) -> dict[str, Any]:
    """父阶段完成后生成 S2a 或 S2b 输入；S1 已在建队时生成。"""

    queue = refresh_candidate_stage_queue(queue_path)
    entry = next((item for item in queue["candidates"] if item["candidate_id"] == candidate_id), None)
    if entry is None:
        raise ValueError(f"队列中没有候选：{candidate_id}")
    folder = Path(entry["stages"]["S0"]["record_path"]).parent.parent
    case_path = Path(entry["candidate_case"]["path"])
    if stage == "S2a":
        parent = folder / "01_S1" / "S1_fixed_cell_record.json"
        if entry["stages"]["S1"]["status"] != "complete" or not parent.exists():
            raise ValueError("S1 尚未完成并分析，不能生成 S2a。")
        manifest = build_s2a_transverse_qe(case_path, parent, folder / "02_S2a")
        manifest_path = folder / "02_S2a" / "S2a_input_manifest.json"
    elif stage == "S2b":
        parent = folder / "02_S2a" / "S2a_transverse_record.json"
        if entry["stages"]["S2a"]["status"] != "complete" or not parent.exists():
            raise ValueError("S2a 尚未完成并分析，不能生成 S2b。")
        manifest = build_s2b_full_lengths_qe(case_path, parent, folder / "03_S2b")
        manifest_path = folder / "03_S2b" / "S2b_input_manifest.json"
    else:
        raise ValueError("候选队列只允许按依赖解锁 S2a 或 S2b。")
    return {"status": "created", "manifest_path": str(manifest_path), "manifest": manifest}


def discover_candidate_stage_queues(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    root = Path(output_root) / _safe(case_id)
    if not root.exists():
        return []
    result = []
    for path in root.glob("*/candidate_stage_queue.json"):
        try:
            queue = refresh_candidate_stage_queue(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        result.append({"path": str(path.resolve()), "queue": queue, "mtime": path.stat().st_mtime})
    return sorted(result, key=lambda item: item["mtime"], reverse=True)


def candidate_queue_progress(queue_path: str | Path) -> dict[str, Any]:
    """返回 GUI 使用的候选×阶段进度，不修改科学记录。"""

    queue = refresh_candidate_stage_queue(queue_path)
    total = len(queue["candidates"]) * 4
    completed = sum(
        entry["stages"][stage]["status"] in {"complete", "complete_with_warnings"}
        for entry in queue["candidates"] for stage in ("S0", "S1", "S2a", "S2b")
    )
    counts: dict[str, int] = {}
    for stage in ("S0", "S1", "S2a", "S2b"):
        counts[stage] = sum(
            entry["stages"][stage]["status"] in {"complete", "complete_with_warnings"}
            for entry in queue["candidates"]
        )
    return {
        "queue_id": queue["queue_id"], "candidate_count": len(queue["candidates"]),
        "completed_stage_units": completed, "total_stage_units": total,
        "percent": 100.0 * completed / total if total else 0.0,
        "completed_by_stage": counts,
    }


def next_candidate_queue_action(queue_path: str | Path) -> dict[str, Any]:
    """按阶段屏障选择下一动作：先完成全部 S1，再进入 S2a，最后 S2b。"""

    queue_path = Path(queue_path).resolve(strict=True)
    queue = refresh_candidate_stage_queue(queue_path)
    entries = sorted(queue["candidates"], key=lambda item: item["candidate_id"])
    parent_stage = {"S1": "S0", "S2a": "S1", "S2b": "S2a"}
    for stage in ("S1", "S2a", "S2b"):
        for entry in entries:
            state = entry["stages"][stage]
            if state["status"] == "analysis_ready":
                task = task_from_manifest(state["manifest_path"])
                task.update({"candidate_id": entry["candidate_id"], "candidate_queue_path": str(queue_path)})
                return {"kind": "analyze", "stage": stage, "candidate_id": entry["candidate_id"], "task": task}
        for entry in entries:
            state = entry["stages"][stage]
            if state["status"] == "output_exists":
                return {
                    "kind": "blocked", "stage": stage, "candidate_id": entry["candidate_id"],
                    "reason": "发现未完成或异常的既有输出；为防覆盖，批处理已停止，请先检查输出。",
                }
        for entry in entries:
            state = entry["stages"][stage]
            if state["status"] == "ready_to_run":
                task = task_from_manifest(state["manifest_path"])
                task.update({"candidate_id": entry["candidate_id"], "candidate_queue_path": str(queue_path)})
                return {"kind": "run", "stage": stage, "candidate_id": entry["candidate_id"], "task": task}

        incomplete = [
            entry for entry in entries
            if entry["stages"][stage]["status"] not in {"complete", "complete_with_warnings"}
        ]
        if not incomplete:
            continue
        if stage in {"S2a", "S2b"}:
            parent = parent_stage[stage]
            for entry in incomplete:
                parent_status = entry["stages"][parent]["status"]
                current_status = entry["stages"][stage]["status"]
                if parent_status in {"complete", "complete_with_warnings"} and current_status == "blocked":
                    return {
                        "kind": "prepare", "stage": stage,
                        "candidate_id": entry["candidate_id"], "queue_path": str(queue_path),
                    }
        first = incomplete[0]
        state = first["stages"][stage]
        return {
            "kind": "blocked", "stage": stage, "candidate_id": first["candidate_id"],
            "reason": state.get("requires") or f"{stage} 当前状态为 {state['status']}，需要人工处理。",
        }
    return {"kind": "complete", "progress": candidate_queue_progress(queue_path)}


def write_candidate_batch_state(
    queue_path: str | Path,
    status: str,
    *,
    current_action: dict[str, Any] | None = None,
    message: str | None = None,
) -> Path:
    """原子写入非科学性的批处理运行状态，便于重启界面后诊断。"""

    queue_path = Path(queue_path).resolve(strict=True)
    destination = queue_path.parent / "candidate_batch_state.json"
    action = copy.deepcopy(current_action)
    if action and "task" in action:
        task = action.pop("task")
        action["task_manifest_path"] = task.get("manifest_path")
    payload = {
        "record_type": "masters_candidate_batch_state",
        "queue_path": str(queue_path), "queue_sha256": _sha256(queue_path),
        "status": status, "updated_at": datetime.now(timezone.utc).isoformat(),
        "current_action": action, "message": message,
        "progress": candidate_queue_progress(queue_path),
    }
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, destination)
    return destination
