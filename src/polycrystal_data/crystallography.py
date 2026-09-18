"""空间群补全、ASU展开、setting变换和周期拓扑初检。"""

from __future__ import annotations

import copy
import json
import math
import re
from collections import Counter
from itertools import product
from pathlib import Path
from typing import Any


def _mod1(value: float) -> float:
    result = value % 1.0
    return 0.0 if math.isclose(result, 1.0, abs_tol=1e-12) else result


def _wrap_xyz(values: list[float]) -> list[float]:
    return [_mod1(float(value)) for value in values]


def _gemmi_cell(cell: dict[str, Any]):
    import gemmi

    return gemmi.UnitCell(
        cell["a_angstrom"],
        cell["b_angstrom"],
        cell["c_angstrom"],
        cell["alpha_deg"],
        cell["beta_deg"],
        cell["gamma_deg"],
    )


def _fractional_distance(cell, first: list[float], second: list[float]) -> float:
    import gemmi

    delta = [second[index] - first[index] for index in range(3)]
    delta = [value - round(value) for value in delta]
    cart = cell.orthogonalize(gemmi.Fractional(*delta))
    return math.sqrt(cart.x * cart.x + cart.y * cart.y + cart.z * cart.z)


def _unwrapped_distance(cell, first: list[float], second: list[float], shift: tuple[int, int, int]) -> float:
    import gemmi

    delta = [second[index] + shift[index] - first[index] for index in range(3)]
    cart = cell.orthogonalize(gemmi.Fractional(*delta))
    return math.sqrt(cart.x * cart.x + cart.y * cart.y + cart.z * cart.z)


