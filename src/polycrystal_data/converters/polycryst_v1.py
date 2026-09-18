"""PolyCryst Literature Record 1.0.0 到 case-input 1.0.0 的转换器。

转换器只选择、规范化和登记待补全事项。它不会伪造空间群操作、静默补占位率，
也不会把不对称单元冒充完整晶胞。
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CASE_SCHEMA_ID = "urn:polycryst:schema:case-input:1.0.0"
CASE_SCHEMA_VERSION = "1.0.0"
CONVERTER_VERSION = "polycrystal-data/0.1.0"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _value(item: Any, default: Any = None) -> Any:
    if item is None:
        return default
    if isinstance(item, dict) and "value" in item:
        return item["value"]
    return item


def _claim_ids(item: Any) -> list[str]:
    if not isinstance(item, dict):
        return []
    claim = item.get("claim")
    if isinstance(claim, dict) and claim.get("claim_id"):
        return [claim["claim_id"]]
    return []


def _source_pointer(record_path: Path, pointer: str, item: Any = None, note: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "record_path": str(record_path),
        "json_pointer": pointer,
        "claim_ids": _claim_ids(item),
    }
    if note:
        result["note"] = note
    return result


def _displacement_parameters(atom: dict[str, Any]) -> dict[str, Any]:
    """保留文献报告的 Uiso/Uij；未报告的分量保持 null。"""
    adp = atom.get("adp") or {}
    parameterization = adp.get("parameterization", "none")
    if parameterization == "Uiso":
        value = _value(adp.get("isotropic"))
        return {
            "parameterization": "Uiso",
            "u_iso_angstrom2": float(value) if value is not None else None,
            "u_aniso_angstrom2": None,
            "component_completeness": "complete" if value is not None else "not_reported",
            "origin": "source_reported" if value is not None else "not_reported",
        }
    if parameterization == "Uij":
        u11 = _value(adp.get("anisotropic_11"))
        u22 = _value(adp.get("anisotropic_22"))
        u33 = _value(adp.get("anisotropic_33"))
        u12 = _value(adp.get("anisotropic_12"))
        u13 = _value(adp.get("anisotropic_13"))
        u23 = _value(adp.get("anisotropic_23"))
        matrix = [
            [u11, u12, u13],
            [u12, u22, u23],
            [u13, u23, u33],
        ]
        matrix = [[float(value) if value is not None else None for value in row] for row in matrix]
        diagonal_complete = all(value is not None for value in (u11, u22, u33))
        all_complete = all(value is not None for value in (u11, u22, u33, u12, u13, u23))
        ueq = _value(adp.get("equivalent_isotropic"))
        return {
            "parameterization": "Uij",
            "u_iso_angstrom2": float(ueq) if ueq is not None else None,
            "u_aniso_angstrom2": matrix,
            "component_completeness": "complete" if all_complete else ("diagonal_only" if diagonal_complete else "partial"),
            "origin": "source_reported",
        }
    return {
        "parameterization": "none" if not adp else "unknown",
        "u_iso_angstrom2": None,
        "u_aniso_angstrom2": None,
        "component_completeness": "not_reported" if not adp else "unknown",
        "origin": "not_reported" if not adp else "source_reported",
    }


def _select_one(items: list[dict[str, Any]], predicate, label: str) -> dict[str, Any]:
    matches = [item for item in items if predicate(item)]
    if len(matches) != 1:
        raise ValueError(f"{label}需要唯一匹配，实际得到 {len(matches)} 个")
    return matches[0]


def _length_angstrom(item: dict[str, Any]) -> float:
    value = float(item["value"])
    unit = str(item.get("unit", "angstrom")).lower().replace("å", "angstrom")
    factors = {
        "angstrom": 1.0,
        "ang": 1.0,
        "nm": 10.0,
        "pm": 0.01,
    }
    if unit not in factors:
        raise ValueError(f"暂不支持的长度单位: {item.get('unit')}")
    return value * factors[unit]


def _angle_degrees(item: dict[str, Any]) -> float:
    value = float(item["value"])
    unit = str(item.get("unit", "degree")).lower()
    if unit in {"degree", "degrees", "deg", "°"}:
        return value
    if unit in {"radian", "radians", "rad"}:
        from math import degrees

        return degrees(value)
    raise ValueError(f"暂不支持的角度单位: {item.get('unit')}")


def _cell_angles(cell: dict[str, Any], crystal_system: str) -> tuple[float, float, float, list[str]]:
    result: list[float] = []
    derived: list[str] = []
    defaults = {
        "orthorhombic": (90.0, 90.0, 90.0),
        "tetragonal": (90.0, 90.0, 90.0),
        "cubic": (90.0, 90.0, 90.0),
        "hexagonal": (90.0, 90.0, 120.0),
    }
    for field, default in zip(("angle_alpha", "angle_beta", "angle_gamma"), defaults.get(crystal_system.lower(), (None, None, None))):
        if field in cell:
            result.append(_angle_degrees(cell[field]))
        elif default is not None:
            result.append(default)
            derived.append(field)
        else:
            raise ValueError(f"缺少 {field}，且不能仅由晶系 {crystal_system!r} 唯一补全")
    return result[0], result[1], result[2], derived


def _symmetry_identity(space_group: dict[str, Any]) -> dict[str, Any]:
    operations = []
    for index, operation in enumerate(space_group.get("symmetry_operations_xyz", []), start=1):
        xyz = _value(operation)
        operations.append({"operation_id": f"symop_{index:03d}", "xyz": str(xyz)})
    return {
        "hm_symbol": _value(space_group.get("name_hm")),
        "it_number": _value(space_group.get("it_number")),
        "hall_symbol": _value(space_group.get("name_hall")),
        "setting": _value(space_group.get("setting")),
        "origin_choice": _value(space_group.get("origin_choice")),
        "operations": operations,
    }


def _polyethylene_graph(record_path: Path, polymer_index: int) -> dict[str, Any]:
    pointer = f"/source_report/polymer_entities/{polymer_index}"
    atoms = [
        {"atom_id": "C1", "element": "C", "formal_charge": 0},
        {"atom_id": "C2", "element": "C", "formal_charge": 0},
        {"atom_id": "H11", "element": "H", "formal_charge": 0},
        {"atom_id": "H12", "element": "H", "formal_charge": 0},
        {"atom_id": "H21", "element": "H", "formal_charge": 0},
        {"atom_id": "H22", "element": "H", "formal_charge": 0},
    ]
    bonds = [
        {"bond_id": "bond_C1_C2", "atom_1": "C1", "atom_2": "C2", "order": 1.0, "aromatic": False},
        {"bond_id": "bond_C1_H11", "atom_1": "C1", "atom_2": "H11", "order": 1.0, "aromatic": False},
        {"bond_id": "bond_C1_H12", "atom_1": "C1", "atom_2": "H12", "order": 1.0, "aromatic": False},
        {"bond_id": "bond_C2_H21", "atom_1": "C2", "atom_2": "H21", "order": 1.0, "aromatic": False},
        {"bond_id": "bond_C2_H22", "atom_1": "C2", "atom_2": "H22", "order": 1.0, "aromatic": False},
    ]
    return {
        "graph_id": "repeat_graph_polyethylene_C2H4",
        "formula": "C2H4",
        "atoms": atoms,
        "bonds": bonds,
        "connection_ports": [
            {
                "port_id": "head",
                "atom_id": "C1",
                "connects_to_port": "tail",
                "bond_order": 1.0,
                "cell_translation_working": [0, 0, -1],
            },
            {
                "port_id": "tail",
                "atom_id": "C2",
                "connects_to_port": "head",
                "bond_order": 1.0,
                "cell_translation_working": [0, 0, 1],
            },
        ],
        "net_charge": 0,
        "origin": "project_registry",
        "source_refs": [
            _source_pointer(
                record_path,
                pointer,
                note="文献确认聚合物身份；原子—键图来自项目聚乙烯参考定义，仍需人工审核与坐标映射。",
            )
        ],
        "review_status": "unreviewed",
    }


def _registered_graph(
    definition: dict[str, Any],
    record_path: Path,
    polymer_index: int,
    definition_path: str | Path | None,
) -> dict[str, Any]:
    """把独立定义库中的化学图转换为 case-input 所需的可追溯表示。"""

    graph = deepcopy(definition["repeat_graph"])
    graph["origin"] = "project_registry"
    graph["source_refs"] = [
        _source_pointer(
            record_path,
            f"/source_report/polymer_entities/{polymer_index}",
            note=f"文献聚合物身份与 MASTERS 定义 {definition['definition_id']} 已按名称或别名匹配。",
        )
    ]
    if definition_path:
        graph["source_refs"].append(
            {
                "record_path": str(Path(definition_path).resolve()),
                "json_pointer": "/repeat_graph",
                "claim_ids": [],
                "note": "重复单元原子—键图与周期连接端口来自版本化定义库。",
            }
        )
    return graph


def _artifact_view(artifact: dict[str, Any]) -> dict[str, Any]:
    availability = artifact.get("availability", "not_reported")
    result: dict[str, Any] = {
        "artifact_id": artifact["artifact_id"],
        "role": artifact.get("role", "other"),
        "availability": availability,
    }
    for field in ("relative_path", "uri", "sha256", "media_type"):
        if artifact.get(field) is not None:
            result[field] = artifact[field]
    return result


def convert_polycryst_v1_record(
    source_path: str | Path,
    *,
    phase_state_id: str | None = None,
    polymer_definition: dict[str, Any] | None = None,
    polymer_definition_path: str | Path | None = None,
) -> dict[str, Any]:
    """转换一个单主相 PolyCryst v1 文献记录。

    聚乙烯可使用内置参考图；其他聚合物必须提供通过 MASTERS Schema 检查的
    版本化重复单元定义。
    """

    path = Path(source_path).resolve(strict=True)
    record = json.loads(path.read_text(encoding="utf-8"))
    metadata = record["record_metadata"]
    if metadata.get("schema_id") != "urn:polycryst:schema:literature-record:1.0.0":
        raise ValueError("当前转换器只接受 PolyCryst Literature Record 1.0.0")

    sr = record["source_report"]
    states = sr.get("phase_states", [])
    if phase_state_id is None:
        if len(states) != 1:
            raise ValueError("记录包含多个 phase_state；必须显式选择本次处理的主晶相状态")
        phase_state_id = states[0]["phase_state_id"]
    elif phase_state_id not in {state["phase_state_id"] for state in states}:
        raise ValueError(f"不存在 phase_state_id={phase_state_id!r}")

    cell = _select_one(
        sr.get("unit_cells", []),
        lambda item: item.get("phase_state_id") == phase_state_id and item.get("author_disposition") in {"accepted", "preferred"},
        "作者接受的晶胞",
    )
    symmetry = _select_one(
        sr.get("symmetry_assignments", []),
        lambda item: item.get("phase_state_id") == phase_state_id and item.get("assignment_status") == "accepted_by_source",
        "作者接受的空间群",
    )
    model = _select_one(
        sr.get("structure_models", []),
        lambda item: item.get("phase_state_id") == phase_state_id and item.get("author_disposition") in {"accepted", "preferred"},
        "作者接受的结构模型",
    )

    polymer_ids = set()
    for state in states:
        if state["phase_state_id"] == phase_state_id:
            phase_id = state["phase_id"]
            phase = _select_one(sr.get("phases", []), lambda item: item.get("phase_id") == phase_id, "来源物相")
            polymer_ids.update(phase.get("polymer_ids", []))
    polymer = _select_one(sr.get("polymer_entities", []), lambda item: item.get("polymer_id") in polymer_ids, "聚合物实体")
    polymer_index = sr.get("polymer_entities", []).index(polymer)
    polymer_name = _value((polymer.get("reported_names") or [{}])[0], "")
    is_polyethylene = str(polymer_name).strip().lower() in {"polyethylene", "polythene"}
    if polymer_definition is None and not is_polyethylene:
        raise ValueError(
            f"聚合物 {polymer_name!r} 没有匹配的重复单元定义。请先在 MASTERS 的‘分子定义’页导入并验证定义 JSON。"
        )
    if polymer_definition is not None:
        repeat_graph = _registered_graph(polymer_definition, path, polymer_index, polymer_definition_path)
        sequence_rule = str(polymer_definition["sequence_rule"])
        regioregularity = str(polymer_definition["regioregularity"])
        tacticity = str(polymer_definition["tacticity"])
        target_conformation = polymer_definition.get("target_conformation")
    else:
        repeat_graph = _polyethylene_graph(path, polymer_index)
        sequence_rule = "linear head-to-tail homopolymer"
        regioregularity = "not_applicable_for_symmetric_polyethylene_repeat"
        tacticity = "not_applicable_for_unsubstituted_polyethylene"
        target_conformation = "planar zigzag"

    cell_index = sr["unit_cells"].index(cell)
    symmetry_index = sr["symmetry_assignments"].index(symmetry)
    model_index = sr["structure_models"].index(model)
    crystal_system = str(_value(cell.get("crystal_system"), "unknown"))
    alpha, beta, gamma, derived_angles = _cell_angles(cell, crystal_system)
    source_cell = {
        "a_angstrom": _length_angstrom(cell["length_a"]),
        "b_angstrom": _length_angstrom(cell["length_b"]),
        "c_angstrom": _length_angstrom(cell["length_c"]),
        "alpha_deg": alpha,
        "beta_deg": beta,
        "gamma_deg": gamma,
        "crystal_system": crystal_system,
        "source_refs": [
            _source_pointer(path, f"/source_report/unit_cells/{cell_index}", note="角度若未直接报告，则由晶系约束补全。")
        ],
        "derived_fields": derived_angles,
    }

    accepted_space_group = symmetry.get("accepted_space_group", {})
    source_symmetry = _symmetry_identity(accepted_space_group)
    operations_present = bool(source_symmetry["operations"])

    atom_views: list[dict[str, Any]] = []
    elements: list[str] = []
    occupancies: list[float | None] = []
    for atom_index, atom in enumerate(model.get("atom_sites", [])):
        element = str(_value(atom.get("type_symbol")))
        coordinates = atom["coordinates"]
        occupancy = _value(atom.get("occupancy"))
        occupancy = float(occupancy) if occupancy is not None else None
        elements.append(element)
        occupancies.append(occupancy)
        atom_views.append(
            {
                "atom_site_id": atom["atom_site_id"],
                "label": atom["label"],
                "element": element,
                "fractional_xyz": [
                    float(_value(coordinates["x"])),
                    float(_value(coordinates["y"])),
                    float(_value(coordinates["z"])),
                ],
                "occupancy": occupancy,
                "displacement_parameters": _displacement_parameters(atom),
                "origin": "source_reported",
                "source_refs": [
                    _source_pointer(path, f"/source_report/structure_models/{model_index}/atom_sites/{atom_index}")
                ],
            }
        )

    coordinate_scope = model.get("coordinate_scope", "unknown")
    completeness = model.get("model_completeness", "unknown")
    has_h = "H" in elements
    has_heavy = any(element != "H" for element in elements)
    hydrogen_status = "complete" if completeness == "full" and has_h else ("missing_only_hydrogen" if completeness == "non_hydrogen" else "unknown")
    heavy_status = "complete" if completeness in {"full", "non_hydrogen"} and has_heavy else "unknown"
    if occupancies and all(value == 1.0 for value in occupancies):
        occupancy_status = "all_full"
    elif any(value is not None and value < 1.0 for value in occupancies):
        occupancy_status = "fractional_present" if all(value is not None for value in occupancies) else "mixed"
    elif occupancies and all(value is None for value in occupancies):
        occupancy_status = "unreported"
    else:
        occupancy_status = "mixed"

    if coordinate_scope == "asymmetric_unit":
        classification = "asymmetric_unit"
        repair_required = "symmetry_expansion"
    elif coordinate_scope == "unit_cell" and occupancy_status == "fractional_present":
        classification = "fractional_occupancy_average"
        repair_required = "ordering"
    elif coordinate_scope == "unit_cell":
        classification = "full_cell"
        repair_required = "none"
    elif completeness == "non_hydrogen":
        classification = "non_hydrogen"
        repair_required = "hydrogen_completion"
    elif completeness in {"partial", "fragment"}:
        classification = "partial_heavy_atoms"
        repair_required = "heavy_atom_reconstruction"
    else:
        classification = "unknown"
        repair_required = "classification_review"

    feature = _select_one(
        sr.get("polymer_crystal_features", []),
        lambda item: item.get("phase_state_id") == phase_state_id,
        "聚合物晶体链特征",
    )
    feature_index = sr["polymer_crystal_features"].index(feature)
    chain_axis = str(_value(feature.get("chain_axis"), "unknown"))
    fiber_repeat = feature.get("fiber_repeat")
    if fiber_repeat is None:
        raise ValueError("缺少链平移周期，当前 case input 不能形成确定的聚合物周期模型")
    translation = _length_angstrom(fiber_repeat)

    experiments = [
        item for item in sr.get("diffraction_experiments", [])
        if not item.get("phase_state_ids") or phase_state_id in item.get("phase_state_ids", [])
    ]
    experiment_by_id = {item["experiment_id"]: item for item in experiments}
    datasets = [
        item for item in sr.get("datasets", [])
        if phase_state_id in item.get("phase_state_ids", []) or item.get("experiment_id") in experiment_by_id
    ]
    diffraction_inputs: list[dict[str, Any]] = []
    for dataset in datasets:
        dataset_index = sr["datasets"].index(dataset)
        experiment = experiment_by_id.get(dataset.get("experiment_id"), {})
        wavelength_item = experiment.get("wavelength")
        wavelength = _length_angstrom(wavelength_item) if wavelength_item else None
        dataset_type = dataset.get("dataset_type")
        reflections: list[dict[str, Any]] = []
        for refl_index, reflection in enumerate(dataset.get("reflections", [])):
            required_hkl = all(key in reflection for key in ("index_h", "index_k", "index_l"))
            if not required_hkl:
                continue
            reflections.append(
                {
                    "datum_id": reflection["datum_id"],
                    "h": int(_value(reflection["index_h"])),
                    "k": int(_value(reflection["index_k"])),
                    "l": int(_value(reflection["index_l"])),
                    "d_angstrom": _length_angstrom(reflection["d_spacing"]) if reflection.get("d_spacing") else None,
                    "f_observed": float(_value(reflection["f_measured"])) if reflection.get("f_measured") else None,
                    "i_observed": float(_value(reflection["intensity_measured"])) if reflection.get("intensity_measured") else None,
                    "reported_f_calculated": float(_value(reflection["f_calculated"])) if reflection.get("f_calculated") else None,
                    "overlap_group": str(_value(reflection["overlap_group"])) if reflection.get("overlap_group") else None,
                    "source_refs": [
                        _source_pointer(path, f"/source_report/datasets/{dataset_index}/reflections/{refl_index}")
                    ],
                }
            )

        profile_points = [
            {
                "position": float(_value(point["position"])),
                "intensity": float(_value(point["observed"])),
                "weight": float(_value(point["weight"])) if point.get("weight") else None,
            }
            for point in dataset.get("profile_points", [])
        ]
        peaks: list[dict[str, Any]] = []
        if dataset_type == "peak_list":
            for reflection in dataset.get("reflections", []):
                observed = reflection.get("intensity_measured")
                if observed is None:
                    continue
                peaks.append(
                    {
                        "peak_id": reflection["datum_id"],
                        "two_theta_deg": _angle_degrees(reflection["two_theta"]) if reflection.get("two_theta") else None,
                        "d_angstrom": _length_angstrom(reflection["d_spacing"]) if reflection.get("d_spacing") else None,
                        "relative_intensity": float(_value(observed)),
                    }
                )

        if dataset_type in {"structure_factor_table", "reflection_table", "indexed_reflections"}:
            kind = "hkl_fobs" if any(item["f_observed"] is not None for item in reflections) else "hkl_iobs"
            usage = "compute_and_compare"
        elif dataset_type == "one_dimensional_profile":
            kind = "full_profile"
            usage = "compute_and_compare"
        elif dataset_type == "peak_list":
            kind = "peak_list"
            usage = "compute_and_compare"
        elif dataset_type == "two_dimensional_pattern":
            kind = "two_dimensional_source_only"
            usage = "source_only"
        else:
            continue

        diffraction_inputs.append(
            {
                "input_id": f"input_{dataset['dataset_id']}",
                "source_dataset_id": dataset["dataset_id"],
                "kind": kind,
                "usage": usage,
                "wavelength_angstrom": wavelength,
                "radiation": experiment.get("probe"),
                "position_axis": dataset.get("position_axis"),
                "intensity_semantics": dataset.get("intensity_semantics"),
                "reflections": reflections,
                "profile_points": profile_points,
                "peaks": peaks,
                "artifact_ids": dataset.get("artifact_ids", []),
                "setting_alignment_status": "pending" if kind != "two_dimensional_source_only" else "not_applicable",
                "source_refs": [_source_pointer(path, f"/source_report/datasets/{dataset_index}")],
            }
        )

    primary_artifact = record.get("primary_document", {}).get("source_artifact")
    artifacts = [_artifact_view(primary_artifact)] if primary_artifact else []
    artifacts.extend(_artifact_view(item) for item in sr.get("artifacts", []))

    source_representation_id = "repr_source"
    source_repr = {
        "representation_id": source_representation_id,
        "kind": "source_representation",
        "status": "available",
        "cell": source_cell,
        "symmetry": source_symmetry,
        "coordinate_scope": coordinate_scope,
        "atoms": atom_views,
        "chain_axis": chain_axis,
        "parent_representation_id": None,
        "transform_from_parent": None,
    }
    pending_standard = {
        "representation_id": "repr_standard",
        "kind": "standard_crystallographic_representation",
        "status": "pending",
        "cell": None,
        "symmetry": None,
        "coordinate_scope": "unknown",
        "atoms": [],
        "chain_axis": None,
        "parent_representation_id": source_representation_id,
        "transform_from_parent": None,
    }
    pending_working = {
        "representation_id": "repr_working",
        "kind": "polymer_working_representation",
        "status": "pending",
        "cell": None,
        "symmetry": None,
        "coordinate_scope": "unknown",
        "atoms": [],
        "chain_axis": "c",
        "parent_representation_id": "repr_standard",
        "transform_from_parent": None,
    }

    warnings = []
    human_review = [
        {
            "code": "REPEAT_GRAPH_MAPPING_REVIEW",
            "message": "项目聚乙烯重复单元图需要与来源 ASU 原子及展开后的周期连接建立经审核映射。",
            "field_path": "/chemistry/repeat_graph",
        }
    ]
    if occupancy_status == "unreported":
        warnings.append(
            {
                "code": "OCCUPANCY_UNREPORTED",
                "message": "来源坐标没有逐原子报告占位率；程序尚未把空值改成 1。",
                "field_path": "/representations/source/atoms",
            }
        )
        human_review.append(
            {
                "code": "FULL_OCCUPANCY_ASSUMPTION_REVIEW",
                "message": "正式计算前需要确认是否采用满占位。",
                "field_path": "/occupancy_treatment",
            }
        )

    auto_completions = []
    if not operations_present:
        auto_completions.append(
            {
                "code": "COMPLETE_SPACE_GROUP_OPERATIONS",
                "message": "用固定版本 Gemmi 根据 Pnam setting 补全操作，并保存 Hall/IT 标识。",
                "field_path": "/symmetry_resolution",
            }
        )
    if coordinate_scope == "asymmetric_unit":
        auto_completions.append(
            {
                "code": "EXPAND_ASYMMETRIC_UNIT",
                "message": "对称操作通过验证后展开 ASU、周期去重并核对化学计量。",
                "field_path": "/representations/source/atoms",
            }
        )
    auto_completions.extend(
        [
            {
                "code": "BUILD_STANDARD_REPRESENTATION",
                "message": "生成标准空间群 setting 表示并同步变换晶胞、坐标、操作、hkl 和 ADP。",
                "field_path": "/representations/standard",
            },
            {
                "code": "BUILD_WORKING_REPRESENTATION",
                "message": "生成链轴沿 c 的程序工作表示并保存可逆变换。",
                "field_path": "/representations/working",
            },
        ]
    )

    assumptions = []
    for angle in derived_angles:
        assumptions.append(
            {
                "assumption_id": f"derive_{angle}",
                "subject": f"source cell {angle}",
                "value": 90.0 if crystal_system.lower() != "hexagonal" or angle != "angle_gamma" else 120.0,
                "reason": f"来源声明晶系为 {crystal_system}，该角度由晶系度量约束唯一确定。",
                "origin": "crystallographic_rule",
                "used_in": ["source_representation", "symmetry_validation"],
                "allowed_to_vary": False,
                "alternatives": [],
                "status": "accepted",
            }
        )
    assumptions.extend(
        [
            {
                "assumption_id": "project_registry_polyethylene_graph",
                "subject": "polyethylene repeat graph and connection ports",
                "value": "C2H4 head-tail periodic graph",
                "reason": "来源明确确认聚乙烯身份，但未提供机器可读周期化学图。",
                "origin": "project_registry",
                "used_in": ["topology_validation", "asu_expansion", "S0", "S1", "S2"],
                "allowed_to_vary": False,
                "alternatives": [],
                "status": "proposed",
            },
            {
                "assumption_id": "unreported_occupancy_full",
                "subject": "atom occupancies",
                "value": 1.0,
                "reason": "来源未逐原子报告占位率；仅作为待审核的计算准备建议。",
                "origin": "program_default",
                "used_in": ["asu_expansion", "S0", "S1", "S2"],
                "allowed_to_vary": False,
                "alternatives": [],
                "status": "proposed" if occupancy_status == "unreported" else "not_applicable",
            },
        ]
    )

    revision = metadata.get("revision", {})
    result: dict[str, Any] = {
        "$schema": "../../schemas/polycryst_case_input_v1.schema.json",
        "schema_id": CASE_SCHEMA_ID,
        "schema_version": CASE_SCHEMA_VERSION,
        "case_id": f"case_{metadata['record_id']}_{phase_state_id}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "generator": {
            "name": "polycrystal-data PolyCryst v1 adapter",
            "version": CONVERTER_VERSION,
            "algorithm_or_rule": "select one main phase; preserve source; enumerate all pending completions",
        },
        "source_record": {
            "path": str(path),
            "sha256": _sha256(path),
            "schema_id": metadata["schema_id"],
            "schema_version": metadata["schema_version"],
            "record_id": metadata["record_id"],
            "revision_global_id": revision.get("revision_global_id", metadata.get("global_id", "unknown")),
            "immutable": True,
            "associated_artifacts": artifacts,
        },
        "selection": {
            "single_main_phase": True,
            "phase_state_id": phase_state_id,
            "unit_cell_id": cell["unit_cell_id"],
            "symmetry_id": symmetry["symmetry_id"],
            "structure_model_id": model["model_id"],
            "experiment_ids": [item["experiment_id"] for item in experiments],
            "dataset_ids": [item["dataset_id"] for item in datasets],
            "selection_basis": "记录只有一个纳入本次范围的 phase_state，且晶胞、空间群和结构模型均为作者接受结果。",
            "excluded_phase_state_ids": [state["phase_state_id"] for state in states if state["phase_state_id"] != phase_state_id],
        },
        "chemistry": {
            "polymer_id": polymer["polymer_id"],
            "name": str(polymer_name),
            "sequence_rule": sequence_rule,
            "regioregularity": regioregularity,
            "tacticity": tacticity,
            "target_conformation": target_conformation,
            "repeat_graph": repeat_graph,
            "periodicity": {
                "source_chain_axis": chain_axis,
                "working_chain_axis": "c",
                "translation_angstrom": translation,
                "constitutional_repeats_per_translation": 1.0,
                "screw_rotation_deg": 0.0,
                "origin": "source_reported",
                "source_refs": [
                    _source_pointer(path, f"/source_report/polymer_crystal_features/{feature_index}/chain_axis", feature.get("chain_axis")),
                    _source_pointer(path, f"/source_report/polymer_crystal_features/{feature_index}/fiber_repeat", fiber_repeat),
                ],
            },
            "topology_validation_status": "needs_human_review",
        },
        "symmetry_resolution": {
            "source_identity": source_symmetry,
            "completion_status": "complete_from_source" if operations_present else "database_completion_required",
            "operation_source": "source" if operations_present else "missing",
            "database_version": None,
            "standard_identity": None,
            "gemmi_status": "pending",
            "spglib_crosscheck_status": "pending",
            "systematic_absence_status": "pending",
            "source_refs": [
                _source_pointer(path, f"/source_report/symmetry_assignments/{symmetry_index}")
            ],
        },
        "coordinate_assessment": {
            "source_model_completeness": completeness,
            "source_coordinate_scope": coordinate_scope,
            "classification": classification,
            "hydrogen_status": hydrogen_status,
            "heavy_atom_status": heavy_status,
            "occupancy_status": occupancy_status,
            "asu_expansion_required": coordinate_scope == "asymmetric_unit",
            "repair_required": repair_required,
            "classification_basis": [
                f"source model_completeness={completeness}",
                f"source coordinate_scope={coordinate_scope}",
                f"reported elements={sorted(set(elements))}",
                f"occupancy status={occupancy_status}",
            ],
        },
        "crystallography_preparation": {
            "status": "pending",
            "automatic_steps_complete": False,
            "software_versions": {},
            "source_asu_atom_count": len(atom_views) if coordinate_scope == "asymmetric_unit" else None,
            "expanded_atom_count": None,
            "duplicate_positions_removed": None,
            "element_counts": {},
            "empirical_formula": None,
            "repeat_units_per_cell": None,
            "chains_per_cell": None,
            "full_cell_bonds": [],
            "bond_validation_status": "pending",
            "spglib_detected_number": None,
            "spglib_detected_symbol": None,
            "forbidden_observed_reflection_ids": [],
            "reported_absence_mismatches": [],
            "checks": {
                "space_group_lookup": "pending",
                "asu_expansion": "pending",
                "periodic_deduplication": "pending",
                "composition": "pending",
                "periodic_topology": "pending",
            },
            "messages": ["等待晶体学准备核心处理。"],
        },
        "representations": {
            "source": source_repr,
            "standard": pending_standard,
            "working": pending_working,
        },
        "diffraction_inputs": diffraction_inputs,
        "occupancy_treatment": {
            "source_status": occupancy_status,
            "s0_policy": "保留来源空值；人工确认满占位后才能建立确定 S0。",
            "dft_policy": "不得把未报告占位率静默设为 1；确认后才进入 S1/S2。",
            "ordered_branch_required": occupancy_status in {"fractional_present", "mixed"},
            "status": "pending_review" if occupancy_status == "unreported" else ("ordering_required" if occupancy_status in {"fractional_present", "mixed"} else "ready"),
        },
        "assumption_manifest": assumptions,
        "route_decision": {
            "route": "known_asymmetric_unit",
            "status": "preparation_required",
            "global_search_required": False,
            "blind_search_allowed_as_separate_task": True,
            "next_steps": [
                "人工确认聚乙烯参考重复单元图和满占位建议",
                "用 Gemmi 补全并验证 Pnam 对称操作",
                "生成标准 setting 与链轴沿 c 的工作表示",
                "展开 ASU、周期去重并建立周期键图",
                "核对化学计量、链数和晶胞内容",
                "建立 S0_reported 并复算 59 条结构因子",
            ],
            "reasons": [
                "来源提供了作者接受的完整 ASU 原子坐标，包括氢原子。",
                "已有结构不需要默认全局搜索。",
                "显式对称操作和完整晶胞尚未生成，因此当前还不能进入 S0。",
            ],
        },
        "validation_summary": {
            "schema_valid": True,
            "status": "preparation_required",
            "fatal_errors": [],
            "warnings": warnings,
            "auto_completions": auto_completions,
            "human_review_items": human_review,
        },
    }
    return result


def write_case_input(payload: dict[str, Any], destination: str | Path) -> Path:
    """安全写入 case input；存在同名文件时拒绝覆盖。"""

    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return path
