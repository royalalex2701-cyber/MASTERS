"""从标准 case-input 到 S2b 的图形界面工作流控制器。"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .crystallography import prepare_crystallography
from .qe import build_s1_fixed_cell_qe, build_s2a_transverse_qe, build_s2b_full_lengths_qe
from .structure_factors import build_s0_record


def _load(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in value)


def workflow_directory(case_path: str | Path, workflow_root: str | Path) -> Path:
    case = _load(case_path)
    stable_digest = str((case.get("source_record") or {}).get("sha256") or _sha256(case_path)).upper()
    return Path(workflow_root).resolve() / _safe(case["case_id"]) / stable_digest[:12]


def _validate(payload: dict[str, Any], schema_path: str | Path) -> None:
    schema = _load(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        first = errors[0]
        location = "/" + "/".join(str(part) for part in first.absolute_path)
        raise ValueError(f"输出未通过 Schema：{location} {first.message}")


def _write_new(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return path


def prepare_crystallography_step(
    case_path: str | Path,
    workflow_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    root = workflow_directory(case_path, workflow_root)
    destination = root / "01_crystallography" / "prepared_case.json"
    if destination.exists():
        return {"status": "reused", "case_path": str(destination), "report": _load(destination)["crystallography_preparation"]}
    prepared = prepare_crystallography(_load(case_path), dedup_tolerance_angstrom=1e-5, symprec=1e-3)
    _validate(prepared, schema_path)
    _write_new(destination, prepared)
    return {"status": "created", "case_path": str(destination), "report": prepared["crystallography_preparation"]}


def confirm_assumptions_step(
    prepared_case_path: str | Path,
    workflow_root: str | Path,
    schema_path: str | Path,
    *,
    accept_full_occupancy: bool = False,
    accept_polymer_graph: bool = False,
    accepted_assumption_ids: set[str] | list[str] | tuple[str, ...] | None = None,
    reviewer: str = "project_user",
) -> dict[str, Any]:
    case = deepcopy(_load(prepared_case_path))
    if not case["crystallography_preparation"]["automatic_steps_complete"]:
        raise ValueError("晶体学自动准备尚未完成。")
    root = workflow_directory(prepared_case_path, workflow_root)
    destination = root / "02_confirmation" / "confirmed_case.json"
    review_path = root / "02_confirmation" / "human_review.json"
    if destination.exists() and review_path.exists():
        return {"status": "reused", "case_path": str(destination), "review_path": str(review_path)}

    proposed = {
        item["assumption_id"]
        for item in case.get("assumption_manifest", [])
        if item.get("status") == "proposed"
    }
    accepted = set(accepted_assumption_ids or [])
    # 保留旧接口，已有任务和脚本仍可用两个明确布尔决定完成确认。
    if accept_full_occupancy:
        accepted.update(
            item["assumption_id"] for item in case.get("assumption_manifest", [])
            if item.get("assumption_id") == "unreported_occupancy_full"
            or "occup" in str(item.get("subject", "")).lower()
        )
    if accept_polymer_graph:
        accepted.update(
            item["assumption_id"] for item in case.get("assumption_manifest", [])
            if "topology_validation" in (item.get("used_in") or [])
            or "graph" in str(item.get("subject", "")).lower()
        )
    missing = proposed - accepted
    if missing:
        raise ValueError("必须分别确认以下待审核假设：" + "、".join(sorted(missing)))

    occupancy_assumptions = {
        item["assumption_id"] for item in case.get("assumption_manifest", [])
        if item.get("assumption_id") == "unreported_occupancy_full"
        or "occup" in str(item.get("subject", "")).lower()
    }
    found: set[str] = set()
    for assumption in case["assumption_manifest"]:
        if assumption["assumption_id"] in accepted and assumption.get("status") == "proposed":
            assumption["status"] = "accepted"
            assumption["reason"] += " 项目用户已在图形界面明确确认用于本次计算。"
            found.add(assumption["assumption_id"])
    if accepted & occupancy_assumptions:
        for representation in case["representations"].values():
            for atom in representation["atoms"]:
                if atom["occupancy"] is None:
                    atom["occupancy"] = 1.0
        case["occupancy_treatment"].update(
            {
                "s0_policy": "来源未报告占位率；经项目用户确认，本次确定结构按全部原子满占位（1.0）计算。",
                "dft_policy": "本次有序确定结构按满占位进入 S1/S2。",
                "status": "ready",
            }
        )
    case["chemistry"]["topology_validation_status"] = "valid"
    case["chemistry"]["repeat_graph"]["review_status"] = "human_verified"
    case["crystallography_preparation"]["status"] = "complete"
    case["crystallography_preparation"]["messages"].append(
        f"项目用户在 GUI 中逐项确认 {len(found)} 条待审核假设。"
    )
    case["route_decision"].update(
        {
            "status": "ready_for_s0",
            "next_steps": ["建立 S0_reported", "复算实验反射 Fcalc", "生成 S1 固定实验晶胞输入"],
        }
    )
    _validate(case, schema_path)
    review = {
        "record_type": "human_review_decision",
        "case_id": case["case_id"],
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "reviewer": reviewer,
        "source_prepared_case": str(Path(prepared_case_path).resolve()),
        "decisions": [
            {
                "assumption_id": item["assumption_id"],
                "decision": "accepted",
                "value": item.get("value"),
            }
            for item in case["assumption_manifest"] if item["assumption_id"] in found
        ],
        "result": "ready_for_s0",
    }
    _write_new(destination, case)
    _write_new(review_path, review)
    return {"status": "created", "case_path": str(destination), "review_path": str(review_path)}


def build_s0_step(
    confirmed_case_path: str | Path,
    workflow_root: str | Path,
    s0_schema_path: str | Path,
) -> dict[str, Any]:
    root = workflow_directory(confirmed_case_path, workflow_root)
    output_dir = root / "03_S0"
    record_path = output_dir / "S0_reported_record.json"
    if record_path.exists():
        return {"status": "reused", "record_path": str(record_path), "record": _load(record_path)}
    targets = [output_dir / "S0_Fcalc_59_reflections.csv", output_dir / "S0_reported_full_cell_P1.cif"]
    existing = [path for path in targets if path.exists()]
    if existing:
        raise FileExistsError("S0 目标文件部分存在，拒绝覆盖：" + ", ".join(str(path) for path in existing))
    record = build_s0_record(confirmed_case_path, output_dir)
    _validate(record, s0_schema_path)
    _write_new(record_path, record)
    return {"status": "created", "record_path": str(record_path), "record": record}


def prepare_dft_input_step(
    stage: str,
    confirmed_case_path: str | Path,
    parent_record_path: str | Path,
    workflow_root: str | Path,
    dft_baseline_path: str | Path | None = None,
) -> dict[str, Any]:
    root = workflow_directory(confirmed_case_path, workflow_root)
    definitions = {
        "S1": ("04_S1", "S1_input_manifest.json", build_s1_fixed_cell_qe),
        "S2a": ("05_S2a", "S2a_input_manifest.json", build_s2a_transverse_qe),
        "S2b": ("06_S2b", "S2b_input_manifest.json", build_s2b_full_lengths_qe),
    }
    if stage not in definitions:
        raise ValueError(f"不支持的 DFT 阶段：{stage}")
    folder, manifest_name, builder = definitions[stage]
    output_dir = root / folder
    manifest_path = output_dir / manifest_name
    if manifest_path.exists():
        return {"status": "reused", "manifest_path": str(manifest_path), "manifest": _load(manifest_path)}
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"{stage} 输出目录非空，拒绝覆盖：{output_dir}")
    manifest = (
        builder(confirmed_case_path, parent_record_path, output_dir, dft_baseline_path)
        if stage == "S1" and dft_baseline_path is not None
        else builder(confirmed_case_path, parent_record_path, output_dir)
    )
    return {"status": "created", "manifest_path": str(manifest_path), "manifest": manifest}


def workflow_inventory(case_path: str | Path, workflow_root: str | Path) -> dict[str, Any]:
    """返回 GUI 使用的准备链状态。"""

    source = Path(case_path).resolve()
    case = _load(source)
    root = workflow_directory(source, workflow_root)
    prepared = root / "01_crystallography" / "prepared_case.json"
    confirmed = root / "02_confirmation" / "confirmed_case.json"
    s0 = root / "03_S0" / "S0_reported_record.json"
    s1_manifest = root / "04_S1" / "S1_input_manifest.json"
    s2a_manifest = root / "05_S2a" / "S2a_input_manifest.json"
    s2b_manifest = root / "06_S2b" / "S2b_input_manifest.json"
    # 若当前导入文件本身已完成某一步，也把它作为有效输入。
    prep_info = case.get("crystallography_preparation") or {}
    current_prepared = bool(prep_info.get("automatic_steps_complete"))
    current_confirmed = current_prepared and case.get("route_decision", {}).get("status") == "ready_for_s0"
    effective_prepared = source if current_prepared else (prepared if prepared.exists() else None)
    effective_confirmed = source if current_confirmed else (confirmed if confirmed.exists() else None)
    return {
        "root": str(root),
        "source_case": str(source),
        "prepared_case": str(effective_prepared) if effective_prepared else None,
        "confirmed_case": str(effective_confirmed) if effective_confirmed else None,
        "s0_record": str(s0) if s0.exists() else None,
        "s1_manifest": str(s1_manifest) if s1_manifest.exists() else None,
        "s2a_manifest": str(s2a_manifest) if s2a_manifest.exists() else None,
        "s2b_manifest": str(s2b_manifest) if s2b_manifest.exists() else None,
        "steps": [
            {"code": "CRYST", "label": "晶体学准备", "complete": effective_prepared is not None},
            {"code": "CONFIRM", "label": "人工确认", "complete": effective_confirmed is not None},
            {"code": "S0", "label": "实验基线", "complete": s0.exists()},
        ],
    }
