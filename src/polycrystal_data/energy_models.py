"""有机聚合物快速能量模型与最终 DFT 工具的适用性判定。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


TOOL_REGISTRY_VERSION = "masters-organic-energy-tools/1.0.0"
COMMON_ORGANIC_ELEMENTS = {"H", "C", "N", "O", "F", "P", "S", "Cl", "Br", "I", "B", "Si"}

OFFICIAL_SOURCES = {
    "lammps_airebo": "https://docs.lammps.org/stable/pair_airebo.html",
    "xtb_gfnff": "https://xtb-docs.readthedocs.io/en/latest/gfnff.html",
    "openff_topology": "https://docs.openforcefield.org/projects/toolkit/en/0.15.2/api/generated/openff.toolkit.topology.Topology.html",
    "openff_interchange": "https://docs.openforcefield.org/projects/interchange/en/stable/using/collections.html",
    "qe_pw": "https://www.quantum-espresso.org/Doc/INPUT_PW.html",
}


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def _graph(payload: dict[str, Any]) -> dict[str, Any]:
    chemistry = payload.get("chemistry") or {}
    graph = chemistry.get("repeat_graph")
    if graph:
        return graph
    graph = payload.get("repeat_graph")
    if graph:
        return graph
    raise ValueError("输入缺少可审核的重复单元化学图，不能推荐能量模型。")


def _profile(payload: dict[str, Any]) -> dict[str, Any]:
    graph = _graph(payload)
    atoms = graph.get("atoms") or []
    bonds = graph.get("bonds") or []
    elements = sorted({str(atom.get("element")) for atom in atoms})
    formal_charge = sum(int(atom.get("formal_charge", 0)) for atom in atoms)
    net_charge = int(graph.get("net_charge", formal_charge))
    aromatic = any(bool(bond.get("aromatic")) for bond in bonds)
    multiple = any(float(bond.get("order", 1.0)) > 1.0 for bond in bonds)
    unknown_elements = sorted(set(elements) - COMMON_ORGANIC_ELEMENTS)
    return {
        "formula": str(graph.get("formula", "unknown")), "elements": elements,
        "net_charge_per_repeat": net_charge, "aromatic_bonds_present": aromatic,
        "multiple_bonds_present": multiple,
        "conjugation_sensitive": aromatic or multiple,
        "hydrocarbon_only": bool(elements) and set(elements) <= {"C", "H"},
        "common_organic_elements_only": not unknown_elements,
        "elements_outside_common_organic_scope": unknown_elements,
        "topology_review_status": str(graph.get("review_status", "unknown")),
        "connection_port_count": len(graph.get("connection_ports") or []),
    }


def _tool(
    code: str, label: str, role: str, status: str, reason: str,
    *, requirements: list[str], warnings: list[str], source_keys: list[str],
) -> dict[str, Any]:
    return {
        "code": code, "label": label, "role": role, "status": status, "reason": reason,
        "requirements": requirements, "warnings": warnings,
        "official_sources": [OFFICIAL_SOURCES[key] for key in source_keys],
    }


def build_energy_model_assessment(input_path: str | Path) -> dict[str, Any]:
    """按化学适用范围给出工具清单；不使用固定数值评分。"""

    source = Path(input_path).resolve(strict=True)
    payload = _load(source)
    profile = _profile(payload)
    elements = set(profile["elements"])
    charged = profile["net_charge_per_repeat"] != 0
    topology_verified = profile["topology_review_status"] in {"human_verified", "accepted", "valid"}

    if profile["hydrocarbon_only"] and not charged:
        airebo_status = "recommended"
        airebo_reason = "重复单元只含C/H且净电荷为0；AIREBO具有C/H参数，可用于烃类候选的快速固定晶胞松弛。"
    else:
        airebo_status = "incompatible"
        airebo_reason = "AIREBO官方参数只覆盖C/H；含其他元素或带电重复单元不能使用当前CH.airebo模型。"
    tools = [
        _tool(
            "lammps_airebo", "LAMMPS + AIREBO", "fast_prescreen", airebo_status, airebo_reason,
            requirements=["仅C/H元素", "净电荷为0", "周期连接已核对", "LAMMPS MANYBODY包和CH.airebo文件"],
            warnings=["属于经验反应力场；必须用小批量DFT结果验证候选能量排序。"],
            source_keys=["lammps_airebo"],
        )
    ]

    if profile["common_organic_elements_only"]:
        gfn_status = "alternative" if airebo_status == "recommended" else "recommended_after_setup"
        gfn_reason = (
            "GFN-FF支持周期边界和三维晶胞优化；mcGFN-FF面向分子晶体，可作为一般有机聚合物候选的低成本模型。"
        )
    else:
        gfn_status = "coverage_check_required"
        gfn_reason = "存在常见有机元素集合之外的元素，必须在实际xtb版本中验证参数覆盖，不能自动放行。"
    tools.append(
        _tool(
            "xtb_mcgfnff", "xTB + mcGFN-FF/GFN-FF", "fast_prescreen", gfn_status, gfn_reason,
            requirements=["安装支持周期GFN-FF的xtb", "明确总电荷", "周期连接/拓扑正确", "先固定晶胞测试收敛"],
            warnings=[
                "周期GFN-FF势能面可能粗糙并出现收敛困难。",
                "芳香、共轭、强氢键或卤键体系必须用DFT抽样校验结构和相对能量。",
            ],
            source_keys=["xtb_gfnff"],
        )
    )
    tools.append(
        _tool(
            "openff_interchange", "OpenFF Sage + Interchange", "parameterized_force_field",
            "manual_parameterization_required",
            "可为有机分子分配键、角、二面角、范德华和静电参数，但任意无限合成聚合物不能仅凭名称自动参数化。",
            requirements=["显式键级、形式电荷和立体化学", "为周期聚合连接建立可复核映射", "确认每个参数均成功匹配"],
            warnings=["OpenFF文档中的直接聚合物读取主要针对标准蛋白；合成聚合物需要显式模板和额外验证。"],
            source_keys=["openff_topology", "openff_interchange"],
        )
    )
    tools.append(
        _tool(
            "custom_classical_force_field", "GAFF2 / PCFF / COMPASS 等已参数化力场", "parameterized_force_field",
            "manual_parameterization_required",
            "只有在课题组已有完整参数、原子类型和电荷来源时才可作为候选筛选工具。",
            requirements=["完整原子类型", "键角与二面角参数", "原子电荷", "周期聚合键", "许可证与版本记录"],
            warnings=["不同力场的绝对能量不能混排；缺参数时不得用相似原子类型静默代替。"],
            source_keys=[],
        )
    )
    pseudo_elements = sorted(elements)
    tools.append(
        _tool(
            "qe_pbe_d3", "Quantum ESPRESSO + PBE-D3", "final_dft", "required_after_calibration",
            "作为所有保留候选的S1/S2正式能量与力模型；色散修正用于描述聚合物链间非共价作用。",
            requirements=[
                "每种元素的同一泛函赝势及SHA-256", "截断能收敛测试", "k点收敛测试",
                "SCF预检", "同一批候选使用完全一致的DFT设置",
            ],
            warnings=[
                "聚乙烯70/560 Ry和2×3×6参数不能自动套用到含新元素或明显不同晶胞的聚合物。",
                "带电重复单元需先定义电中性晶胞、对离子或补偿方案。",
            ],
            source_keys=["qe_pw"],
        )
    )

    blockers = []
    if not topology_verified:
        blockers.append("重复单元定义尚未human_verified/accepted；正式计算前需要人工核对连接位点和周期键。")
    if profile["connection_port_count"] < 2:
        blockers.append("连接端口少于2个，不能建立线性无限周期链。")
    if charged:
        blockers.append("重复单元带净电荷；必须先明确电中性晶胞或对离子模型。")
    if profile["elements_outside_common_organic_scope"]:
        blockers.append("存在超出第一版常见有机元素范围的元素：" + ", ".join(profile["elements_outside_common_organic_scope"]))
    if profile["conjugation_sensitive"]:
        model_warning = "检测到芳香键或多重键；链构象和π堆积对能量模型敏感，快速模型必须与DFT子集交叉验证。"
    else:
        model_warning = "未检测到芳香/多重键，但仍需验证快速模型是否保持正确晶体堆积与能量排序。"

    preferred_fast = "lammps_airebo" if airebo_status == "recommended" else "xtb_mcgfnff"
    return {
        "schema_id": "urn:masters:schema:energy-model-assessment:1.0.0",
        "schema_version": "1.0.0", "assessment_id": "energy_assessment_" + _sha256(source)[:16].lower(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "registry_version": TOOL_REGISTRY_VERSION,
        "source": {"path": str(source), "sha256": _sha256(source)},
        "chemical_profile": profile, "tools": tools,
        "recommendation": {
            "preferred_fast_model": preferred_fast,
            "required_final_model": "qe_pbe_d3",
            "selection_method": "rule_based_applicability; no fixed weighted score",
            "reason": next(item["reason"] for item in tools if item["code"] == preferred_fast),
        },
        "blocking_conditions": blockers,
        "validation_plan": [
            "从候选中选择低能、好衍射和不同结构族的代表子集。",
            "用同一PBE-D3设置计算代表子集的单点能或S1结果。",
            "比较快速模型与DFT的能量排序、结构保持情况和异常键变化。",
            "若排序或结构明显不一致，快速模型只能用于几何预处理，不能用于淘汰候选。",
        ],
        "warnings": [model_warning],
    }


def validate_energy_model_assessment(payload: dict[str, Any], schema_path: str | Path) -> list[str]:
    schema = _load(schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload),
        key=lambda error: list(error.absolute_path),
    )
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def save_energy_model_assessment(
    input_path: str | Path, output_root: str | Path, schema_path: str | Path,
) -> dict[str, Any]:
    assessment = build_energy_model_assessment(input_path)
    errors = validate_energy_model_assessment(assessment, schema_path)
    if errors:
        raise ValueError("能量模型评估未通过Schema：\n" + "\n".join(errors[:8]))
    safe_id = "".join(char if char.isalnum() or char in "-_" else "_" for char in assessment["assessment_id"])
    destination = Path(output_root).resolve() / safe_id / "energy_model_assessment.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(assessment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(destination), "assessment": _load(destination)}


def save_energy_model_decision(
    input_path: str | Path,
    selected_fast_model: str,
    rationale: str,
    output_root: str | Path,
    assessment_schema_path: str | Path,
    decision_schema_path: str | Path,
) -> dict[str, Any]:
    """记录用户确认或修改后的模型选择；阻断条件不会因确认而消失。"""

    if not rationale.strip():
        raise ValueError("必须填写能量模型选择理由。")
    saved = save_energy_model_assessment(input_path, output_root, assessment_schema_path)
    assessment = saved["assessment"]
    tool = next((item for item in assessment["tools"] if item["code"] == selected_fast_model), None)
    if tool is None or tool["role"] != "fast_prescreen":
        raise ValueError("所选工具不是登记过的快速候选能量模型。")
    if tool["status"] in {"incompatible", "coverage_check_required"}:
        raise ValueError("所选快速模型与当前化学组成不兼容或尚未通过元素覆盖检查。")
    identity = {
        "assessment_sha256": _sha256(saved["path"]), "selected_fast_model": selected_fast_model,
        "rationale": rationale.strip(),
    }
    digest = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest().upper()
    decision = {
        "schema_id": "urn:masters:schema:energy-model-decision:1.0.0",
        "schema_version": "1.0.0", "decision_id": "energy_model_decision_" + digest[:16].lower(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "blocked" if assessment["blocking_conditions"] else "confirmed",
        "parent_assessment": {"path": saved["path"], "sha256": _sha256(saved["path"])},
        "selected_fast_model": selected_fast_model,
        "selected_fast_model_status": tool["status"],
        "selected_final_model": "qe_pbe_d3", "rationale": rationale.strip(),
        "unresolved_blocking_conditions": assessment["blocking_conditions"],
        "required_validation_plan": assessment["validation_plan"],
        "confirmation_effect": "记录工具选择；不代表参数化、运行环境或DFT交叉验证已经通过。",
    }
    schema = _load(decision_schema_path)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(decision),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        raise ValueError("能量模型决定未通过Schema：" + errors[0].message)
    destination = Path(saved["path"]).parent / f"{decision['decision_id']}.json"
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(destination), "decision": _load(destination), "assessment": assessment}

