"""图形界面使用的只读数据装配层。

界面不直接猜测科学结论。本模块把标准 case-input、JSON Schema 和阶段比较
记录整理成稳定的视图模型，使同一套判定也能被自动化测试复核。
"""

from __future__ import annotations

import json
import hashlib
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


STAGE_LABELS = {
    "S0": "实验结构基线",
    "S1": "固定晶胞原子优化",
    "S2a": "固定链周期晶胞优化",
    "S2b": "零压晶胞优化",
}

ROUTE_LABELS = {
    "known_full_cell": "完整晶胞坐标路线",
    "known_asymmetric_unit": "不对称单元（ASU）展开路线",
    "hydrogen_completion": "补氢后局部精修路线",
    "heavy_atom_reconstruction": "缺失重原子重建路线",
    "constrained_search": "受约束候选搜索路线",
    "global_search": "全局结构搜索路线",
}

CRYSTAL_SYSTEM_LABELS = {
    "triclinic": "三斜晶系", "monoclinic": "单斜晶系", "orthorhombic": "正交晶系",
    "tetragonal": "四方晶系", "trigonal": "三方晶系", "hexagonal": "六方晶系",
    "cubic": "立方晶系",
}

POLYMER_DISPLAY_NAMES = {
    "polyethylene": "聚乙烯", "polypropylene": "聚丙烯", "polystyrene": "聚苯乙烯",
}


def _display_identity(payload: dict[str, Any], source_cell: dict[str, Any]) -> dict[str, str]:
    chemistry = payload.get("chemistry") or {}
    raw_polymer = str(chemistry.get("name") or chemistry.get("polymer_id") or "未命名聚合物")
    polymer = POLYMER_DISPLAY_NAMES.get(raw_polymer.casefold(), raw_polymer)
    crystal_key = str(source_cell.get("crystal_system") or "").casefold()
    crystal = CRYSTAL_SYSTEM_LABELS.get(crystal_key, str(source_cell.get("crystal_system") or "晶系待确认"))
    title = f"{crystal} · {polymer}"
    record_id = str((payload.get("source_record") or {}).get("record_id") or "")
    normalized = re.sub(r"^record_", "", record_id, flags=re.IGNORECASE)
    year_match = re.search(r"(?:19|20)\d{2}", normalized)
    author_token = normalized.split("_")[0].strip() if normalized else ""
    author = author_token[:1].upper() + author_token[1:] if author_token else "来源未命名"
    source_label = f"{author} · {year_match.group(0)}" if year_match else author
    return {
        "title": title, "polymer_name": polymer, "crystal_system": crystal,
        "source_label": source_label, "record_id": record_id or "未提供来源记录ID",
    }


def build_navigation_state(view: dict[str, Any] | None) -> dict[str, Any]:
    """把已有科学/任务状态映射为导航显示；不生成新的科学判定。"""

    pages = {
        "数据导入": {"status": "not_started", "label": "等待导入"},
        "分子定义": {"status": "not_started", "label": "尚未开始"},
        "晶体学处理": {"status": "not_started", "label": "尚未开始"},
        "候选搜索": {"status": "not_started", "label": "按路线决定"},
        "结构优化": {"status": "not_started", "label": "尚未开始"},
        "结果评估": {"status": "not_started", "label": "尚未开始"},
    }
    if not view:
        pages["数据导入"] = {"status": "ready", "label": "从这里开始"}
        return {"current_page": "数据导入", "pages": pages}

    if not view.get("schema_valid") or view.get("fatal_errors"):
        pages["数据导入"] = {"status": "failed", "label": "输入未通过"}
        return {"current_page": "数据导入", "pages": pages}
    pages["数据导入"] = {"status": "complete", "label": "输入有效"}

    chemistry = view.get("chemistry_summary") or {}
    molecule_ready = bool(chemistry.get("repeat_atom_count")) and int(chemistry.get("connection_port_count", 0)) >= 2
    pages["分子定义"] = {
        "status": "complete" if molecule_ready else "needs_review",
        "label": "重复单元已定义" if molecule_ready else "需要核对重复单元",
    }
    if not molecule_ready:
        return {"current_page": "分子定义", "pages": pages}

    steps = {str(item.get("code")): bool(item.get("complete")) for item in (view.get("workflow") or {}).get("steps", [])}
    stages = view.get("stages") or []
    crystallography_complete = (steps.get("CRYST") and steps.get("CONFIRM")) or bool(stages and str(stages[0].get("status", "")).startswith("complete"))
    pages["晶体学处理"] = {
        "status": "complete" if crystallography_complete else ("needs_review" if view.get("human_review_items") else "ready"),
        "label": "晶体学准备完成" if crystallography_complete else ("等待人工确认" if view.get("human_review_items") else "可以开始"),
    }
    if not crystallography_complete:
        return {"current_page": "晶体学处理", "pages": pages}

    search_routes = {"hydrogen_completion", "heavy_atom_reconstruction", "constrained_search", "global_search", "fractional_occupancy_ordering"}
    if view.get("route_code") in search_routes:
        pages["候选搜索"] = {"status": "ready", "label": "路线需要搜索"}
        return {"current_page": "候选搜索", "pages": pages}
    pages["候选搜索"] = {"status": "complete", "label": "本路线无需搜索"}

    stage_statuses = [str(item.get("status", "not_started")) for item in stages]
    if any(status.startswith("fail") for status in stage_statuses):
        pages["结构优化"] = {"status": "failed", "label": "存在失败阶段"}
        return {"current_page": "结构优化", "pages": pages}
    if any(status.startswith("running") for status in stage_statuses):
        pages["结构优化"] = {"status": "running", "label": "计算运行中"}
        return {"current_page": "结构优化", "pages": pages}
    stages_complete = bool(stage_statuses) and all(status.startswith("complete") for status in stage_statuses)
    pages["结构优化"] = {
        "status": "complete" if stages_complete else "ready",
        "label": "S0/S1/S2 已完成" if stages_complete else "继续结构优化",
    }
    if not stages_complete:
        return {"current_page": "结构优化", "pages": pages}
    pages["结果评估"] = {"status": "ready", "label": "选择用途结构"}
    return {"current_page": "结果评估", "pages": pages}


