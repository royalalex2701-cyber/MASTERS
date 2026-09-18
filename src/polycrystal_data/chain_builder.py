"""Auditable periodic-chain templates and rigid-chain packing baselines."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

import gemmi
from jsonschema import Draft202012Validator, FormatChecker


PE_ANGLE_GRID_DEG = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0)
PE_SHIFT_GRID_FRACTION = (0.0, 1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6)
PE_CHAIN_CENTRES_FRACTIONAL_XY = ((0.25, 0.25), (0.75, 0.75))


def _load(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _norm(vector: tuple[float, float, float]) -> float:
    return math.sqrt(sum(value * value for value in vector))


def _unit(vector: tuple[float, float, float]) -> tuple[float, float, float]:
    length = _norm(vector)
    if length <= 1e-12:
        raise ValueError("无法归一化零向量。")
    return tuple(value / length for value in vector)  # type: ignore[return-value]


def _dot(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    return sum(a * b for a, b in zip(first, second))


def _cross(first: tuple[float, float, float], second: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        first[1] * second[2] - first[2] * second[1],
        first[2] * second[0] - first[0] * second[2],
        first[0] * second[1] - first[1] * second[0],
    )


def _distance(first: Iterable[float], second: Iterable[float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _working_cell(case: dict[str, Any]) -> dict[str, Any]:
    representations = case.get("representations") or {}
    for key in ("working", "source", "standard"):
        representation = representations.get(key) or {}
        if representation.get("status") == "available" and representation.get("cell"):
            return representation["cell"]
    raise ValueError("case-input 中没有可用晶胞。")


def build_polyethylene_chain_template(
    case_path: str | Path,
    *,
    cc_bond_angstrom: float = 1.54,
    ch_bond_angstrom: float = 1.09,
) -> dict[str, Any]:
    """Build one C2H4 all-trans repeat without using reported atomic coordinates."""
    source = Path(case_path).resolve(strict=True)
    case = _load(source)
    chemistry = case.get("chemistry") or {}
    if str(chemistry.get("name", "")).strip().lower() not in {"polyethylene", "聚乙烯", "pe"}:
        raise ValueError("当前参考模板只适用于聚乙烯；其他聚合物必须先提供自己的三维周期链模板。")
    graph = chemistry.get("repeat_graph") or {}
    atom_elements = {str(atom.get("atom_id")): str(atom.get("element")) for atom in graph.get("atoms") or []}
    expected = {"C1": "C", "C2": "C", "H11": "H", "H12": "H", "H21": "H", "H22": "H"}
    if atom_elements != expected:
        raise ValueError("聚乙烯参考生成器要求重复图精确包含 C1、C2、H11、H12、H21、H22。")
    periodicity = chemistry.get("periodicity") or {}
    if periodicity.get("working_chain_axis") != "c":
        raise ValueError("当前刚性链放置器要求工作表示已把链轴转换为 c。")
    translation = float(periodicity.get("translation_angstrom") or 0)
    half = translation / 2.0
    if not 0 < half < cc_bond_angstrom:
        raise ValueError("链周期与 C—C 键长不相容，无法建立平面锯齿链。")
    transverse = math.sqrt(cc_bond_angstrom**2 - half**2)
    hx = cc_bond_angstrom / (3.0 * transverse)
    if not 0 < hx < 1:
        raise ValueError("当前链周期和键长无法产生合理的四面体 C—H 方向。")
    hy = math.sqrt(1.0 - hx**2)
    atoms = [
        {"atom_id": "C1", "element": "C", "local_cartesian_angstrom": [transverse / 2, 0.0, 0.0]},
        {"atom_id": "H11", "element": "H", "local_cartesian_angstrom": [transverse / 2 + ch_bond_angstrom * hx, ch_bond_angstrom * hy, 0.0]},
        {"atom_id": "H12", "element": "H", "local_cartesian_angstrom": [transverse / 2 + ch_bond_angstrom * hx, -ch_bond_angstrom * hy, 0.0]},
        {"atom_id": "C2", "element": "C", "local_cartesian_angstrom": [-transverse / 2, 0.0, half]},
        {"atom_id": "H21", "element": "H", "local_cartesian_angstrom": [-transverse / 2 - ch_bond_angstrom * hx, ch_bond_angstrom * hy, half]},
        {"atom_id": "H22", "element": "H", "local_cartesian_angstrom": [-transverse / 2 - ch_bond_angstrom * hx, -ch_bond_angstrom * hy, half]},
    ]
    bonds = [
        {"atom_1": "C1", "atom_2": "C2", "translation_2": [0, 0, 0], "order": 1.0, "target_length_angstrom": cc_bond_angstrom},
        {"atom_1": "C2", "atom_2": "C1", "translation_2": [0, 0, 1], "order": 1.0, "target_length_angstrom": cc_bond_angstrom},
        *[
            {"atom_1": carbon, "atom_2": hydrogen, "translation_2": [0, 0, 0], "order": 1.0, "target_length_angstrom": ch_bond_angstrom}
            for carbon, hydrogen in (("C1", "H11"), ("C1", "H12"), ("C2", "H21"), ("C2", "H22"))
        ],
    ]
    coordinates = {atom["atom_id"]: atom["local_cartesian_angstrom"] for atom in atoms}
    maximum_error = 0.0
    for bond in bonds:
        second = list(coordinates[bond["atom_2"]])
        second[2] += bond["translation_2"][2] * translation
        error = abs(_distance(coordinates[bond["atom_1"]], second) - bond["target_length_angstrom"])
        maximum_error = max(maximum_error, error)
    return {
        "schema_id": "urn:masters:schema:chain-template:1.0.0",
        "schema_version": "1.0.0",
        "template_id": f"pe_all_trans_c2h4_{translation:.6f}".replace(".", "p"),
        "polymer_name": "polyethylene",
        "repeat_graph_id": graph.get("graph_id"),
        "axis_convention": "local_z_maps_to_working_c",
        "translation_angstrom": translation,
        "screw_rotation_deg": float(periodicity.get("screw_rotation_deg") or 0.0),
        "atoms": atoms,
        "periodic_bonds": bonds,
        "provenance": {
            "construction_method": "analytic_all_trans_planar_zigzag",
            "case_path": str(source),
            "assumptions": [
                "聚乙烯链为无限周期链，工作链轴为 c",
                "采用全反式平面锯齿构象",
                f"初始 C—C 键长采用 {cc_bond_angstrom:.6f} Å",
                f"初始 C—H 键长采用 {ch_bond_angstrom:.6f} Å",
                "不使用文献原子坐标",
            ],
        },
        "validation": {
            "repeat_graph_atom_match": True,
            "bond_length_max_error_angstrom": maximum_error,
            "status": "pass" if maximum_error < 1e-8 else "fail",
        },
    }


def validate_chain_template(template: dict[str, Any], schema_path: str | Path) -> list[str]:
    schema = _load(schema_path)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(template), key=lambda item: list(item.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def write_chain_template(template: dict[str, Any], destination: str | Path, schema_path: str | Path) -> str:
    errors = validate_chain_template(template, schema_path)
    if errors:
        raise ValueError("周期链模板未通过 Schema：\n" + "\n".join(errors[:8]))
    path = Path(destination).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)


def enumerate_pe_reference_grid() -> list[dict[str, float | int]]:
    return [
        {"generation_index": index, "phi1_deg": phi1, "phi2_deg": phi2, "shift2_c_fraction": shift}
        for index, (phi1, phi2, shift) in enumerate(
            itertools.product(PE_ANGLE_GRID_DEG, PE_ANGLE_GRID_DEG, PE_SHIFT_GRID_FRACTION), start=1
        )
    ]


def _cell_from_case(case: dict[str, Any]) -> gemmi.UnitCell:
    cell = _working_cell(case)
    return gemmi.UnitCell(
        float(cell["a_angstrom"]), float(cell["b_angstrom"]), float(cell["c_angstrom"]),
        float(cell["alpha_deg"]), float(cell["beta_deg"]), float(cell["gamma_deg"]),
    )


def place_rigid_chains(
    template: dict[str, Any],
    cell: gemmi.UnitCell,
    placements: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Place local-z chain templates into a cell whose working chain axis is c."""
    avec = cell.orthogonalize(gemmi.Fractional(1, 0, 0))
    cvec = cell.orthogonalize(gemmi.Fractional(0, 0, 1))
    ez = _unit((cvec.x, cvec.y, cvec.z))
    araw = (avec.x, avec.y, avec.z)
    projection = _dot(araw, ez)
    ex = _unit(tuple(araw[index] - projection * ez[index] for index in range(3)))
    ey = _unit(_cross(ez, ex))
    atoms: list[dict[str, Any]] = []
    for chain_index, placement in enumerate(placements, start=1):
        center_x, center_y = (float(value) for value in placement["center_fractional_xy"])
        shift = float(placement.get("shift_c_fraction", 0.0))
        angle = math.radians(float(placement.get("rotation_deg", 0.0)))
        cosine, sine = math.cos(angle), math.sin(angle)
        center = cell.orthogonalize(gemmi.Fractional(center_x, center_y, shift))
        for atom in template["atoms"]:
            x, y, z = (float(value) for value in atom["local_cartesian_angstrom"])
            rx, ry = x * cosine - y * sine, x * sine + y * cosine
            cart = gemmi.Position(
                center.x + rx * ex[0] + ry * ey[0] + z * ez[0],
                center.y + rx * ex[1] + ry * ey[1] + z * ez[1],
                center.z + rx * ex[2] + ry * ey[2] + z * ez[2],
            )
            fractional = cell.fractionalize(cart)
            atoms.append({
                "label": f"ch{chain_index}_{atom['atom_id']}",
                "element": atom["element"],
                "chain_index": chain_index,
                "fractional_xyz": [fractional.x % 1.0, fractional.y % 1.0, fractional.z % 1.0],
            })
    return atoms


