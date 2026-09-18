"""候选搜索的路线判定、标准计划与不可覆盖保存。"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


ALGORITHMS: dict[str, dict[str, str]] = {
    "none": {"label": "不搜索", "purpose": "已有可信结构时直接进入验证与局部优化。"},
    "systematic_enumeration": {"label": "系统枚举", "purpose": "离散变量很少时逐一列出全部组合，结果最容易解释。"},
    "random_sampling": {"label": "随机/准随机采样", "purpose": "低成本覆盖连续放置变量，适合作为基线或初始种群。"},
    "evolutionary": {"label": "进化算法", "purpose": "在较大的构象与堆积空间中持续产生、筛选和重组候选。"},
    "hybrid_evolutionary": {"label": "枚举 + 进化算法", "purpose": "先枚举少量化学离散状态，再用进化算法搜索链堆积。"},
}


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("搜索计划或 case-input 顶层必须是 JSON 对象。")
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _route_profile(case: dict[str, Any], mode: str) -> tuple[str, str, str, str]:
    source_route = str((case.get("route_decision") or {}).get("route", "needs_human_review"))
    if mode == "blind_benchmark":
        allowed = bool((case.get("route_decision") or {}).get("blind_search_allowed_as_separate_task"))
        if not allowed:
            return source_route, "blocked", "none", "当前记录不允许建立独立盲测任务。"
        return source_route, "blind_benchmark", "evolutionary", "隐藏来源坐标，独立检验搜索算法能否恢复实验相。"
    mapping = {
        "known_full_structure": ("skip", "none", "已有完整可信坐标，正常解析不需要全局搜索。"),
        "known_asymmetric_unit": ("skip", "none", "已有可信 ASU 坐标；应先对称展开并进入 S0/S1/S2。"),
        "hydrogen_completion": ("local_sampling", "systematic_enumeration", "只缺氢时枚举有限的合理氢取向，不进行晶体全局搜索。"),
        "heavy_atom_reconstruction": ("constrained_reconstruction", "hybrid_evolutionary", "缺失重原子，需要在化学连接和实验晶体学约束下重建。"),
        "constrained_search": ("constrained_reconstruction", "hybrid_evolutionary", "现有信息可显著缩小搜索空间，采用受约束候选搜索。"),
        "global_search": ("global_search", "evolutionary", "没有可用坐标，需要从周期链与堆积变量生成候选。"),
        "fractional_occupancy_ordering": ("constrained_reconstruction", "systematic_enumeration", "分数占位需要建立有限的有序构型候选。"),
        "needs_human_review": ("blocked", "none", "关键输入仍需人工确认，暂不能建立可执行搜索计划。"),
        "out_of_v1_scope": ("blocked", "none", "当前任务超出第一版程序范围。"),
    }
    search_class, algorithm, reason = mapping.get(source_route, ("blocked", "none", "无法识别处理路线。"))
    return source_route, search_class, algorithm, reason


def build_search_plan(
    case_path: str | Path,
    *,
    mode: str = "normal",
    algorithm: str | None = None,
    population_size: int = 24,
    minimum_candidates: int = 96,
    maximum_candidates: int = 500,
    stall_generations: int = 10,
    maximum_wall_hours: float | None = None,
    random_seed: int = 20260917,
) -> dict[str, Any]:
    source = Path(case_path).resolve(strict=True)
    case = _load(source)
    if mode not in {"normal", "blind_benchmark"}:
        raise ValueError("搜索模式只能是 normal 或 blind_benchmark。")
    source_route, search_class, recommended_algorithm, reason = _route_profile(case, mode)
    chosen = algorithm or recommended_algorithm
    if chosen not in ALGORITHMS:
        raise ValueError(f"不支持的搜索算法：{chosen}")
    if search_class in {"skip", "blocked"}:
        chosen = "none"
    if maximum_candidates < minimum_candidates:
        raise ValueError("最大候选数不能小于最低候选数。")
    if chosen in {"evolutionary", "hybrid_evolutionary"} and population_size < 4:
        raise ValueError("进化算法的种群规模至少为 4。")

    source_rep = (case.get("representations") or {}).get("source") or {}
    has_cell = bool(source_rep.get("cell"))
    source_symmetry = ((case.get("symmetry_resolution") or {}).get("source_identity") or {}).get("hm_symbol")
    coordinate_policy = {
        "skip": "use_available",
        "local_sampling": "repair_partial",
        "constrained_reconstruction": "repair_partial",
        "global_search": "build_from_repeat_unit",
        "blind_benchmark": "hidden_for_blind_benchmark",
        "blocked": "not_applicable",
    }[search_class]
    variables = {
        "skip": [],
        "local_sampling": ["missing_atom_positions", "rotatable_hydrogen_orientations"],
        "constrained_reconstruction": ["allowed_chain_conformations", "chain_center", "chain_rotation", "axial_shift", "discrete_ordering"],
        "global_search": ["allowed_chain_conformations", "chain_center", "chain_rotation", "axial_shift", "packing_arrangement", "candidate_space_group"],
        "blind_benchmark": ["chain_center", "chain_rotation", "axial_shift", "packing_arrangement"],
        "blocked": [],
    }[search_class]
    diffraction_kinds = sorted({
        str(item.get("kind")) for item in case.get("diffraction_inputs") or []
        if item.get("usage") != "source_only"
    })
    elements = {str(atom.get("element")) for atom in ((case.get("chemistry") or {}).get("repeat_graph") or {}).get("atoms", [])}
    hydrocarbon_only = bool(elements) and elements <= {"C", "H"}
    evaluation = [
        {"stage": "geometry_filter", "purpose": "剔除原子重叠、断链和明显不合理密度。", "tool_options": ["MASTERS internal checks", "ASE"], "required": True},
        {
            "stage": "fast_energy_prescreen",
            "purpose": "低成本局部优化和能量初筛；结果不能冒充正式 DFT。",
            "tool_options": (["LAMMPS + AIREBO (仅C/H烃类)", "dispersion-aware ML potential"] if hydrocarbon_only else ["OpenMM/ASE compatible organic force field", "dispersion-aware ML potential"]),
            "required": search_class not in {"skip", "blocked"},
        },
        {"stage": "diffraction_evaluation", "purpose": "分别报告 Fobs/PXRD 匹配，不写入固定权重总分。", "tool_options": ["MASTERS Fcalc", "pymatgen XRDCalculator", "GSAS-II"], "required": bool(diffraction_kinds)},
        {"stage": "final_DFT", "purpose": "对初筛保留候选执行色散修正 DFT 的 S1/S2。", "tool_options": ["Quantum ESPRESSO + D3", "CASTEP", "VASP"], "required": search_class not in {"skip", "blocked"}},
    ]
    status = "not_required" if search_class == "skip" else ("blocked" if search_class == "blocked" else "configured")
    plan_id = f"search_{case.get('case_id', 'case')}_{mode}_{chosen}"
    return {
        "schema_id": "urn:masters:schema:search-plan:1.0.0",
        "schema_version": "1.0.0",
        "plan_id": plan_id,
        "case_id": str(case.get("case_id", "unknown_case")),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "status": status,
        "route": {"source_route": source_route, "search_class": search_class, "reason": reason},
        "algorithm": {
            "code": chosen,
            "label": ALGORITHMS[chosen]["label"],
            "purpose": ALGORITHMS[chosen]["purpose"],
            "alternatives": [code for code in ALGORITHMS if code not in {chosen, "none"}],
        },
        "search_space": {
            "cell_policy": "fixed_experimental" if has_cell and search_class not in {"blocked", "skip"} else "not_applicable",
            "symmetry_policy": "reported_space_group" if source_symmetry and search_class not in {"blocked", "skip"} else ("candidate_space_groups" if search_class == "global_search" else "not_applicable"),
            "coordinate_policy": coordinate_policy,
            "variables": variables,
        },
        "constraints": {
            "polymer_connectivity": "hard_constraint_from_repeat_graph",
            "chain_periodicity": "hard_constraint_from_chemistry.periodicity",
            "experimental_cell": "fixed_initial_search_cell" if has_cell else "not_available",
            "space_group": str(source_symmetry or "not_reported"),
            "diffraction_inputs": diffraction_kinds,
        },
        "evaluation_pipeline": evaluation,
        "selection_policy": {
            "method": "hard_filters_then_pareto",
            "hard_filters": ["valid_periodic_connectivity", "no_severe_atomic_overlap", "cell_and_symmetry_constraints"],
            "reported_metrics": ["energy_per_repeat", "diffraction_mismatch", "density", "structural_family"],
            "fixed_weight_score": False,
        },
        "limits": {
            "population_size": int(population_size), "minimum_candidates": int(minimum_candidates),
            "maximum_candidates": int(maximum_candidates), "stall_generations": int(stall_generations),
            "maximum_wall_hours": maximum_wall_hours,
        },
        "reproducibility": {"random_seed": int(random_seed), "checkpoint_required": True, "candidate_lineage_required": True},
        "source_case": {"path": str(source), "sha256": _sha256(source)},
    }


def validate_search_plan(plan: dict[str, Any], schema_path: str | Path) -> list[str]:
    schema = _load(schema_path)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(plan), key=lambda item: list(item.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def save_search_plan(plan: dict[str, Any], output_root: str | Path, schema_path: str | Path) -> dict[str, Any]:
    errors = validate_search_plan(plan, schema_path)
    if errors:
        raise ValueError("搜索计划未通过 Schema：\n" + "\n".join(errors[:8]))
    identity_payload = deepcopy(plan)
    identity_payload.pop("created_at", None)
    canonical = json.dumps(identity_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in plan["case_id"])
    destination = Path(output_root).resolve() / safe_case / f"{plan['mode']}_{plan['algorithm']['code']}_{digest[:12]}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    stored_plan = _load(destination)
    return {"path": str(destination), "sha256": digest, "created": created, "plan": stored_plan}


def discover_search_plans(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    result = []
    if not folder.exists():
        return result
    for path in sorted(folder.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            plan = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if plan.get("schema_id") == "urn:masters:schema:search-plan:1.0.0":
            result.append({"path": str(path.resolve()), "plan": plan})
    return result