def load_json(path: str | Path) -> dict[str, Any]:
    """读取一个 JSON 对象，并对常见输入错误给出中文提示。"""

    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise ValueError(f"找不到文件：{source}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 格式错误（第 {exc.lineno} 行，第 {exc.colno} 列）：{exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ValueError("顶层必须是一个 JSON 对象。")
    return payload


def document_kind(payload: dict[str, Any]) -> str:
    """识别界面当前支持的文档类型。"""

    if payload.get("schema_id") == "urn:polycryst:schema:case-input:1.0.0":
        return "case_input"
    metadata = payload.get("record_metadata") or {}
    if metadata.get("schema_id") == "urn:polycryst:schema:literature-record:1.0.0":
        return "literature_record"
    if payload.get("record_type") == "polycryst_stage_comparison":
        return "stage_comparison"
    if str(payload.get("data_model_version", "")).startswith("polycrystal-derived-json/"):
        return "derived_record"
    return "unknown"


def import_standard_json(
    selected_path: str | Path,
    schema_path: str | Path,
    import_root: str | Path,
    *,
    polymer_registry_root: str | Path | None = None,
    polymer_definition_schema: str | Path | None = None,
    polymer_definition: dict[str, Any] | None = None,
    polymer_definition_path: str | Path | None = None,
) -> dict[str, Any]:
    """接收上游文献记录或已有 case-input，并返回可供向导读取的 case 路径。

    文献记录会经过正式转换器生成新的派生文件。输出名包含来源哈希，已存在的同一
    派生文件会复用；不同内容绝不互相覆盖。
    """

    source = Path(selected_path).resolve()
    payload = load_json(source)
    kind = document_kind(payload)
    if kind == "case_input":
        checked = validate_case_input(payload, schema_path)
        if not checked["valid"]:
            first = checked["errors"][0]
            raise ValueError(f"case-input 未通过 Schema：{first['path']} {first['message']}")
        return {"case_path": str(source), "source_kind": kind, "created": False}
    if kind != "literature_record":
        raise ValueError("请选择 PolyCryst Literature Record 1.0.0 或 polycryst_case_input_v1 JSON。")

    definition_digest = ""
    if polymer_definition_schema is not None:
        from .polymer_definition import (
            definition_matches_names,
            find_registered_polymer_definition,
            validate_polymer_definition,
        )

        entities = (payload.get("source_report") or {}).get("polymer_entities") or []
        reported_names: list[str] = []
        for entity in entities:
            for field in ("reported_names", "reported_abbreviations"):
                for item in entity.get(field) or []:
                    value = item.get("value") if isinstance(item, dict) else item
                    if value:
                        reported_names.append(str(value))
        if polymer_definition is not None:
            report = validate_polymer_definition(polymer_definition, polymer_definition_schema)
            if not report["valid"]:
                raise ValueError("显式选择的重复单元定义没有通过检查：" + report["errors"][0])
            if not definition_matches_names(polymer_definition, reported_names):
                raise ValueError(
                    "显式选择的重复单元定义与文献聚合物名称不匹配。"
                    f"文献名称：{reported_names}；定义名称：{polymer_definition.get('polymer_name')}。"
                )
        elif polymer_registry_root is not None:
            match = find_registered_polymer_definition(reported_names, polymer_registry_root, polymer_definition_schema)
            if match:
                polymer_definition = match["payload"]
                polymer_definition_path = match["path"]
        if polymer_definition is not None:
            canonical = json.dumps(polymer_definition, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            definition_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()

    digest = hashlib.sha256(source.read_bytes()).hexdigest().upper()
    record_id = str((payload.get("record_metadata") or {}).get("record_id") or "imported_record")
    safe_id = "".join(char if char.isalnum() or char in "-_" else "_" for char in record_id)
    definition_suffix = f"_POLY{definition_digest[:12]}" if definition_digest else ""
    destination = Path(import_root).resolve() / safe_id / f"case_input_{digest[:12]}{definition_suffix}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        existing = load_json(destination)
        existing_hash = str((existing.get("source_record") or {}).get("sha256") or "").upper()
        checked = validate_case_input(existing, schema_path)
        if existing_hash != digest or not checked["valid"]:
            raise ValueError(f"同名派生文件的来源或格式不一致，已停止以防覆盖：{destination}")
        return {"case_path": str(destination), "source_kind": kind, "created": False}

    from .converters import convert_polycryst_v1_record

    converted = convert_polycryst_v1_record(
        source,
        polymer_definition=polymer_definition,
        polymer_definition_path=polymer_definition_path,
    )
    checked = validate_case_input(converted, schema_path)
    if not checked["valid"]:
        first = checked["errors"][0]
        raise ValueError(f"转换后的 case-input 未通过 Schema：{first['path']} {first['message']}")
    serialized = json.dumps(converted, ensure_ascii=False, indent=2) + "\n"
    destination.write_text(serialized, encoding="utf-8")
    return {"case_path": str(destination), "source_kind": kind, "created": True}


def validate_case_input(payload: dict[str, Any], schema_path: str | Path) -> dict[str, Any]:
    """使用正式 Schema 检查 case-input，返回适合界面显示的全部错误。"""

    schema = load_json(schema_path)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(payload), key=lambda item: list(item.absolute_path))
    formatted = []
    for error in errors:
        location = "/" + "/".join(str(part) for part in error.absolute_path)
        formatted.append({"path": location, "message": error.message})
    return {"valid": not formatted, "errors": formatted}


def _stage_status_label(status: str | None) -> str:
    return {
        "complete": "已完成",
        "complete_with_warnings": "已完成（有提示）",
        "running": "运行中",
        "ready": "可开始",
        "input_ready": "输入已准备",
        "failed": "失败",
        "not_started": "未开始",
    }.get(status or "", status or "未知")


def _representation_summary(payload: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    labels = {"source": "来源表示", "standard": "标准晶体学表示", "working": "聚合物工作表示"}
    for key, item in (payload.get("representations") or {}).items():
        cell = item.get("cell") or {}
        symmetry = item.get("symmetry") or {}
        result.append(
            {
                "key": key,
                "label": labels.get(key, key),
                "status": item.get("status", "unknown"),
                "coordinate_scope": item.get("coordinate_scope", "unknown"),
                "atom_count": len(item.get("atoms") or []),
                "space_group": symmetry.get("hm_symbol") or "未提供",
                "cell": (
                    f"a={cell.get('a_angstrom', '—')}, b={cell.get('b_angstrom', '—')}, "
                    f"c={cell.get('c_angstrom', '—')} Å"
                    if cell
                    else "尚未建立"
                ),
            }
        )
    return result


def _linked_file_audit(payload: dict[str, Any], case_path: Path) -> list[dict[str, Any]]:
    source = payload.get("source_record") or {}
    source_path = Path(source["path"]) if source.get("path") else None
    files: list[dict[str, Any]] = []
    if source_path:
        files.append(
            {
                "role": "上游标准 JSON",
                "path": str(source_path),
                "exists": source_path.exists(),
                "sha256_recorded": bool(source.get("sha256")),
            }
        )
    for artifact in source.get("associated_artifacts") or []:
        raw = artifact.get("relative_path")
        if not raw:
            continue
        base = source_path.parent if source_path else case_path.parent
        artifact_path = (base / raw).resolve()
        files.append(
            {
                "role": artifact.get("role", "关联文件"),
                "path": str(artifact_path),
                "exists": artifact_path.exists(),
                "sha256_recorded": bool(artifact.get("sha256")),
            }
        )
    return files


def discover_stage_comparison(case_id: str, search_root: str | Path) -> Path | None:
    """在项目输出中寻找同一 case 的最新阶段比较记录。"""

    root = Path(search_root)
    matches: list[Path] = []
    for candidate in root.glob("**/*comparison.json"):
        try:
            data = load_json(candidate)
        except (OSError, ValueError):
            continue
        if data.get("record_type") == "polycryst_stage_comparison" and data.get("case_id") == case_id:
            matches.append(candidate)
    return max(matches, key=lambda path: path.stat().st_mtime) if matches else None


def build_case_view_model(
    case_path: str | Path,
    schema_path: str | Path,
    *,
    comparison_path: str | Path | None = None,
    search_root: str | Path | None = None,
) -> dict[str, Any]:
    """把 case-input 和可选阶段比较记录合并成 GUI 视图模型。"""

    path = Path(case_path).resolve()
    payload = load_json(path)
    if document_kind(payload) != "case_input":
        raise ValueError("请选择 polycryst_case_input_v1 标准 JSON。")

    schema_result = validate_case_input(payload, schema_path)
    comparison_file = Path(comparison_path).resolve() if comparison_path else None
    if comparison_file is None and search_root is not None:
        comparison_file = discover_stage_comparison(payload.get("case_id", ""), search_root)
    comparison = load_json(comparison_file) if comparison_file and comparison_file.exists() else None

    stage_by_name = {item.get("stage"): item for item in (comparison or {}).get("stages", [])}
    stages = []
    for name in ("S0", "S1", "S2a", "S2b"):
        item = stage_by_name.get(name, {})
        stages.append(
            {
                "stage": name,
                "label": STAGE_LABELS[name],
                "status": item.get("status", "not_started"),
                "status_label": _stage_status_label(item.get("status", "not_started")),
                "role": item.get("role"),
                "a": item.get("a_angstrom"),
                "b": item.get("b_angstrom"),
                "c": item.get("c_angstrom"),
                "energy_Ry": item.get("energy_Ry"),
                "max_force": item.get("max_atom_force_Ry_per_Bohr"),
                "r1": item.get("R1"),
                "delta_r1": item.get("delta_R1_from_S0"),
                "space_group": item.get("space_group"),
                "topology": item.get("periodic_bond_status"),
            }
        )

    route = payload.get("route_decision") or {}
    assessment = payload.get("coordinate_assessment") or {}
    symmetry = payload.get("symmetry_resolution") or {}
    validation = payload.get("validation_summary") or {}
    diff_inputs = payload.get("diffraction_inputs") or []
    diffraction = []
    for item in diff_inputs:
        diffraction.append(
            {
                "kind": item.get("kind", "unknown"),
                "usage": item.get("usage", "unknown"),
                "count": len(item.get("reflections") or item.get("profile_points") or item.get("peaks") or []),
                "wavelength": item.get("wavelength_angstrom"),
            }
        )

    fatal_errors = list(validation.get("fatal_errors") or []) + list(schema_result["errors"])
    warnings = list(validation.get("warnings") or [])
    auto = list(validation.get("auto_completions") or [])
    review = list(validation.get("human_review_items") or [])
    linked_files = _linked_file_audit(payload, path)
    source_repr = (payload.get("representations") or {}).get("source") or {}
    source_cell = source_repr.get("cell") or {}
    tasks: dict[str, Any] = {}
    workflow: dict[str, Any] = {}
    if search_root is not None:
        from .task_control import discover_qe_tasks
        from .workflow_control import workflow_inventory

        tasks = discover_qe_tasks(payload.get("case_id", ""), search_root)
        workflow = workflow_inventory(path, Path(search_root) / "gui_workflows")
        if workflow.get("s0_record") and not stages[0]["status"].startswith("complete"):
            try:
                s0_result = load_json(workflow["s0_record"])
                cell = (s0_result.get("structure") or {}).get("cell") or source_cell
                diffraction_result = s0_result.get("reflection_validation") or {}
                stages[0].update(
                    {
                        "status": s0_result.get("status", "complete_with_warnings"),
                        "status_label": _stage_status_label(s0_result.get("status", "complete_with_warnings")),
                        "a": cell.get("a_angstrom"), "b": cell.get("b_angstrom"), "c": cell.get("c_angstrom"),
                        "r1": diffraction_result.get("R1_vs_Fobs_all_rows"),
                        "delta_r1": 0.0,
                        "space_group": (
                            (((payload.get("representations") or {}).get("working") or {}).get("symmetry") or {}).get("hm_symbol")
                            or prep_info.get("spglib_detected_symbol")
                        ),
                        "topology": prep_info.get("bond_validation_status"),
                    }
                )
            except (OSError, ValueError):
                pass
        # 阶段比较中的历史 S0 结果只能说明这篇记录曾经完成过 S0；
        # 它不能代替当前 GUI 工作流目录中的可追溯 S0 文件。后续使用新冻结的
        # DFT 参数生成 S1 时，需要把二者明确区分，避免页面显示“已完成”却没有
        # 可传给 S1 构建器的本地父记录。
        for stage_view in stages:
            task = tasks.get(stage_view["stage"])
            manifest_key = {"S1": "s1_manifest", "S2a": "s2a_manifest", "S2b": "s2b_manifest"}.get(stage_view["stage"])
            local_manifest = workflow.get(manifest_key) if manifest_key else None
            is_local_task = bool(
                local_manifest and task
                and Path(task["manifest_path"]).resolve() == Path(local_manifest).resolve()
            )
            if not task or task["status"] != "complete":
                continue
            if stage_view["status"].startswith("complete") and not is_local_task:
                continue
            try:
                result = load_json(task["record"])
            except (OSError, ValueError):
                continue
            validation = result.get("structure_validation") or {}
            diffraction_result = result.get("diffraction_validation") or {}
            qe_run = result.get("qe_run") or {}
            cell = source_cell if stage_view["stage"] == "S1" else (validation.get("final_cell") or {})
            stage_view.update(
                {
                    "status": result.get("status", "complete"),
                    "status_label": _stage_status_label(result.get("status", "complete")),
                    "a": cell.get("a_angstrom"),
                    "b": cell.get("b_angstrom"),
                    "c": cell.get("c_angstrom"),
                    "energy_Ry": qe_run.get("final_energy_Ry"),
                    "max_force": qe_run.get("final_max_atom_force_Ry_per_Bohr"),
                    "r1": diffraction_result.get("R1_vs_Fobs_all_rows"),
                    "delta_r1": diffraction_result.get("delta_R1_all_rows", diffraction_result.get("delta_R1_from_S0")),
                    "space_group": validation.get("detected_space_group_symbol"),
                    "topology": validation.get("periodic_bond_status"),
                }
            )
    repeat_graph = ((payload.get("chemistry") or {}).get("repeat_graph") or {})
    display = _display_identity(payload, source_cell)
    return {
        "case_path": str(path),
        "case_id": payload.get("case_id", "未命名任务"),
        "display": display,
        "chemistry_summary": {
            "repeat_formula": repeat_graph.get("formula", "未提供"),
            "repeat_atom_count": len(repeat_graph.get("atoms") or []),
            "connection_port_count": len(repeat_graph.get("connection_ports") or []),
            "review_status": repeat_graph.get("review_status", "unknown"),
        },
        "schema_valid": schema_result["valid"],
        "can_continue": schema_result["valid"] and not fatal_errors,
        "route_code": route.get("route", "unknown"),
        "route_label": ROUTE_LABELS.get(route.get("route"), route.get("route", "待判定")),
        "route_status": route.get("status", "unknown"),
        "route_reasons": route.get("reasons") or [],
        "next_steps": route.get("next_steps") or [],
        "coordinate": {
            "classification": assessment.get("classification", "unknown"),
            "scope": assessment.get("source_coordinate_scope", "unknown"),
            "hydrogen": assessment.get("hydrogen_status", "unknown"),
            "heavy_atoms": assessment.get("heavy_atom_status", "unknown"),
            "occupancy": assessment.get("occupancy_status", "unknown"),
            "source_atom_count": len(source_repr.get("atoms") or []),
        },
        "symmetry": {
            "source_symbol": (symmetry.get("source_identity") or {}).get("hm_symbol") or "未提供",
            "standard_symbol": (symmetry.get("standard_identity") or {}).get("hm_symbol") or "待补全",
            "completion_status": symmetry.get("completion_status", "unknown"),
            "operation_source": symmetry.get("operation_source", "unknown"),
        },
        "cell": source_cell,
        "diffraction": diffraction,
        "representations": _representation_summary(payload),
        "fatal_errors": fatal_errors,
        "warnings": warnings,
        "auto_completions": auto,
        "human_review_items": review,
        "assumptions": payload.get("assumption_manifest") or [],
        "linked_files": linked_files,
        "stages": stages,
        "comparison_path": str(comparison_file) if comparison_file else None,
        "interpretation": (comparison or {}).get("interpretation") or {},
        "tasks": tasks,
        "workflow": workflow,
    }
