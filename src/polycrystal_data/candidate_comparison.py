"""跨候选、跨 S0/S1/S2 阶段的证据汇总与显式结构选择。"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .candidate_stages import refresh_candidate_stage_queue


RY_TO_EV = 13.605693122994


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def _json_digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().upper()


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in value)


def _validate(payload: dict[str, Any], schema_path: str | Path) -> None:
    schema = _load(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        error = errors[0]
        location = "/" + "/".join(str(part) for part in error.absolute_path)
        raise ValueError(f"候选比较记录未通过Schema：{location} {error.message}")


def _formula_counts(formula: str) -> Counter[str]:
    parts = re.findall(r"([A-Z][a-z]?)([0-9.]*)", formula)
    if not parts or "".join(element + amount for element, amount in parts) != formula:
        raise ValueError(f"不能解析重复单元分子式：{formula}")
    return Counter({element: float(amount) if amount else 1.0 for element, amount in parts})


def _repeat_units_per_cell(case: dict[str, Any], composition: dict[str, int]) -> float:
    reported = (case.get("crystallography_preparation") or {}).get("repeat_units_per_cell")
    if reported is not None:
        return float(reported)
    formula = case["chemistry"]["repeat_graph"]["formula"]
    repeat = _formula_counts(formula)
    ratios = [composition[element] / amount for element, amount in repeat.items()]
    if not ratios or any(abs(value - ratios[0]) > 1e-8 for value in ratios):
        raise ValueError("候选晶胞组成不能换算为整数或一致的化学重复单元数。")
    if set(composition) != set(repeat):
        raise ValueError("候选晶胞包含重复单元分子式之外的元素。")
    return float(ratios[0])


def _stage_paths(entry: dict[str, Any]) -> dict[str, Path]:
    folder = Path(entry["stages"]["S0"]["record_path"]).parent.parent
    return {
        "S0": Path(entry["stages"]["S0"]["record_path"]),
        "S1": folder / "01_S1" / "S1_fixed_cell_record.json",
        "S2a": folder / "02_S2a" / "S2a_transverse_record.json",
        "S2b": folder / "03_S2b" / "S2b_full_lengths_record.json",
    }


def _cell_summary(stage: str, record: dict[str, Any], case: dict[str, Any]) -> dict[str, float]:
    if stage in {"S0", "S1"}:
        cell = case["representations"]["working"]["cell"]
    else:
        cell = record["structure_validation"]["final_cell"]
    return {
        "a_angstrom": float(cell["a_angstrom"]), "b_angstrom": float(cell["b_angstrom"]),
        "c_angstrom": float(cell["c_angstrom"]), "alpha_deg": float(cell["alpha_deg"]),
        "beta_deg": float(cell["beta_deg"]), "gamma_deg": float(cell["gamma_deg"]),
    }


def _stage_structure(stage: str, record: dict[str, Any]) -> Path:
    if stage == "S0":
        return Path(record["structure"]["cif_path"])
    return Path(record["structure_validation"]["cif"])


def _stage_row(
    stage: str, record: dict[str, Any], case: dict[str, Any], repeats: float,
    mismatch_name: str, s0_mismatch: float,
) -> dict[str, Any]:
    structure = _stage_structure(stage, record).resolve(strict=True)
    if stage == "S0":
        energy_total_ry = None
        energy_per_repeat_ev = float(record["fast_energy_baseline"]["energy_per_repeat_ev"])
        energy_model = str(record["fast_energy_baseline"]["model"])
        force = None
        mismatch = float(record["reflection_validation"]["selected_mismatch"])
        topology = record["structure_validation"]["periodic_topology_status"]
        warnings = [] if record["status"] == "complete" else list(record.get("limitations") or [])
    else:
        energy_total_ry = float(record["qe_run"]["final_energy_Ry"])
        energy_per_repeat_ev = energy_total_ry * RY_TO_EV / repeats
        energy_model = "Quantum ESPRESSO PBE-D3"
        force = float(record["qe_run"]["final_max_atom_force_Ry_per_Bohr"])
        mismatch = float(record["diffraction_validation"][mismatch_name])
        topology = record["structure_validation"]["periodic_bond_status"]
        warnings = list(record.get("warnings") or []) + list(record.get("advisories") or [])
        if record["status"] == "complete_with_warnings" and not warnings:
            warnings.append("阶段记录标记为 complete_with_warnings。")
    if mismatch - s0_mismatch > 0.01:
        warnings.append("该阶段衍射失配相对候选S0增加超过0.01。")
    return {
        "stage": stage, "status": record["status"], "record_path": str(Path(record["parents"]["S0_record"]["path"]).resolve()) if stage != "S0" else None,
        "result_record_path": None,
        "structure_path": str(structure), "structure_sha256": _sha256(structure),
        "cell": _cell_summary(stage, record, case),
        "energy_model": energy_model, "energy_total_ry": energy_total_ry,
        "energy_per_repeat_ev": energy_per_repeat_ev,
        "final_max_atom_force_ry_per_bohr": force,
        "diffraction_mismatch_name": mismatch_name, "diffraction_mismatch": mismatch,
        "delta_diffraction_from_s0": mismatch - s0_mismatch,
        "periodic_topology_status": topology, "warnings": warnings,
    }


def _pareto(rows: list[dict[str, Any]]) -> list[str]:
    retained = []
    for row in rows:
        dominated = any(
            other is not row
            and other["energy_per_repeat_ev"] <= row["energy_per_repeat_ev"]
            and other["diffraction_mismatch"] <= row["diffraction_mismatch"]
            and (
                other["energy_per_repeat_ev"] < row["energy_per_repeat_ev"]
                or other["diffraction_mismatch"] < row["diffraction_mismatch"]
            )
            for other in rows
        )
        if not dominated:
            retained.append(row["candidate_id"])
    return sorted(retained)


def build_candidate_stage_comparison(
    queue_path: str | Path,
    output_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    """汇总完整队列；DFT 能量只在同一阶段、同一模型中比较。"""

    queue_path = Path(queue_path).resolve(strict=True)
    queue = refresh_candidate_stage_queue(queue_path)
    incomplete = [
        f"{entry['candidate_id']}:{stage}={entry['stages'][stage]['status']}"
        for entry in queue["candidates"] for stage in ("S1", "S2a", "S2b")
        if entry["stages"][stage]["status"] not in {"complete", "complete_with_warnings"}
    ]
    if incomplete:
        raise ValueError("候选阶段尚未全部完成，不能生成最终比较：" + "；".join(incomplete[:8]))

    identity_records = []
    candidates = []
    for entry in sorted(queue["candidates"], key=lambda item: item["candidate_id"]):
        paths = _stage_paths(entry)
        missing = [str(path) for path in paths.values() if not path.is_file()]
        if missing:
            raise FileNotFoundError("缺少候选阶段记录：" + "，".join(missing))
        records = {stage: _load(path) for stage, path in paths.items()}
        case_path = Path(entry["candidate_case"]["path"]).resolve(strict=True)
        if _sha256(case_path) != entry["candidate_case"]["sha256"].upper():
            raise ValueError(f"候选case哈希发生变化：{entry['candidate_id']}")
        case = _load(case_path)
        repeats = _repeat_units_per_cell(case, records["S0"]["structure"]["composition"])
        mismatch_name = records["S0"]["reflection_validation"]["selected_mismatch_name"]
        s0_mismatch = float(records["S0"]["reflection_validation"]["selected_mismatch"])
        stage_rows = []
        for stage in ("S0", "S1", "S2a", "S2b"):
            row = _stage_row(stage, records[stage], case, repeats, mismatch_name, s0_mismatch)
            row["result_record_path"] = str(paths[stage].resolve())
            row["result_record_sha256"] = _sha256(paths[stage])
            stage_rows.append(row)
            identity_records.append([entry["candidate_id"], stage, _sha256(paths[stage])])
        candidates.append(
            {
                "candidate_id": entry["candidate_id"], "repeat_units_per_cell": repeats,
                "stages": stage_rows,
            }
        )

    by_stage: dict[str, list[dict[str, Any]]] = {}
    pareto: dict[str, list[str]] = {}
    for stage in ("S1", "S2a", "S2b"):
        rows = []
        for candidate in candidates:
            row = next(item for item in candidate["stages"] if item["stage"] == stage)
            rows.append({"candidate_id": candidate["candidate_id"], **row})
        minimum = min(row["energy_per_repeat_ev"] for row in rows)
        for row in rows:
            row["relative_energy_mev_per_repeat"] = 1000.0 * (row["energy_per_repeat_ev"] - minimum)
        for rank, row in enumerate(sorted(rows, key=lambda item: item["energy_per_repeat_ev"]), start=1):
            row["energy_rank"] = rank
        for rank, row in enumerate(sorted(rows, key=lambda item: item["diffraction_mismatch"]), start=1):
            row["diffraction_rank"] = rank
        pareto[stage] = _pareto(rows)
        by_stage[stage] = rows

    identity = {"queue_sha256": _sha256(queue_path), "records": identity_records}
    comparison_id = "candidate_comparison_" + _json_digest(identity)[:16].lower()
    output_dir = Path(output_root).resolve() / _safe(queue["case_id"]) / comparison_id
    record_path = output_dir / "candidate_stage_comparison.json"
    csv_path = output_dir / "candidate_stage_comparison.csv"
    if record_path.exists():
        return {"status": "reused", "path": str(record_path), "comparison": _load(record_path)}
    output_dir.mkdir(parents=True, exist_ok=True)
    with csv_path.open("x", encoding="utf-8-sig", newline="") as stream:
        fields = [
            "candidate_id", "stage", "energy_model", "energy_per_repeat_ev",
            "relative_energy_mev_per_repeat", "diffraction_mismatch", "delta_diffraction_from_s0",
            "a_angstrom", "b_angstrom", "c_angstrom", "status", "warning_count",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for candidate in candidates:
            for row in candidate["stages"]:
                ranking = next(
                    (item for item in by_stage.get(row["stage"], []) if item["candidate_id"] == candidate["candidate_id"]),
                    {},
                )
                writer.writerow(
                    {
                        "candidate_id": candidate["candidate_id"], "stage": row["stage"],
                        "energy_model": row["energy_model"], "energy_per_repeat_ev": row["energy_per_repeat_ev"],
                        "relative_energy_mev_per_repeat": ranking.get("relative_energy_mev_per_repeat"),
                        "diffraction_mismatch": row["diffraction_mismatch"],
                        "delta_diffraction_from_s0": row["delta_diffraction_from_s0"],
                        "a_angstrom": row["cell"]["a_angstrom"], "b_angstrom": row["cell"]["b_angstrom"],
                        "c_angstrom": row["cell"]["c_angstrom"], "status": row["status"],
                        "warning_count": len(row["warnings"]),
                    }
                )
    comparison = {
        "schema_id": "urn:masters:schema:candidate-stage-comparison:1.0.0",
        "schema_version": "1.0.0", "comparison_id": comparison_id,
        "case_id": queue["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "complete", "queue": {"path": str(queue_path), "sha256": _sha256(queue_path)},
        "candidate_count": len(candidates), "candidates": candidates,
        "stage_rankings": {
            stage: {
                "energy_model": "Quantum ESPRESSO PBE-D3",
                "pareto_candidates": pareto[stage],
                "energy_order": [row["candidate_id"] for row in sorted(by_stage[stage], key=lambda item: item["energy_rank"])],
                "diffraction_order": [row["candidate_id"] for row in sorted(by_stage[stage], key=lambda item: item["diffraction_rank"])],
            }
            for stage in ("S1", "S2a", "S2b")
        },
        "recommendations": {
            "experimental_anchored_stage": "S1",
            "experimental_anchored_candidates": pareto["S1"],
            "experimental_anchored_unique": pareto["S1"][0] if len(pareto["S1"]) == 1 else None,
            "zero_pressure_stage": "S2b",
            "zero_pressure_candidates": pareto["S2b"],
            "zero_pressure_unique": pareto["S2b"][0] if len(pareto["S2b"]) == 1 else None,
            "human_choice_required": len(pareto["S1"]) != 1 or len(pareto["S2b"]) != 1,
        },
        "artifacts": {"summary_csv": str(csv_path), "summary_csv_sha256": _sha256(csv_path)},
        "interpretation_rules": [
            "AIREBO S0能量不与DFT能量进行绝对数值排序。",
            "DFT能量只在同一阶段、同一组成和同一设置的候选之间比较，并换算为每化学重复单元。",
            "能量与衍射是两个独立目标；Pareto关系不使用固定权重总分。",
            "S1用于实验晶胞锚定的性质；S2b用于理想零压晶体性质。",
            "若Pareto集合不唯一，程序要求用户按性质用途显式选择并记录理由。",
        ],
    }
    _validate(comparison, schema_path)
    record_path.write_text(json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "created", "path": str(record_path), "comparison": comparison}


def discover_candidate_comparisons(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    root = Path(output_root) / _safe(case_id)
    if not root.exists():
        return []
    result = []
    for path in root.glob("*/candidate_stage_comparison.json"):
        try:
            comparison = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        result.append({"path": str(path.resolve()), "comparison": comparison, "mtime": path.stat().st_mtime})
    return sorted(result, key=lambda item: item["mtime"], reverse=True)


def record_candidate_structure_choice(
    comparison_path: str | Path,
    purpose: str,
    candidate_id: str,
    rationale: str,
    output_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    """把面向具体性质用途的人工选择冻结为可追溯记录。"""

    comparison_path = Path(comparison_path).resolve(strict=True)
    comparison = _load(comparison_path)
    definitions = {
        "experimental_anchored_properties": ("S1", "experimental_anchored_candidates"),
        "zero_pressure_properties": ("S2b", "zero_pressure_candidates"),
    }
    if purpose not in definitions:
        raise ValueError("用途必须是实验晶胞锚定性质或理想零压性质。")
    stage, recommendation_key = definitions[purpose]
    allowed = comparison["recommendations"][recommendation_key]
    if candidate_id not in allowed:
        raise ValueError("所选候选不在该用途的 Pareto 推荐集合中。")
    if not rationale.strip():
        raise ValueError("必须填写选择理由，不能只保存候选编号。")
    candidate = next(item for item in comparison["candidates"] if item["candidate_id"] == candidate_id)
    stage_row = next(item for item in candidate["stages"] if item["stage"] == stage)
    structure_path = Path(stage_row["structure_path"]).resolve(strict=True)
    identity = {
        "comparison_sha256": _sha256(comparison_path), "purpose": purpose,
        "candidate_id": candidate_id, "stage": stage, "rationale": rationale.strip(),
        "structure_sha256": _sha256(structure_path),
    }
    decision_id = "structure_choice_" + _json_digest(identity)[:16].lower()
    destination = (
        Path(output_root).resolve() / _safe(comparison["case_id"])
        / comparison["comparison_id"] / f"{decision_id}.json"
    )
    if destination.exists():
        return {"status": "reused", "path": str(destination), "decision": _load(destination)}
    decision = {
        "schema_id": "urn:masters:schema:structure-choice:1.0.0",
        "schema_version": "1.0.0", "decision_id": decision_id,
        "case_id": comparison["case_id"], "created_at": datetime.now(timezone.utc).isoformat(),
        "purpose": purpose, "selected_candidate_id": candidate_id, "selected_stage": stage,
        "rationale": rationale.strip(), "selection_scope": "pareto_recommended_candidates",
        "parent_comparison": {"path": str(comparison_path), "sha256": _sha256(comparison_path)},
        "selected_stage_record": {
            "path": stage_row["result_record_path"], "sha256": stage_row["result_record_sha256"],
        },
        "selected_structure": {"path": str(structure_path), "sha256": _sha256(structure_path)},
        "metrics_at_selection": {
            "energy_per_repeat_ev": stage_row["energy_per_repeat_ev"],
            "diffraction_mismatch_name": stage_row["diffraction_mismatch_name"],
            "diffraction_mismatch": stage_row["diffraction_mismatch"],
            "warning_count": len(stage_row["warnings"]),
        },
        "interpretation": (
            "固定实验晶胞、优化原子位置的S1结构，用于实验条件附近的性质计算。"
            if stage == "S1" else
            "零压下放松三个正交晶胞长度和原子位置的S2b结构，用于理想零压晶体性质计算。"
        ),
    }
    _validate(decision, schema_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "created", "path": str(destination), "decision": decision}


def record_known_structure_choice(
    comparison_path: str | Path,
    purpose: str,
    stage_record_path: str | Path,
    rationale: str,
    output_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    """记录已知坐标路线中面向具体性质用途的阶段选择。"""

    comparison_path = Path(comparison_path).resolve(strict=True)
    stage_record_path = Path(stage_record_path).resolve(strict=True)
    comparison = _load(comparison_path)
    record = _load(stage_record_path)
    definitions = {
        "experimental_anchored_properties": ("S1", "S1_fixed_cell"),
        "zero_pressure_properties": ("S2b", "S2b_full_lengths_relax"),
    }
    if purpose not in definitions:
        raise ValueError("用途必须是实验晶胞锚定性质或理想零压性质。")
    selected_stage, expected_record_stage = definitions[purpose]
    if record.get("stage") != expected_record_stage:
        raise ValueError(f"该用途必须选择 {selected_stage} 阶段记录。")
    if record.get("status") not in {"complete", "complete_with_warnings"}:
        raise ValueError(f"{selected_stage} 尚未完成，不能记录为性质计算结构。")
    if not rationale.strip():
        raise ValueError("必须填写选择理由。")
    if comparison.get("record_type") != "polycryst_stage_comparison":
        raise ValueError("父记录不是已知结构的四阶段比较记录。")
    stage_row = next((row for row in comparison.get("stages", []) if row.get("stage") == selected_stage), None)
    if stage_row is None:
        raise ValueError(f"四阶段比较记录中缺少 {selected_stage}。")

    case_ref = (record.get("parents") or {}).get("confirmed_case") or {}
    case_path = Path(case_ref.get("path", "")).resolve(strict=True)
    if case_ref.get("sha256") and _sha256(case_path) != str(case_ref["sha256"]).upper():
        raise ValueError("阶段记录引用的标准JSON已经改变。")
    case = _load(case_path)
    case_id = str(comparison["case_id"])
    if str(case.get("case_id")) != case_id:
        raise ValueError("阶段记录与四阶段比较不属于同一个任务。")

    structure_path = Path(record["structure_validation"]["cif"]).resolve(strict=True)
    composition = Counter(
        str(atom["element"])
        for atom in case["representations"]["working"]["atoms"]
    )
    repeats = _repeat_units_per_cell(case, dict(composition))
    energy_per_repeat_ev = float(record["qe_run"]["final_energy_Ry"]) * RY_TO_EV / repeats
    mismatch_name = "R1_vs_Fobs_all_rows"
    mismatch = float(record["diffraction_validation"][mismatch_name])
    warnings = list(record.get("warnings") or []) + list(record.get("advisories") or [])

    identity = {
        "comparison_sha256": _sha256(comparison_path),
        "purpose": purpose,
        "stage": selected_stage,
        "stage_record_sha256": _sha256(stage_record_path),
        "rationale": rationale.strip(),
        "structure_sha256": _sha256(structure_path),
    }
    decision_id = "structure_choice_" + _json_digest(identity)[:16].lower()
    comparison_key = _json_digest({"path": str(comparison_path), "sha256": _sha256(comparison_path)})[:16].lower()
    destination = Path(output_root).resolve() / _safe(case_id) / comparison_key / f"{decision_id}.json"
    if destination.exists():
        return {"status": "reused", "path": str(destination), "decision": _load(destination)}
    decision = {
        "schema_id": "urn:masters:schema:structure-choice:1.0.0",
        "schema_version": "1.0.0",
        "decision_id": decision_id,
        "case_id": case_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "purpose": purpose,
        "selected_candidate_id": case_id,
        "selected_stage": selected_stage,
        "rationale": rationale.strip(),
        "selection_scope": "known_structure_stage_chain",
        "parent_comparison": {"path": str(comparison_path), "sha256": _sha256(comparison_path)},
        "selected_stage_record": {"path": str(stage_record_path), "sha256": _sha256(stage_record_path)},
        "selected_structure": {"path": str(structure_path), "sha256": _sha256(structure_path)},
        "metrics_at_selection": {
            "energy_per_repeat_ev": energy_per_repeat_ev,
            "diffraction_mismatch_name": mismatch_name,
            "diffraction_mismatch": mismatch,
            "warning_count": len(warnings),
        },
        "interpretation": (
            "固定实验晶胞、优化原子位置的S1结构，用于实验条件附近的性质计算。"
            if selected_stage == "S1" else
            "零压下放松三个正交晶胞长度和原子位置的S2b结构，用于理想零压晶体性质计算。"
        ),
    }
    _validate(decision, schema_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "created", "path": str(destination), "decision": decision}