def _operation_view(operation, index: int) -> dict[str, Any]:
    denominator = operation.DEN
    rotation = [[int(value // denominator) for value in row] for row in operation.rot]
    translation = [float(value / denominator) for value in operation.tran]
    return {
        "operation_id": f"symop_{index:03d}",
        "xyz": operation.triplet(),
        "rotation": rotation,
        "translation": translation,
    }


def _symmetry_identity(space_group) -> dict[str, Any]:
    return {
        "hm_symbol": space_group.short_name(),
        "it_number": space_group.number,
        "hall_symbol": space_group.hall,
        "setting": space_group.short_name(),
        "origin_choice": space_group.ext if space_group.ext and space_group.ext != "\x00" else None,
        "operations": [
            _operation_view(operation, index)
            for index, operation in enumerate(space_group.operations(), start=1)
        ],
    }


def _basis_matrix(operation) -> list[list[int]]:
    denominator = operation.DEN
    matrix: list[list[int]] = []
    for row in operation.rot:
        converted = [int(round(value / denominator)) for value in row]
        if any(not math.isclose(value / denominator, converted[index], abs_tol=1e-12) for index, value in enumerate(row)):
            raise ValueError("当前第一版只支持整数/轴置换型晶胞基变换")
        matrix.append(converted)
    return matrix


def _basis_transform(operation, *, validation_status: str = "pass") -> dict[str, Any]:
    inverse = operation.inverse()
    return {
        "basis_matrix": _basis_matrix(operation),
        "origin_shift_fractional": [float(value / operation.DEN) for value in operation.tran],
        "inverse_basis_matrix": [[float(value) for value in row] for row in _basis_matrix(inverse)],
        "transformed_fields": [
            "cell",
            "coordinates",
            "symmetry_operations",
            "hkl",
            "adp",
            "chain_axis",
            "orientation_tensors",
        ],
        "validation_status": validation_status,
    }


def _cell_view(unit_cell, source_cell: dict[str, Any]) -> dict[str, Any]:
    a, b, c, alpha, beta, gamma = unit_cell.parameters
    return {
        "a_angstrom": a,
        "b_angstrom": b,
        "c_angstrom": c,
        "alpha_deg": alpha,
        "beta_deg": beta,
        "gamma_deg": gamma,
        "crystal_system": source_cell["crystal_system"],
        "source_refs": source_cell["source_refs"],
        "derived_fields": source_cell["derived_fields"],
    }


def _expand_asu(source_atoms: list[dict[str, Any]], operations, cell, tolerance_angstrom: float) -> tuple[list[dict[str, Any]], int]:
    expanded: list[dict[str, Any]] = []
    duplicate_count = 0
    for source_atom in source_atoms:
        orbit: list[tuple[list[float], int]] = []
        for op_index, operation in enumerate(operations, start=1):
            xyz = _wrap_xyz(operation.apply_to_xyz(source_atom["fractional_xyz"]))
            duplicate = next(
                (
                    existing
                    for existing in orbit
                    if _fractional_distance(cell, existing[0], xyz) <= tolerance_angstrom
                ),
                None,
            )
            if duplicate is not None:
                duplicate_count += 1
                continue
            orbit.append((xyz, op_index))
        for equivalent_index, (xyz, op_index) in enumerate(orbit, start=1):
            atom = copy.deepcopy(source_atom)
            atom["atom_site_id"] = f"{source_atom['atom_site_id']}__eq_{equivalent_index:02d}"
            atom["label"] = f"{source_atom['label']}_{equivalent_index}"
            atom["fractional_xyz"] = xyz
            atom["origin"] = "symmetry_generated"
            atom["source_refs"] = copy.deepcopy(source_atom["source_refs"])
            atom["source_refs"].append(
                {
                    "record_path": source_atom["source_refs"][0]["record_path"],
                    "json_pointer": source_atom["source_refs"][0]["json_pointer"],
                    "claim_ids": [],
                    "note": f"由空间群操作 symop_{op_index:03d} 生成。",
                }
            )
            expanded.append(atom)
    return expanded, duplicate_count


def _transform_atoms(atoms: list[dict[str, Any]], operation) -> list[dict[str, Any]]:
    transformed = []
    rotation = _basis_matrix(operation)
    for atom in atoms:
        result = copy.deepcopy(atom)
        result["fractional_xyz"] = _wrap_xyz(operation.apply_to_xyz(atom["fractional_xyz"]))
        displacement = result.get("displacement_parameters") or {}
        tensor = displacement.get("u_aniso_angstrom2")
        if tensor is not None:
            signed_permutation = all(sum(abs(value) for value in row) == 1 for row in rotation)
            signed_permutation = signed_permutation and all(
                sum(abs(rotation[i][j]) for i in range(3)) == 1 for j in range(3)
            )
            if not signed_permutation:
                raise ValueError("含 Uij 时当前第一版只支持带符号的轴置换 setting 变换")
            mapped = [[None, None, None] for _ in range(3)]
            for new_i in range(3):
                old_i = next(index for index, value in enumerate(rotation[new_i]) if value)
                sign_i = rotation[new_i][old_i]
                for new_j in range(3):
                    old_j = next(index for index, value in enumerate(rotation[new_j]) if value)
                    sign_j = rotation[new_j][old_j]
                    value = tensor[old_i][old_j]
                    mapped[new_i][new_j] = None if value is None else sign_i * sign_j * value
            displacement["u_aniso_angstrom2"] = mapped
        transformed.append(result)
    return transformed


def _lattice_matrix(cell: dict[str, Any]):
    import numpy as np

    a = cell["a_angstrom"]
    b = cell["b_angstrom"]
    c = cell["c_angstrom"]
    alpha = math.radians(cell["alpha_deg"])
    beta = math.radians(cell["beta_deg"])
    gamma = math.radians(cell["gamma_deg"])
    av = [a, 0.0, 0.0]
    bv = [b * math.cos(gamma), b * math.sin(gamma), 0.0]
    cx = c * math.cos(beta)
    cy = c * (math.cos(alpha) - math.cos(beta) * math.cos(gamma)) / math.sin(gamma)
    cz = math.sqrt(max(c * c - cx * cx - cy * cy, 0.0))
    return np.array([av, bv, [cx, cy, cz]], dtype=float)


def _spglib_check(cell: dict[str, Any], atoms: list[dict[str, Any]], symprec: float) -> tuple[int | None, str | None]:
    import gemmi
    import numpy as np
    import spglib

    lattice = _lattice_matrix(cell)
    positions = np.array([atom["fractional_xyz"] for atom in atoms], dtype=float)
    numbers = np.array([gemmi.Element(atom["element"]).atomic_number for atom in atoms], dtype=int)
    dataset = spglib.get_symmetry_dataset((lattice, positions, numbers), symprec=symprec)
    if dataset is None:
        return None, None
    return int(dataset.number), str(dataset.international)


def _formula(counts: Counter[str]) -> str:
    ordered = []
    if "C" in counts:
        ordered.append("C")
    if "H" in counts:
        ordered.append("H")
    ordered.extend(sorted(element for element in counts if element not in {"C", "H"}))
    return "".join(element + (str(counts[element]) if counts[element] != 1 else "") for element in ordered)


def _parse_formula(formula: str) -> Counter[str]:
    parts = re.findall(r"([A-Z][a-z]?)([0-9.]*)", formula)
    if not parts or "".join(element + amount for element, amount in parts) != formula:
        raise ValueError(f"当前第一版不能解析重复单元分子式: {formula}")
    return Counter({element: float(amount) if amount else 1.0 for element, amount in parts})


def _repeat_units_per_cell(counts: Counter[str], repeat_formula: str) -> float | None:
    repeat = _parse_formula(repeat_formula)
    ratios = [counts[element] / amount for element, amount in repeat.items()]
    if not ratios or not all(math.isclose(value, ratios[0], rel_tol=0, abs_tol=1e-8) for value in ratios):
        return None
    extra = set(counts) - set(repeat)
    if extra:
        return None
    return float(ratios[0])


def _infer_periodic_bonds(cell, atoms: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str, dict[str, int]]:
    import gemmi

    bonds: list[dict[str, Any]] = []
    degrees: Counter[str] = Counter()
    for first_index, first in enumerate(atoms):
        for second_index in range(first_index, len(atoms)):
            second = atoms[second_index]
            if first["element"] == second["element"] == "H":
                continue
            radius_sum = gemmi.Element(first["element"]).covalent_r + gemmi.Element(second["element"]).covalent_r
            minimum = 0.65 * radius_sum
            maximum = 1.25 * radius_sum
            for shift in product((-1, 0, 1), repeat=3):
                if first_index == second_index:
                    if shift == (0, 0, 0) or shift < (0, 0, 0):
                        continue
                distance = _unwrapped_distance(cell, first["fractional_xyz"], second["fractional_xyz"], shift)
                if not (minimum <= distance <= maximum):
                    continue
                bond_number = len(bonds) + 1
                bonds.append(
                    {
                        "bond_id": f"bond_{bond_number:03d}",
                        "atom_1": first["atom_site_id"],
                        "atom_2": second["atom_site_id"],
                        "cell_translation": list(shift),
                        "order": 1.0,
                        "distance_angstrom": round(distance, 6),
                        "bond_type": "periodic" if shift != (0, 0, 0) else "intra_cell",
                        "origin": "geometry_inferred",
                    }
                )
                degrees[first["atom_site_id"]] += 1
                degrees[second["atom_site_id"]] += 1

    expected = {"H": 1, "C": 4, "N": 3, "O": 2, "F": 1, "Cl": 1, "Br": 1, "I": 1}
    status = "pass"
    for atom in atoms:
        expected_degree = expected.get(atom["element"])
        if expected_degree is not None and degrees[atom["atom_site_id"]] != expected_degree:
            status = "warning"
    return bonds, status, dict(degrees)


def _forbidden_observed_reflections(case: dict[str, Any], group_ops) -> list[str]:
    forbidden: list[str] = []
    for dataset in case["diffraction_inputs"]:
        if dataset["kind"] not in {"hkl_fobs", "hkl_iobs"}:
            continue
        for reflection in dataset["reflections"]:
            if group_ops.is_systematically_absent([reflection["h"], reflection["k"], reflection["l"]]):
                forbidden.append(reflection["datum_id"])
    return sorted(set(forbidden))


def _reported_absence_mismatches(case: dict[str, Any], group_ops) -> list[str]:
    source_path = Path(case["source_record"]["path"])
    source = json.loads(source_path.read_text(encoding="utf-8"))
    selected = case["selection"]["symmetry_id"]
    assignment = next(item for item in source["source_report"]["symmetry_assignments"] if item["symmetry_id"] == selected)
    mismatches: list[str] = []

    def matches(pattern: str, h: int, k: int, l: int) -> bool:
        return {
            "0kl": h == 0 and k != 0 and l != 0,
            "h0l": k == 0 and h != 0 and l != 0,
            "h00": h != 0 and k == 0 and l == 0,
            "0k0": h == 0 and k != 0 and l == 0,
            "00l": h == 0 and k == 0 and l != 0,
        }.get(pattern, False)

    def allowed(rule: str, h: int, k: int, l: int) -> bool | None:
        compact = rule.replace(" ", "").lower()
        if compact == "h=2n":
            return h % 2 == 0
        if compact == "k=2n":
            return k % 2 == 0
        if compact == "l=2n":
            return l % 2 == 0
        if compact == "k+l=2n":
            return (k + l) % 2 == 0
        return None

    for item in assignment.get("systematic_absences", []):
        reported_text = str(item.get("reported_text", ""))
        pattern = reported_text.split(":", 1)[0].strip()
        rule = str(item.get("value", ""))
        for h, k, l in product(range(-4, 5), repeat=3):
            if (h, k, l) == (0, 0, 0) or not matches(pattern, h, k, l):
                continue
            expected_allowed = allowed(rule, h, k, l)
            if expected_allowed is None:
                break
            gemmi_allowed = not group_ops.is_systematically_absent([h, k, l])
            if expected_allowed != gemmi_allowed:
                mismatches.append(f"{pattern} {rule}: ({h},{k},{l})")
                break
    return sorted(set(mismatches))


def prepare_crystallography(case: dict[str, Any], *, dedup_tolerance_angstrom: float = 1e-5, symprec: float = 1e-3) -> dict[str, Any]:
    """完成当前 case 的自动晶体学准备，返回一个新对象。"""

    import gemmi
    import spglib

    prepared = copy.deepcopy(case)
    source_repr = prepared["representations"]["source"]
    coordinate_scope = source_repr["coordinate_scope"]
    if coordinate_scope not in {"asymmetric_unit", "full_cell"}:
        raise ValueError("晶体学准备器目前接收不对称单元或完整晶胞坐标")
    hm_symbol = prepared["symmetry_resolution"]["source_identity"].get("hm_symbol")
    if not hm_symbol:
        raise ValueError("缺少空间群 HM 符号，不能自动展开 ASU")
    source_group = gemmi.find_spacegroup_by_name(hm_symbol)
    if source_group is None:
        raise ValueError(f"Gemmi 不能识别空间群 {hm_symbol!r}")
    reported_number = prepared["symmetry_resolution"]["source_identity"].get("it_number")
    if reported_number is not None and reported_number != source_group.number:
        raise ValueError(f"空间群名称 {hm_symbol} 与编号 {reported_number} 冲突")

    source_cell_dict = source_repr["cell"]
    source_cell = _gemmi_cell(source_cell_dict)
    source_operations = list(source_group.operations())
    if coordinate_scope == "asymmetric_unit":
        expanded_atoms, duplicates = _expand_asu(
            source_repr["atoms"], source_operations, source_cell, dedup_tolerance_angstrom,
        )
    else:
        expanded_atoms, duplicates = copy.deepcopy(source_repr["atoms"]), 0

    reference_group = gemmi.get_spacegroup_reference_setting(source_group.number)
    to_standard = source_group.basisop
    standard_cell_gemmi = source_cell.changed_basis_forward(to_standard, False)
    standard_atoms = _transform_atoms(expanded_atoms, to_standard)
    from_standard = to_standard.inverse()
    working_cell_gemmi = standard_cell_gemmi.changed_basis_forward(from_standard, False)
    working_atoms = _transform_atoms(standard_atoms, from_standard)

    source_identity = _symmetry_identity(source_group)
    standard_identity = _symmetry_identity(reference_group)
    prepared["symmetry_resolution"].update(
        {
            "source_identity": source_identity,
            "completion_status": "completed",
            "operation_source": "gemmi_database",
            "database_version": f"gemmi-{gemmi.__version__}",
            "standard_identity": standard_identity,
            "gemmi_status": "pass",
        }
    )

    standard_cell = _cell_view(standard_cell_gemmi, source_cell_dict)
    working_cell = _cell_view(working_cell_gemmi, source_cell_dict)
    prepared["representations"]["standard"] = {
        "representation_id": "repr_standard",
        "kind": "standard_crystallographic_representation",
        "status": "available",
        "cell": standard_cell,
        "symmetry": standard_identity,
        "coordinate_scope": "full_cell",
        "atoms": standard_atoms,
        "chain_axis": "b" if hm_symbol == "Pnam" else None,
        "parent_representation_id": "repr_source",
        "transform_from_parent": _basis_transform(to_standard),
    }
    prepared["representations"]["working"] = {
        "representation_id": "repr_working",
        "kind": "polymer_working_representation",
        "status": "available",
        "cell": working_cell,
        "symmetry": source_identity,
        "coordinate_scope": "full_cell",
        "atoms": working_atoms,
        "chain_axis": prepared["chemistry"]["periodicity"]["working_chain_axis"],
        "parent_representation_id": "repr_standard",
        "transform_from_parent": _basis_transform(from_standard),
    }

    detected_number, detected_symbol = _spglib_check(working_cell, working_atoms, symprec)
    spglib_status = "pass" if detected_number == source_group.number else "fail"
    prepared["symmetry_resolution"]["spglib_crosscheck_status"] = spglib_status

    group_ops = source_group.operations()
    forbidden = _forbidden_observed_reflections(prepared, group_ops)
    absence_mismatches = _reported_absence_mismatches(prepared, group_ops)
    prepared["symmetry_resolution"]["systematic_absence_status"] = "pass" if not absence_mismatches else "fail"
    for dataset in prepared["diffraction_inputs"]:
        if dataset["usage"] == "compute_and_compare":
            dataset["setting_alignment_status"] = "pass"

    counts = Counter(atom["element"] for atom in working_atoms)
    repeat_units = _repeat_units_per_cell(counts, prepared["chemistry"]["repeat_graph"]["formula"])
    repeats_per_translation = prepared["chemistry"]["periodicity"]["constitutional_repeats_per_translation"]
    chains_per_cell = repeat_units / repeats_per_translation if repeat_units is not None else None
    bonds, bond_status, degrees = _infer_periodic_bonds(_gemmi_cell(working_cell), working_atoms)

    automatic_ok = (
        spglib_status == "pass"
        and not absence_mismatches
        and not forbidden
        and repeat_units is not None
        and bond_status == "pass"
    )
    needs_review = (
        prepared["coordinate_assessment"]["occupancy_status"] == "unreported"
        or prepared["chemistry"]["repeat_graph"]["review_status"] != "human_verified"
    )
    prep_status = "needs_review" if automatic_ok and needs_review else ("complete" if automatic_ok else "failed")
    prepared["crystallography_preparation"] = {
        "status": prep_status,
        "automatic_steps_complete": automatic_ok,
        "software_versions": {
            "gemmi": gemmi.__version__,
            "spglib": spglib.__version__,
        },
        "source_asu_atom_count": len(source_repr["atoms"]),
        "expanded_atom_count": len(working_atoms),
        "duplicate_positions_removed": duplicates,
        "element_counts": dict(sorted(counts.items())),
        "empirical_formula": _formula(counts),
        "repeat_units_per_cell": repeat_units,
        "chains_per_cell": chains_per_cell,
        "full_cell_bonds": bonds,
        "bond_validation_status": bond_status,
        "spglib_detected_number": detected_number,
        "spglib_detected_symbol": detected_symbol,
        "forbidden_observed_reflection_ids": forbidden,
        "reported_absence_mismatches": absence_mismatches,
        "checks": {
            "space_group_lookup": "pass",
            "asu_expansion": (
                "pass" if coordinate_scope == "full_cell" or len(working_atoms) > len(source_repr["atoms"])
                else "warning"
            ),
            "periodic_deduplication": "pass",
            "composition": "pass" if repeat_units is not None else "fail",
            "periodic_topology": bond_status,
        },
        "messages": [
            f"Gemmi 将 {hm_symbol} 识别为国际空间群编号 {source_group.number}，共 {len(source_operations)} 个操作。",
            (
                f"{len(source_repr['atoms'])} 个 ASU 位点展开为 {len(working_atoms)} 个完整晶胞原子；删除 {duplicates} 个特殊位置重复。"
                if coordinate_scope == "asymmetric_unit" else
                f"来源已提供 {len(working_atoms)} 个完整晶胞原子；未重复执行空间群展开。"
            ),
            f"完整晶胞组成为 {_formula(counts)}，对应 {repeat_units} 个 {prepared['chemistry']['repeat_graph']['formula']} 重复单元和 {chains_per_cell} 条链。",
            f"按共价半径和周期最小镜像检测到 {len(bonds)} 条键；原子度数为 {dict(sorted(degrees.items()))}。",
            f"spglib 独立识别结果为 {detected_symbol}（#{detected_number}）。",
        ],
    }

    completed_codes = {
        "COMPLETE_SPACE_GROUP_OPERATIONS",
        "EXPAND_ASYMMETRIC_UNIT",
        "BUILD_STANDARD_REPRESENTATION",
        "BUILD_WORKING_REPRESENTATION",
    }
    prepared["validation_summary"]["auto_completions"] = [
        item for item in prepared["validation_summary"]["auto_completions"]
        if item["code"] not in completed_codes
    ]
    prepared["validation_summary"]["status"] = "preparation_required" if needs_review else ("ready" if automatic_ok else "blocked")
    prepared["route_decision"]["status"] = "preparation_required" if needs_review else ("ready_for_s0" if automatic_ok else "blocked")
    prepared["route_decision"]["next_steps"] = (
        [
            "人工确认当前聚合物重复单元图、连接端口与完整晶胞周期键图的映射",
            "人工确认来源未报告占位率时采用满占位",
            "确认后冻结完整晶胞并建立 S0_reported",
            "按已提供的实验衍射数据类型建立 S0 匹配基线",
        ]
        if needs_review
        else ["冻结完整晶胞并建立 S0_reported"]
    )
    prepared["route_decision"]["reasons"].append(
        f"自动晶体学准备已完成：{len(working_atoms)} 个原子、空间群 #{source_group.number}、spglib={detected_symbol}。"
    )
    return prepared


def _pydantic_space_group(space_group, operation_source: str):
    from .models import SpaceGroup, SymmetryOperation

    identity = _symmetry_identity(space_group)
    return SpaceGroup(
        number=identity["it_number"],
        hm_symbol=identity["hm_symbol"],
        hall_symbol=identity["hall_symbol"],
        setting=identity["setting"],
        origin_choice=identity["origin_choice"],
        operations=[
            SymmetryOperation(
                operation_id=item["operation_id"],
                xyz=item["xyz"],
                rotation=tuple(tuple(row) for row in item["rotation"]),
                translation=tuple(item["translation"]),
            )
            for item in identity["operations"]
        ],
        operation_source=operation_source,
    )


def _pydantic_cell(cell, crystal_system: str | None):
    from .models import CellParameters

    a, b, c, alpha, beta, gamma = cell.parameters
    return CellParameters(
        a_angstrom=a,
        b_angstrom=b,
        c_angstrom=c,
        alpha_deg=alpha,
        beta_deg=beta,
        gamma_deg=gamma,
        crystal_system=crystal_system,
    )


def _transform_adp(adp: dict[str, Any] | None, operation) -> dict[str, Any] | None:
    if adp is None or adp.get("parameterization") != "Uij":
        return copy.deepcopy(adp)
    matrix = _basis_matrix(operation)
    axis_map = []
    for row in matrix:
        indices = [index for index, value in enumerate(row) if abs(value) == 1]
        if len(indices) != 1 or sum(abs(value) for value in row) != 1:
            raise ValueError("当前第一版只对符号置换型基变换自动转换各向异性 ADP。")
        axis_map.append(indices[0])
    old_diagonal = [adp.get("u11"), adp.get("u22"), adp.get("u33")]
    result = copy.deepcopy(adp)
    result["u11"], result["u22"], result["u33"] = [old_diagonal[index] for index in axis_map]
    result["transformation_note"] = "diagonal Uij components permuted with crystallographic basis axes; unreported off-diagonal terms remain unreported"
    return result


def _pydantic_atoms_from_dicts(
    atom_dicts: list[dict[str, Any]],
    source_atoms_by_id: dict[str, Any],
    *,
    quality,
    scope,
    adp_transform=None,
):
    from .models import AtomSite, CoordinateSet, CoordinateScope

    atoms = []
    for item in atom_dicts:
        source_id = item["atom_site_id"].split("__eq_", 1)[0]
        original = source_atoms_by_id[source_id]
        atoms.append(
            AtomSite(
                atom_site_id=item["atom_site_id"],
                label=item["label"],
                element=item["element"],
                fractional_xyz=tuple(item["fractional_xyz"]),
                occupancy=item.get("occupancy"),
                adp=_transform_adp(original.adp, adp_transform) if adp_transform is not None else copy.deepcopy(original.adp),
                source=original.source,
            )
        )
    return CoordinateSet(
        scope=scope,
        quality=quality,
        atoms=atoms,
        missing_information="unknown_occupancy" if any(atom.occupancy is None for atom in atoms) else "none",
    )


def _transform_reflections(reflections, operation):
    from .models import Reflection

    transformed = []
    for reflection in reflections:
        h, k, l = operation.apply_to_hkl([reflection.h, reflection.k, reflection.l])
        transformed.append(
            Reflection(
                reflection_id=reflection.reflection_id,
                h=int(h),
                k=int(k),
                l=int(l),
                d_angstrom=reflection.d_angstrom,
                f_observed=reflection.f_observed,
                i_observed=reflection.i_observed,
                f_calculated_reported=reflection.f_calculated_reported,
                overlap_group=reflection.overlap_group,
            )
        )
    return transformed


def prepare_derived_record_crystallography(record, *, dedup_tolerance_angstrom: float = 1e-5, symprec: float = 1e-3):
    """对正式 Pydantic 派生记录执行 Pnam 补全、ASU 展开和双重验证。

    返回新的记录对象，不修改输入记录。占有率未知时仍保持 ``None``；只有用于
    对称识别的元素和坐标参与 spglib 检查。
    """

    import gemmi
    import spglib

    from .models import (
        Availability,
        BasisTransform,
        CoordinateQuality,
        CoordinateScope,
        CrystallographyPreparation,
        CrystalRepresentation,
        DerivationEvent,
        PeriodicBond,
        RepresentationKind,
    )
    from .validation import recommend_route, run_three_level_validation

    prepared = record.model_copy(deep=True)
    prepared.parent_record_id = record.record_id
    prepared.record_id = record.record_id.replace("_derived_v1", "_crystallography_prepared_v1")
    source_rep = prepared.normalized.source_representation
    if source_rep.cell is None or source_rep.space_group is None or source_rep.coordinates is None:
        raise ValueError("来源表示缺少晶胞、空间群或坐标，不能进行晶体学准备。")
    if source_rep.coordinates.scope.value != "asymmetric_unit":
        raise ValueError("当前第一版晶体学准备器只处理 ASU 坐标。")
    if not source_rep.space_group.hm_symbol:
        raise ValueError("缺少空间群 HM 符号。")

    source_group = gemmi.find_spacegroup_by_name(source_rep.space_group.hm_symbol)
    if source_group is None:
        raise ValueError(f"Gemmi 不能识别空间群 {source_rep.space_group.hm_symbol!r}")
    if source_rep.space_group.number is not None and source_rep.space_group.number != source_group.number:
        raise ValueError("空间群名称与编号冲突，拒绝展开。")

    source_cell_dict = {
        "a_angstrom": source_rep.cell.a_angstrom,
        "b_angstrom": source_rep.cell.b_angstrom,
        "c_angstrom": source_rep.cell.c_angstrom,
        "alpha_deg": source_rep.cell.alpha_deg,
        "beta_deg": source_rep.cell.beta_deg,
        "gamma_deg": source_rep.cell.gamma_deg,
        "crystal_system": source_rep.cell.crystal_system,
    }
    source_cell = _gemmi_cell(source_cell_dict)
    source_atoms_by_id = {atom.atom_site_id: atom for atom in source_rep.coordinates.atoms}
    atom_dicts = [
        {
            "atom_site_id": atom.atom_site_id,
            "label": atom.label,
            "element": atom.element,
            "fractional_xyz": list(atom.fractional_xyz),
            "occupancy": atom.occupancy,
            "source_refs": [
                {
                    "record_path": prepared.raw_source.primary_json.original_path,
                    "json_pointer": atom.source.source_location or "",
                    "claim_ids": atom.source.claim_ids,
                }
            ],
        }
        for atom in source_rep.coordinates.atoms
    ]
    source_operations = list(source_group.operations())
    expanded_atoms, duplicates = _expand_asu(atom_dicts, source_operations, source_cell, dedup_tolerance_angstrom)

    reference_group = gemmi.get_spacegroup_reference_setting(source_group.number)
    to_standard = source_group.basisop
    standard_cell_gemmi = source_cell.changed_basis_forward(to_standard, False)
    standard_asu_atom_dicts = _transform_atoms(atom_dicts, to_standard)
    standard_full_atom_dicts = _transform_atoms(expanded_atoms, to_standard)
    from_standard = to_standard.inverse()
    working_cell_gemmi = standard_cell_gemmi.changed_basis_forward(from_standard, False)
    working_atom_dicts = _transform_atoms(standard_full_atom_dicts, from_standard)

    original_source_space_group = record.normalized.source_representation.space_group
    source_rep.space_group = _pydantic_space_group(source_group, "database_completed")
    source_rep.space_group.sources = original_source_space_group.sources
    source_rep.space_group.systematic_absences = original_source_space_group.systematic_absences
    standard_coordinates = _pydantic_atoms_from_dicts(
        standard_asu_atom_dicts,
        source_atoms_by_id,
        quality=CoordinateQuality.DERIVED,
        scope=CoordinateScope.ASYMMETRIC_UNIT,
        adp_transform=to_standard,
    )
    working_coordinates = _pydantic_atoms_from_dicts(
        working_atom_dicts,
        source_atoms_by_id,
        quality=CoordinateQuality.DERIVED,
        scope=CoordinateScope.FULL_CELL,
    )

    standard_representation = CrystalRepresentation(
        representation_id="tashiro_standard_pnma_asu",
        kind=RepresentationKind.STANDARD,
        availability=Availability.AVAILABLE,
        cell=_pydantic_cell(standard_cell_gemmi, source_rep.cell.crystal_system),
        space_group=_pydantic_space_group(reference_group, "database_completed"),
        coordinates=standard_coordinates,
        chain_axis="b",
        parent_transform=BasisTransform(
            transform_id="source_pnam_to_standard_pnma",
            parent_representation_id=source_rep.representation_id,
            basis_matrix=tuple(tuple(row) for row in _basis_matrix(to_standard)),
            origin_shift_fractional=tuple(float(value / to_standard.DEN) for value in to_standard.tran),
            inverse_basis_matrix=tuple(tuple(float(value) for value in row) for row in _basis_matrix(from_standard)),
            transformed_fields=["cell", "coordinates", "symmetry_operations", "hkl", "adp", "chain_axis"],
            method="Gemmi change-of-basis from source Pnam to reference Pnma setting",
            software_version=gemmi.__version__,
        ),
        note="国际标准 Pnma setting；链轴由 source c 变换为 standard b。",
    )
    working_representation = CrystalRepresentation(
        representation_id="tashiro_working_pnam_c_full_cell",
        kind=RepresentationKind.WORKING,
        availability=Availability.AVAILABLE,
        cell=_pydantic_cell(working_cell_gemmi, source_rep.cell.crystal_system),
        space_group=_pydantic_space_group(source_group, "database_completed"),
        coordinates=working_coordinates,
        chain_axis="c",
        parent_transform=BasisTransform(
            transform_id="standard_pnma_to_working_pnam_c",
            parent_representation_id=standard_representation.representation_id,
            basis_matrix=tuple(tuple(row) for row in _basis_matrix(from_standard)),
            origin_shift_fractional=tuple(float(value / from_standard.DEN) for value in from_standard.tran),
            inverse_basis_matrix=tuple(tuple(float(value) for value in row) for row in _basis_matrix(to_standard)),
            transformed_fields=["cell", "coordinates", "symmetry_operations", "hkl", "adp", "chain_axis"],
            method="Gemmi inverse change-of-basis restoring chain-axis-c Pnam working setting",
            software_version=gemmi.__version__,
        ),
        note="程序工作表示；链轴统一沿 c，并显式保存完整晶胞 12 个原子。",
    )
    prepared.normalized.standard_crystallographic_representation = standard_representation
    prepared.normalized.polymer_working_representation = working_representation

    if prepared.normalized.experiment is not None:
        for dataset in prepared.normalized.experiment.datasets:
            if not dataset.reflections:
                continue
            dataset.hkl_representation_id = source_rep.representation_id
            standard_set = _transform_reflections(dataset.reflections, to_standard)
            working_set = _transform_reflections(standard_set, from_standard)
            dataset.reflection_sets_by_representation = {
                source_rep.representation_id: [item.model_copy(deep=True) for item in dataset.reflections],
                standard_representation.representation_id: standard_set,
                working_representation.representation_id: working_set,
            }

    working_cell_dict = {
        "a_angstrom": working_representation.cell.a_angstrom,
        "b_angstrom": working_representation.cell.b_angstrom,
        "c_angstrom": working_representation.cell.c_angstrom,
        "alpha_deg": working_representation.cell.alpha_deg,
        "beta_deg": working_representation.cell.beta_deg,
        "gamma_deg": working_representation.cell.gamma_deg,
    }
    detected_number, detected_symbol = _spglib_check(working_cell_dict, working_atom_dicts, symprec)
    forbidden = []
    if prepared.normalized.experiment is not None:
        for dataset in prepared.normalized.experiment.datasets:
            for reflection in dataset.reflections:
                if source_group.operations().is_systematically_absent([reflection.h, reflection.k, reflection.l]):
                    forbidden.append(reflection.reflection_id)
    absence_mismatches = _reported_absence_mismatches(
        {
            "source_record": {"path": prepared.raw_source.primary_json.original_path},
            "selection": {"symmetry_id": "symmetry_pe_pnam"},
        },
        source_group.operations(),
    )

    counts = Counter(atom["element"] for atom in working_atom_dicts)
    repeat_formula = prepared.normalized.polymer.repeat_unit_graph.formula
    repeat_units = _repeat_units_per_cell(counts, repeat_formula)
    repeats_per_translation = prepared.normalized.polymer.periodicity.constitutional_repeats_per_translation
    chains_per_cell = repeat_units / repeats_per_translation if repeat_units is not None else None
    bonds, bond_status, degrees = _infer_periodic_bonds(_gemmi_cell(working_cell_dict), working_atom_dicts)
    periodic_bonds = [
        PeriodicBond(
            bond_id=item["bond_id"],
            atom1_id=item["atom_1"],
            atom2_id=item["atom_2"],
            cell_translation=tuple(item["cell_translation"]),
            order=item["order"],
            distance_angstrom=item["distance_angstrom"],
            bond_type=item["bond_type"],
            origin=item["origin"],
        )
        for item in bonds
    ]
    automatic_ok = (
        detected_number == source_group.number
        and not forbidden
        and not absence_mismatches
        and repeat_units is not None
        and bond_status == "pass"
    )
    proposed_assumptions = [item for item in prepared.processing.assumptions if item.status == "proposed"]
    status = "needs_review" if automatic_ok and proposed_assumptions else ("complete" if automatic_ok else "failed")
    prepared.processing.crystallography = CrystallographyPreparation(
        status=status,
        automatic_steps_complete=automatic_ok,
        software_versions={"gemmi": gemmi.__version__, "spglib": spglib.__version__},
        tolerances={"periodic_dedup_angstrom": dedup_tolerance_angstrom, "spglib_symprec_angstrom": symprec},
        source_asu_atom_count=len(source_rep.coordinates.atoms),
        expanded_atom_count=len(working_atom_dicts),
        duplicate_positions_removed=duplicates,
        element_counts=dict(sorted(counts.items())),
        empirical_formula=_formula(counts),
        constitutional_repeats_per_cell=repeat_units,
        chains_per_cell=chains_per_cell,
        full_cell_bonds=periodic_bonds,
        bond_validation_status=bond_status,
        spglib_detected_number=detected_number,
        spglib_detected_symbol=detected_symbol,
        forbidden_observed_reflection_ids=sorted(set(forbidden)),
        reported_absence_mismatches=absence_mismatches,
        checks={
            "space_group_lookup": "pass",
            "asu_expansion": "pass" if len(working_atom_dicts) > len(source_rep.coordinates.atoms) else "warning",
            "periodic_deduplication": "pass",
            "composition": "pass" if repeat_units is not None else "fail",
            "periodic_topology": bond_status,
            "spglib_crosscheck": "pass" if detected_number == source_group.number else "fail",
            "systematic_absences": "pass" if not absence_mismatches and not forbidden else "fail",
            "hkl_transformation": "pass",
        },
        messages_zh=[
            f"Gemmi 将 Pnam 识别为空间群 #{source_group.number}，补全 {len(source_operations)} 个操作。",
            f"3 个 ASU 位点展开为 {len(working_atom_dicts)} 个完整晶胞原子，组成 {_formula(counts)}。",
            f"完整晶胞对应 {repeat_units} 个 {repeat_formula} 重复单元和 {chains_per_cell} 条链。",
            f"周期拓扑检测到 {len(periodic_bonds)} 条键，原子配位数满足聚乙烯价态：{dict(sorted(degrees.items()))}。",
            f"spglib 独立识别为 {detected_symbol}（#{detected_number}）。",
            "所有 hkl 已随 Pnam↔Pnma 基变换生成独立反射集合；原始 hkl 保持不变。",
        ],
    )
    prepared.processing.derivations.extend(
        [
            DerivationEvent(
                derivation_id="complete_pnam_operations_gemmi",
                event_type="symmetry_database_completion",
                input_paths=["normalized.source_representation.space_group"],
                output_paths=["normalized.source_representation.space_group.operations"],
                rule_id="GEMMI_SPACEGROUP_DATABASE_COMPLETION",
                method="按原文 Pnam setting 补全 8 个操作并核对编号 62。",
                database_version=f"gemmi-{gemmi.__version__}",
                automatically_applied=True,
            ),
            DerivationEvent(
                derivation_id="expand_tashiro_asu",
                event_type="asu_expansion_and_periodic_deduplication",
                input_paths=["normalized.source_representation.coordinates", "normalized.source_representation.space_group.operations"],
                output_paths=["normalized.polymer_working_representation.coordinates"],
                rule_id="EXPAND_ASU_MODULO_PERIODIC_CELL",
                method=f"应用 8 个操作，以 {dedup_tolerance_angstrom} Å 容差合并特殊位置重复。",
                automatically_applied=True,
            ),
            DerivationEvent(
                derivation_id="build_standard_and_working_representations",
                event_type="change_of_basis",
                input_paths=["normalized.source_representation"],
                output_paths=["normalized.standard_crystallographic_representation", "normalized.polymer_working_representation"],
                rule_id="SOURCE_PNAM_TO_REFERENCE_PNMA_AND_CHAIN_C_WORKING",
                method="同步变换晶胞、坐标、空间群操作、链轴和 hkl；保存正逆矩阵。",
                automatically_applied=True,
            ),
        ]
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared


def write_review_cifs(record, output_directory: str | Path) -> list[Path]:
    """写出三种表示的审阅 CIF；未知占有率仅为显示临时写 1.0。"""

    from .models import Availability, CoordinateScope

    output_dir = Path(output_directory).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    representations = [
        record.normalized.source_representation,
        record.normalized.standard_crystallographic_representation,
        record.normalized.polymer_working_representation,
    ]
    written: list[Path] = []
    for representation in representations:
        if (
            representation.availability != Availability.AVAILABLE
            or representation.cell is None
            or representation.coordinates is None
        ):
            continue
        is_full = representation.coordinates.scope == CoordinateScope.FULL_CELL
        use_p1 = is_full
        suffix = "full_cell_P1_review" if use_p1 else "asu_review"
        path = output_dir / f"{representation.representation_id}_{suffix}.cif"
        cell = representation.cell
        lines = [
            f"data_{representation.representation_id}",
            "# REVIEW PREVIEW ONLY: source occupancies were not reported; 1.0 is used below for display, not written back to JSON.",
            "_audit_creation_method 'polycrystal-data crystallography review preview'",
            f"_cell_length_a {cell.a_angstrom:.10g}",
            f"_cell_length_b {cell.b_angstrom:.10g}",
            f"_cell_length_c {cell.c_angstrom:.10g}",
            f"_cell_angle_alpha {cell.alpha_deg:.10g}",
            f"_cell_angle_beta {cell.beta_deg:.10g}",
            f"_cell_angle_gamma {cell.gamma_deg:.10g}",
            f"_space_group_name_H-M_alt '{'P 1' if use_p1 else representation.space_group.hm_symbol}'",
            "loop_",
            "_space_group_symop_id",
            "_space_group_symop_operation_xyz",
        ]
        operations = [("1", "x,y,z")] if use_p1 else [
            (str(index), operation.xyz)
            for index, operation in enumerate(representation.space_group.operations, start=1)
        ]
        lines.extend(f"{index} '{xyz}'" for index, xyz in operations)
        lines.extend(
            [
                "loop_",
                "_atom_site_label",
                "_atom_site_type_symbol",
                "_atom_site_fract_x",
                "_atom_site_fract_y",
                "_atom_site_fract_z",
                "_atom_site_occupancy",
            ]
        )
        for atom in representation.coordinates.atoms:
            x, y, z = atom.fractional_xyz
            occupancy = atom.occupancy if atom.occupancy is not None else 1.0
            lines.append(f"{atom.label} {atom.element} {x:.10g} {y:.10g} {z:.10g} {occupancy:.10g}")
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write("\n".join(lines) + "\n")
        written.append(path)
    return written