def write_p1_cif(path: str | Path, identifier: str, cell: gemmi.UnitCell, atoms: list[dict[str, Any]]) -> str:
    lines = [
        f"data_{identifier}",
        "# MASTERS rigid-chain geometric candidate; not energy optimized.",
        f"_cell_length_a {cell.a:.9f}", f"_cell_length_b {cell.b:.9f}", f"_cell_length_c {cell.c:.9f}",
        f"_cell_angle_alpha {cell.alpha:.9f}", f"_cell_angle_beta {cell.beta:.9f}", f"_cell_angle_gamma {cell.gamma:.9f}",
        "_symmetry_space_group_name_H-M 'P 1'", "_symmetry_Int_Tables_number 1",
        "loop_", "_space_group_symop_operation_xyz", "'x,y,z'", "loop_", "_atom_site_label",
        "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z", "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['label']} {atom['element']} {x:.10f} {y:.10f} {z:.10f} 1")
    destination = Path(path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="ascii")
    return str(destination)


def generate_pe_reference_candidates(
    case_path: str | Path,
    destination: str | Path,
    chain_schema_path: str | Path,
    *,
    grid: list[dict[str, float | int]] | None = None,
) -> dict[str, Any]:
    """Create the auditable 2-chain PE reference grid (216 candidates by default)."""
    source = Path(case_path).resolve(strict=True)
    case = _load(source)
    template = build_polyethylene_chain_template(source)
    errors = validate_chain_template(template, chain_schema_path)
    if errors:
        raise ValueError("周期链模板未通过 Schema：\n" + "\n".join(errors[:8]))
    cell = _cell_from_case(case)
    if abs(cell.c - template["translation_angstrom"]) > 1e-5:
        raise ValueError("工作晶胞 c 与周期链平移长度不一致；必须先完成表示转换或人工复核。")
    output = Path(destination).resolve()
    output.mkdir(parents=True, exist_ok=True)
    template_path = output / "chain_template.json"
    write_chain_template(template, template_path, chain_schema_path)
    rows = []
    for item in grid or enumerate_pe_reference_grid():
        index = int(item["generation_index"])
        identifier = f"seed_{index:04d}"
        placements = [
            {"center_fractional_xy": list(PE_CHAIN_CENTRES_FRACTIONAL_XY[0]), "rotation_deg": float(item["phi1_deg"]), "shift_c_fraction": 0.0},
            {"center_fractional_xy": list(PE_CHAIN_CENTRES_FRACTIONAL_XY[1]), "rotation_deg": float(item["phi2_deg"]), "shift_c_fraction": float(item["shift2_c_fraction"])},
        ]
        atoms = place_rigid_chains(template, cell, placements)
        cif_path = output / f"{identifier}.cif"
        write_p1_cif(cif_path, identifier, cell, atoms)
        rows.append({"candidate_name": identifier, "generation_index": index, "cif_path": str(cif_path), "placements": placements})
    manifest = {
        "schema_id": "urn:masters:manifest:pe-reference-grid:1.0.0",
        "case_id": case["case_id"],
        "case_path": str(source),
        "case_sha256": hashlib.sha256(source.read_bytes()).hexdigest().upper(),
        "generator": "pe_reference_rigid_chain_grid",
        "candidate_count": len(rows),
        "parameterization": {
            "chain_1_rotations_deg": list(PE_ANGLE_GRID_DEG),
            "chain_2_rotations_deg": list(PE_ANGLE_GRID_DEG),
            "chain_2_axial_shifts_fraction": list(PE_SHIFT_GRID_FRACTION),
            "chain_centres_fractional_xy": [list(value) for value in PE_CHAIN_CENTRES_FRACTIONAL_XY],
        },
        "assumptions": [
            "两条刚性聚乙烯链，每条链的 C2H4 平移周期等于工作晶胞 c",
            "固定实验晶胞；候选以 P1 显式保存",
            "链中心固定为 (0.25,0.25) 与 (0.75,0.75)",
            "未强制 Pnam；未使用文献原子坐标或 Fcalc",
            "这是受约束参考网格，不是通用全局搜索或结构确定结果",
        ],
        "candidates": rows,
    }
    manifest_path = output / "generation_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(manifest_path), "manifest": manifest, "template_path": str(template_path)}
