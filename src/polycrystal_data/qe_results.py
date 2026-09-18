"""解析 QE S1 输出并执行结构、对称性和衍射复核。"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi

from .crystallography import _infer_periodic_bonds, _spglib_check
from .structure_factors import calculate_reflection_metrics


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _reflection_dataset(case: dict[str, Any]) -> dict[str, Any]:
    dataset = next(
        (
            item for item in case.get("diffraction_inputs", [])
            if item.get("kind") in {"hkl_fobs", "hkl_iobs"}
            and item.get("usage") == "compute_and_compare"
        ),
        None,
    )
    if dataset is None:
        raise ValueError("阶段后衍射复核需要 hkl+Fobs 或 hkl+Iobs 数据。")
    return dataset


def _expected_space_group_number(case: dict[str, Any]) -> int | None:
    working = (case.get("representations") or {}).get("working") or {}
    symmetry = working.get("symmetry") or {}
    return symmetry.get("it_number") or (case.get("crystallography_preparation") or {}).get("spglib_detected_number")


def _angles_preserved(reference: dict[str, Any], final: dict[str, Any], tolerance: float = 1e-6) -> bool:
    return all(
        math.isclose(float(final[key]), float(reference[key]), abs_tol=tolerance)
        for key in ("alpha_deg", "beta_deg", "gamma_deg")
    )


def _parse_final_positions(text: str) -> list[tuple[str, list[float]]]:
    marker = "Begin final coordinates"
    if marker not in text or "End final coordinates" not in text:
        raise ValueError("QE 输出中没有最终坐标块")
    block = text.split(marker)[-1].split("End final coordinates")[0]
    lines = block.split("ATOMIC_POSITIONS (crystal)", 1)[1].strip().splitlines()
    result = []
    for line in lines:
        parts = line.split()
        if len(parts) < 4:
            continue
        result.append((parts[0], [float(parts[1]), float(parts[2]), float(parts[3])]))
    return result


def _parse_final_vc_structure(text: str) -> tuple[list[list[float]], list[tuple[str, list[float]]]]:
    """读取 vc-relax 的最终晶胞矢量（Å）和分数坐标。"""
    marker = "Begin final coordinates"
    if marker not in text or "End final coordinates" not in text:
        raise ValueError("QE vc-relax 输出中没有最终坐标块")
    block = text.split(marker)[-1].split("End final coordinates")[0]
    cell_match = re.search(
        r"CELL_PARAMETERS\s*\(([^)]+)\)\s*\n"
        r"\s*([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s*\n"
        r"\s*([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s*\n"
        r"\s*([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s+([-+0-9.Ee]+)",
        block,
    )
    if not cell_match:
        raise ValueError("QE 最终坐标块中没有 CELL_PARAMETERS")
    unit = cell_match.group(1).strip().lower()
    values = [float(value) for value in cell_match.groups()[1:]]
    vectors = [values[0:3], values[3:6], values[6:9]]
    if unit.startswith("angstrom"):
        scale = 1.0
    elif unit.startswith("bohr"):
        scale = 0.529177210903
    elif unit.startswith("alat"):
        alat_match = re.search(r"alat\s*=\s*([-+0-9.Ee]+)", unit)
        if not alat_match:
            raise ValueError("CELL_PARAMETERS(alat) 缺少 alat 数值")
        scale = float(alat_match.group(1)) * 0.529177210903
    else:
        raise ValueError(f"暂不支持的 CELL_PARAMETERS 单位：{unit}")
    vectors = [[component * scale for component in vector] for vector in vectors]

    position_match = re.search(r"ATOMIC_POSITIONS\s*\(crystal\)\s*\n(.*)", block, re.S)
    if not position_match:
        raise ValueError("QE 最终坐标块不是 crystal 分数坐标")
    positions: list[tuple[str, list[float]]] = []
    for line in position_match.group(1).strip().splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        positions.append((parts[0], [float(parts[1]), float(parts[2]), float(parts[3])]))
    return vectors, positions


def _cell_from_vectors(
    vectors: list[list[float]], template: dict[str, Any], source_label: str = "S2a_QE_vc_relax"
) -> dict[str, Any]:
    def norm(vector: list[float]) -> float:
        return math.sqrt(sum(value * value for value in vector))

    def angle(first: list[float], second: list[float]) -> float:
        cosine = sum(a * b for a, b in zip(first, second)) / (norm(first) * norm(second))
        return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))

    result = copy.deepcopy(template)
    result.update(
        {
            "a_angstrom": norm(vectors[0]),
            "b_angstrom": norm(vectors[1]),
            "c_angstrom": norm(vectors[2]),
            "alpha_deg": angle(vectors[1], vectors[2]),
            "beta_deg": angle(vectors[0], vectors[2]),
            "gamma_deg": angle(vectors[0], vectors[1]),
            "source_refs": [],
            "derived_fields": [f"all_cell_parameters_from_{source_label}"],
        }
    )
    return result


def _write_cif(path: Path, cell: dict[str, Any], atoms: list[dict[str, Any]]) -> None:
    lines = [
        "data_masters_S1_fixed_cell",
        "# S1: PBE-D3 atomic relaxation with the experimental S0 cell fixed.",
        "# Full-cell atoms are explicit in P1 for review; detected symmetry is recorded separately.",
        f"_cell_length_a {cell['a_angstrom']:.8f}", f"_cell_length_b {cell['b_angstrom']:.8f}",
        f"_cell_length_c {cell['c_angstrom']:.8f}", f"_cell_angle_alpha {cell['alpha_deg']:.8f}",
        f"_cell_angle_beta {cell['beta_deg']:.8f}", f"_cell_angle_gamma {cell['gamma_deg']:.8f}",
        "_space_group_name_H-M_alt 'P 1'", "_space_group_IT_number 1", "loop_",
        "_space_group_symop_id", "_space_group_symop_operation_xyz", "1 'x,y,z'", "loop_",
        "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x",
        "_atom_site_fract_y", "_atom_site_fract_z", "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['atom_site_id']} {atom['element']} {x:.10f} {y:.10f} {z:.10f} 1.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_s2a_cif(path: Path, cell: dict[str, Any], atoms: list[dict[str, Any]]) -> None:
    lines = [
        "data_masters_S2a_transverse_relax",
        "# S2a: PBE-D3 vc-relax of a and b; polymer chain period c fixed.",
        "# Full-cell atoms are explicit in P1; detected symmetry is recorded in the JSON report.",
        f"_cell_length_a {cell['a_angstrom']:.8f}", f"_cell_length_b {cell['b_angstrom']:.8f}",
        f"_cell_length_c {cell['c_angstrom']:.8f}", f"_cell_angle_alpha {cell['alpha_deg']:.8f}",
        f"_cell_angle_beta {cell['beta_deg']:.8f}", f"_cell_angle_gamma {cell['gamma_deg']:.8f}",
        "_space_group_name_H-M_alt 'P 1'", "_space_group_IT_number 1", "loop_",
        "_space_group_symop_id", "_space_group_symop_operation_xyz", "1 'x,y,z'", "loop_",
        "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x",
        "_atom_site_fract_y", "_atom_site_fract_z", "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['atom_site_id']} {atom['element']} {x:.10f} {y:.10f} {z:.10f} 1.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_s2b_cif(path: Path, cell: dict[str, Any], atoms: list[dict[str, Any]]) -> None:
    lines = [
        "data_masters_S2b_full_lengths_relax",
        "# S2b: PBE-D3 vc-relax of a, b and c with the input cell angles fixed.",
        "# Full-cell atoms are explicit in P1; detected symmetry is recorded in the JSON report.",
        f"_cell_length_a {cell['a_angstrom']:.8f}", f"_cell_length_b {cell['b_angstrom']:.8f}",
        f"_cell_length_c {cell['c_angstrom']:.8f}", f"_cell_angle_alpha {cell['alpha_deg']:.8f}",
        f"_cell_angle_beta {cell['beta_deg']:.8f}", f"_cell_angle_gamma {cell['gamma_deg']:.8f}",
        "_space_group_name_H-M_alt 'P 1'", "_space_group_IT_number 1", "loop_",
        "_space_group_symop_id", "_space_group_symop_operation_xyz", "1 'x,y,z'", "loop_",
        "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x",
        "_atom_site_fract_y", "_atom_site_fract_z", "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['atom_site_id']} {atom['element']} {x:.10f} {y:.10f} {z:.10f} 1.000000")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _positions_from_cif(path: Path) -> list[tuple[str, list[float]]]:
    block = gemmi.cif.read_file(str(path)).sole_block()
    elements = list(block.find_loop("_atom_site_type_symbol"))
    xs = list(block.find_loop("_atom_site_fract_x"))
    ys = list(block.find_loop("_atom_site_fract_y"))
    zs = list(block.find_loop("_atom_site_fract_z"))
    return [(element, [float(x), float(y), float(z)]) for element, x, y, z in zip(elements, xs, ys, zs)]


def _displacements(cell: dict[str, Any], before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, float]:
    unit_cell = gemmi.UnitCell(
        cell["a_angstrom"], cell["b_angstrom"], cell["c_angstrom"],
        cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"],
    )
    values = []
    carbon_values = []
    for initial, final in zip(before, after):
        delta = [((b - a + 0.5) % 1.0) - 0.5 for a, b in zip(initial["fractional_xyz"], final["fractional_xyz"])]
        cart = unit_cell.orthogonalize(gemmi.Fractional(*delta))
        distance = math.sqrt(cart.x**2 + cart.y**2 + cart.z**2)
        values.append(distance)
        if initial["element"] == "C":
            carbon_values.append(distance)
    return {
        "all_atom_rms_angstrom": math.sqrt(sum(value**2 for value in values) / len(values)),
        "all_atom_max_angstrom": max(values),
        "carbon_rms_angstrom": math.sqrt(sum(value**2 for value in carbon_values) / len(carbon_values)),
        "carbon_max_angstrom": max(carbon_values),
    }


def analyze_s1(
    case_path: str | Path,
    s0_record_path: str | Path,
    input_manifest_path: str | Path,
    qe_output_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    case_path, s0_record_path = Path(case_path), Path(s0_record_path)
    input_manifest_path, qe_output_path = Path(input_manifest_path), Path(qe_output_path)
    output_dir = Path(output_dir)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s0 = json.loads(s0_record_path.read_text(encoding="utf-8"))
    text = qe_output_path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE" not in text or "End of BFGS Geometry Optimization" not in text:
        raise ValueError("QE S1 未正常收敛完成")
    positions = _parse_final_positions(text)
    initial_atoms = case["representations"]["working"]["atoms"]
    if len(positions) != len(initial_atoms):
        raise ValueError("QE 最终原子数与 S0 不一致")
    final_atoms = copy.deepcopy(initial_atoms)
    for atom, (element, xyz) in zip(final_atoms, positions):
        if atom["element"] != element:
            raise ValueError("QE 最终原子顺序或元素与输入不一致")
        atom["fractional_xyz"] = xyz
        atom["origin"] = "optimized"

    cell = case["representations"]["working"]["cell"]
    detected_number, detected_symbol = _spglib_check(cell, final_atoms, 1e-3)
    bonds, bond_status, degrees = _infer_periodic_bonds(gemmi.UnitCell(
        cell["a_angstrom"], cell["b_angstrom"], cell["c_angstrom"],
        cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"],
    ), final_atoms)
    dataset = _reflection_dataset(case)
    reflection_rows, metrics = calculate_reflection_metrics(cell, final_atoms, dataset)
    s0_metrics = s0["reflection_validation"]
    delta_r1 = metrics["R1_vs_Fobs_all_rows"] - s0_metrics["R1_vs_Fobs_all_rows"]
    delta_grouped = metrics["R1_vs_Fobs_overlap_intensity_grouped"] - s0_metrics["R1_vs_Fobs_overlap_intensity_grouped"]
    warning_threshold = 0.01
    diffraction_status = "warning" if delta_r1 > warning_threshold else "pass"

    output_dir.mkdir(parents=True, exist_ok=True)
    cif_path = output_dir / "S1_fixed_cell_full_cell_P1.cif"
    _write_cif(cif_path, cell, final_atoms)
    reflections_path = output_dir / f"S1_Fcalc_{len(reflection_rows)}_reflections.csv"
    with reflections_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(reflection_rows[0]))
        writer.writeheader(); writer.writerows(reflection_rows)

    energies = [float(value) for value in re.findall(r"!\s+total energy\s+=\s+([-0-9.]+) Ry", text)]
    final_energy_match = re.search(r"Final energy\s+=\s+([-0-9.]+) Ry", text)
    force_values = [float(value) for value in re.findall(r"Total force\s+=\s+([0-9.]+)", text)]
    force_vectors = [
        tuple(float(component) for component in match)
        for match in re.findall(
            r"atom\s+\d+\s+type\s+\d+\s+force\s+=\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)",
            text,
        )
    ]
    final_force_vectors = force_vectors[-len(final_atoms):]
    final_max_atom_force = max(
        math.sqrt(x * x + y * y + z * z) for x, y, z in final_force_vectors
    )
    cycle_match = re.search(r"bfgs converged in\s+(\d+) scf cycles and\s+(\d+) bfgs steps", text)
    record = {
        "record_type": "polycryst_stage_result",
        "stage": "S1_fixed_cell",
        "status": (
            "complete" if diffraction_status == "pass" and bond_status == "pass"
            and detected_number == _expected_space_group_number(case)
            else "complete_with_warnings"
        ),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parents": {
            "confirmed_case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
            "S0_record": {"path": str(s0_record_path.resolve()), "sha256": _sha256(s0_record_path)},
            "S1_input_manifest": {"path": str(input_manifest_path.resolve()), "sha256": _sha256(input_manifest_path)},
        },
        "qe_run": {
            "output": str(qe_output_path.resolve()), "sha256": _sha256(qe_output_path),
            "job_done": True, "bfgs_converged": True,
            "scf_cycles": int(cycle_match.group(1)), "bfgs_steps": int(cycle_match.group(2)),
            "initial_energy_Ry": energies[0], "final_energy_Ry": float(final_energy_match.group(1)),
            "energy_change_Ry": float(final_energy_match.group(1)) - energies[0],
            "final_total_force_Ry_per_Bohr": force_values[-1],
            "final_max_atom_force_Ry_per_Bohr": final_max_atom_force,
        },
        "structure_validation": {
            "cell_fixed": True, "atom_count": len(final_atoms),
            "detected_space_group_number": detected_number, "detected_space_group_symbol": detected_symbol,
            "periodic_bond_status": bond_status, "periodic_bond_count": len(bonds),
            "coordination_numbers": degrees, "displacement_from_S0": _displacements(cell, initial_atoms, final_atoms),
            "cif": str(cif_path.resolve()),
        },
        "diffraction_validation": {
            **metrics,
            "thermal_parameter_policy": "为隔离坐标变化，沿用 S0 文献 ADP；DFT 本身不产生有限温度 ADP。",
            "S0_R1_vs_Fobs_all_rows": s0_metrics["R1_vs_Fobs_all_rows"],
            "delta_R1_all_rows": delta_r1,
            "S0_R1_overlap_intensity_grouped": s0_metrics["R1_vs_Fobs_overlap_intensity_grouped"],
            "delta_R1_overlap_intensity_grouped": delta_grouped,
            "provisional_warning_threshold_absolute_R1": warning_threshold,
            "status": diffraction_status,
            "details_csv": str(reflections_path.resolve()),
        },
        "next_step": [
            "人工查看 S0/S1 叠加结构与位移。",
            "若 S1 能量/力收敛、周期拓扑和衍射检查均通过，则生成 S2a 受控晶胞放松输入。",
        ],
    }
    record_path = output_dir / "S1_fixed_cell_record.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def analyze_s2a(
    case_path: str | Path,
    s0_record_path: str | Path,
    s1_record_path: str | Path,
    input_manifest_path: str | Path,
    qe_output_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    """解析固定 c、只放松 a/b 的 S2a vc-relax 结果。"""
    paths = [Path(value) for value in (
        case_path, s0_record_path, s1_record_path, input_manifest_path, qe_output_path
    )]
    case_path, s0_record_path, s1_record_path, input_manifest_path, qe_output_path = paths
    output_dir = Path(output_dir)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s0 = json.loads(s0_record_path.read_text(encoding="utf-8"))
    s1 = json.loads(s1_record_path.read_text(encoding="utf-8"))
    manifest = json.loads(input_manifest_path.read_text(encoding="utf-8"))
    text = qe_output_path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE" not in text or "End of BFGS Geometry Optimization" not in text:
        raise ValueError("QE S2a 未正常收敛完成")

    vectors, positions = _parse_final_vc_structure(text)
    source_cell = case["representations"]["working"]["cell"]
    final_cell = _cell_from_vectors(vectors, source_cell)
    base_atoms = copy.deepcopy(case["representations"]["working"]["atoms"])
    s1_text = Path(s1["qe_run"]["output"]).read_text(encoding="utf-8", errors="replace")
    s1_positions = _parse_final_positions(s1_text)
    if len(positions) != len(base_atoms) or len(s1_positions) != len(base_atoms):
        raise ValueError("S2a、S1 和标准结构的原子数不一致")
    s1_atoms = copy.deepcopy(base_atoms)
    final_atoms = copy.deepcopy(base_atoms)
    for s1_atom, final_atom, s1_position, final_position in zip(
        s1_atoms, final_atoms, s1_positions, positions
    ):
        if s1_atom["element"] != s1_position[0] or final_atom["element"] != final_position[0]:
            raise ValueError("S1/S2a 最终原子顺序或元素与标准结构不一致")
        s1_atom["fractional_xyz"] = s1_position[1]
        final_atom["fractional_xyz"] = final_position[1]
        final_atom["origin"] = "optimized_S2a"

    detected_number, detected_symbol = _spglib_check(final_cell, final_atoms, 1e-3)
    gemmi_cell = gemmi.UnitCell(
        final_cell["a_angstrom"], final_cell["b_angstrom"], final_cell["c_angstrom"],
        final_cell["alpha_deg"], final_cell["beta_deg"], final_cell["gamma_deg"],
    )
    bonds, bond_status, degrees = _infer_periodic_bonds(gemmi_cell, final_atoms)
    dataset = _reflection_dataset(case)
    reflection_rows, metrics = calculate_reflection_metrics(
        final_cell, final_atoms, dataset, use_current_cell_d=True
    )
    s0_metrics = s0["reflection_validation"]
    s1_metrics = s1["diffraction_validation"]
    delta_r1_s0 = metrics["R1_vs_Fobs_all_rows"] - s0_metrics["R1_vs_Fobs_all_rows"]
    delta_r1_s1 = metrics["R1_vs_Fobs_all_rows"] - s1_metrics["R1_vs_Fobs_all_rows"]
    warning_threshold = 0.01
    diffraction_status = "warning" if delta_r1_s0 > warning_threshold else "pass"

    d_relative = [
        abs(row["d_current_cell_angstrom"] - row["d_angstrom"]) / row["d_angstrom"]
        for row in reflection_rows if row["d_angstrom"]
    ]
    cell_changes = {
        name: {
            "S0_angstrom": source_cell[f"{name}_angstrom"],
            "S2a_angstrom": final_cell[f"{name}_angstrom"],
            "delta_angstrom": final_cell[f"{name}_angstrom"] - source_cell[f"{name}_angstrom"],
            "delta_percent": 100.0 * (
                final_cell[f"{name}_angstrom"] / source_cell[f"{name}_angstrom"] - 1.0
            ),
        }
        for name in ("a", "b", "c")
    }
    c_fixed_ok = math.isclose(
        final_cell["c_angstrom"], manifest["method"]["fixed_c_angstrom"], abs_tol=1e-8
    )
    angles_ok = _angles_preserved(source_cell, final_cell)

    output_dir.mkdir(parents=True, exist_ok=True)
    cif_path = output_dir / "S2a_transverse_full_cell_P1.cif"
    _write_s2a_cif(cif_path, final_cell, final_atoms)
    reflections_path = output_dir / f"S2a_Fcalc_{len(reflection_rows)}_reflections.csv"
    with reflections_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(reflection_rows[0]))
        writer.writeheader(); writer.writerows(reflection_rows)

    energies = [float(value) for value in re.findall(r"!\s+total energy\s+=\s+([-0-9.]+) Ry", text)]
    final_enthalpy_match = re.search(r"Final enthalpy\s*=\s*([-0-9.]+) Ry", text)
    force_values = [float(value) for value in re.findall(r"Total force\s+=\s+([0-9.]+)", text)]
    force_vectors = [
        tuple(float(component) for component in match)
        for match in re.findall(
            r"atom\s+\d+\s+type\s+\d+\s+force\s+=\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)",
            text,
        )
    ]
    final_vectors = force_vectors[-len(final_atoms):]
    final_max_atom_force = max(math.sqrt(x*x + y*y + z*z) for x, y, z in final_vectors)
    step_matches = re.findall(
        r"number of scf cycles\s*=\s*(\d+)\s*\n\s*number of bfgs steps\s*=\s*(\d+)", text
    )
    convergence_match = re.search(r"bfgs converged in\s+(\d+) scf cycles and\s+(\d+) bfgs steps", text)
    stress_blocks = re.findall(
        r"total\s+stress.*?P=\s*([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)",
        text,
        re.S,
    )
    if not energies or not final_enthalpy_match or not force_values or not final_vectors or not step_matches or not stress_blocks:
        raise ValueError("QE S2a 收敛输出缺少能量、力、步骤或应力信息")
    last_stress = stress_blocks[-1]
    stress_kbar = {
        "pressure": float(last_stress[0]),
        "xx": float(last_stress[1]), "xy": float(last_stress[2]), "xz": float(last_stress[3]),
        "yx": float(last_stress[4]), "yy": float(last_stress[5]), "yz": float(last_stress[6]),
        "zx": float(last_stress[7]), "zy": float(last_stress[8]), "zz": float(last_stress[9]),
    }
    transverse_stress_ok = max(abs(stress_kbar["xx"]), abs(stress_kbar["yy"])) <= manifest["method"]["pressure_convergence_kbar"]
    scf_cycles = int(convergence_match.group(1)) if convergence_match else int(step_matches[-1][0])
    bfgs_steps = int(convergence_match.group(2)) if convergence_match else int(step_matches[-1][1])

    warnings = []
    if diffraction_status == "warning":
        warnings.append("S2a 相对 S0 的绝对 R1 增幅超过暂定 0.01 阈值。")
    if not c_fixed_ok:
        warnings.append("链周期 c 未保持固定。")
    if not angles_ok:
        warnings.append("S2a 最终晶胞角偏离了本阶段应固定的输入晶胞角。")
    expected_number = _expected_space_group_number(case)
    if detected_number != expected_number:
        warnings.append(f"S2a 最终结构识别为空间群 #{detected_number}，与输入结构 #{expected_number} 不一致。")
    if bond_status != "pass":
        warnings.append("S2a 最终结构未通过周期成键检查。")
    if not transverse_stress_ok:
        warnings.append("S2a 最终 a/b 方向应力未达到设定阈值。")
    advisories = []
    if abs(cell_changes["a"]["delta_percent"]) > 3.0:
        advisories.append("a 轴相对实验晶胞改变超过 3%，应在界面中突出显示并结合峰位偏移审阅。")
    if max(d_relative) > 0.03:
        advisories.append("至少一条反射的 d 间距相对实验值偏差超过 3%。")

    record = {
        "record_type": "polycryst_stage_result",
        "stage": "S2a_transverse_relax",
        "status": "complete" if not warnings else "complete_with_warnings",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parents": {
            "confirmed_case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
            "S0_record": {"path": str(s0_record_path.resolve()), "sha256": _sha256(s0_record_path)},
            "S1_record": {"path": str(s1_record_path.resolve()), "sha256": _sha256(s1_record_path)},
            "S2a_input_manifest": {"path": str(input_manifest_path.resolve()), "sha256": _sha256(input_manifest_path)},
        },
        "qe_run": {
            "output": str(qe_output_path.resolve()), "sha256": _sha256(qe_output_path),
            "job_done": True, "bfgs_converged": True,
            "scf_cycles": scf_cycles, "bfgs_steps": bfgs_steps,
            "initial_energy_Ry": energies[0], "final_energy_Ry": energies[-1],
            "final_enthalpy_Ry": float(final_enthalpy_match.group(1)),
            "energy_change_Ry": energies[-1] - energies[0],
            "energy_change_from_S1_final_Ry": energies[-1] - s1["qe_run"]["final_energy_Ry"],
            "final_total_force_Ry_per_Bohr": force_values[-1],
            "final_max_atom_force_Ry_per_Bohr": final_max_atom_force,
            "final_stress_kbar": stress_kbar,
            "controlled_transverse_stress_pass": transverse_stress_ok,
            "stress_interpretation": "S2a 只优化 a、b；用 xx/yy 判断收敛。zz 对应被固定的链轴 c，不用它判断本阶段失败。",
        },
        "structure_validation": {
            "cell_freedom": "a and b only; c and all angles fixed",
            "final_cell": final_cell, "cell_changes_from_S0": cell_changes,
            "fixed_c_pass": c_fixed_ok, "orthogonal_angles_pass": angles_ok,
            "atom_count": len(final_atoms),
            "detected_space_group_number": detected_number,
            "detected_space_group_symbol": detected_symbol,
            "periodic_bond_status": bond_status, "periodic_bond_count": len(bonds),
            "coordination_numbers": degrees,
            "displacement_from_S1": _displacements(final_cell, s1_atoms, final_atoms),
            "cif": str(cif_path.resolve()),
        },
        "diffraction_validation": {
            **metrics,
            "d_spacing_mean_absolute_relative_error": sum(d_relative) / len(d_relative),
            "d_spacing_max_absolute_relative_error": max(d_relative),
            "thermal_parameter_policy": "为隔离几何变化，沿用 S0 文献 ADP；Fcalc 使用 S2a 晶胞计算的 d。",
            "S0_R1_vs_Fobs_all_rows": s0_metrics["R1_vs_Fobs_all_rows"],
            "S1_R1_vs_Fobs_all_rows": s1_metrics["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": delta_r1_s0,
            "delta_R1_from_S1": delta_r1_s1,
            "provisional_warning_threshold_absolute_R1": warning_threshold,
            "status": diffraction_status, "details_csv": str(reflections_path.resolve()),
        },
        "warnings": warnings,
        "advisories": advisories,
        "decision": {
            "proceed_to_S2b": not warnings,
            "rule": "能量/力/受控晶胞收敛，结构与周期拓扑有效，且衍射 R1 相对 S0 增幅不超过 0.01。",
        },
    }
    record_path = output_dir / "S2a_transverse_record.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def analyze_s2b(
    case_path: str | Path,
    s0_record_path: str | Path,
    s1_record_path: str | Path,
    s2a_record_path: str | Path,
    input_manifest_path: str | Path,
    qe_output_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    """解析 a、b、c 均可变且保持正交的 S2b vc-relax 结果。"""
    case_path, s0_record_path, s1_record_path, s2a_record_path, input_manifest_path, qe_output_path = [
        Path(value) for value in (
            case_path, s0_record_path, s1_record_path, s2a_record_path,
            input_manifest_path, qe_output_path,
        )
    ]
    output_dir = Path(output_dir)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s0 = json.loads(s0_record_path.read_text(encoding="utf-8"))
    s1 = json.loads(s1_record_path.read_text(encoding="utf-8"))
    s2a = json.loads(s2a_record_path.read_text(encoding="utf-8"))
    manifest = json.loads(input_manifest_path.read_text(encoding="utf-8"))
    text = qe_output_path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE" not in text or "End of BFGS Geometry Optimization" not in text:
        raise ValueError("QE S2b 未正常收敛完成")

    vectors, positions = _parse_final_vc_structure(text)
    source_cell = case["representations"]["working"]["cell"]
    s2a_cell = s2a["structure_validation"]["final_cell"]
    final_cell = _cell_from_vectors(vectors, source_cell, "S2b_QE_vc_relax")
    base_atoms = copy.deepcopy(case["representations"]["working"]["atoms"])
    s2a_positions = _positions_from_cif(Path(s2a["structure_validation"]["cif"]))
    if len(positions) != len(base_atoms) or len(s2a_positions) != len(base_atoms):
        raise ValueError("S2b、S2a 和标准结构的原子数不一致")
    s2a_atoms, final_atoms = copy.deepcopy(base_atoms), copy.deepcopy(base_atoms)
    for s2a_atom, final_atom, s2a_position, final_position in zip(
        s2a_atoms, final_atoms, s2a_positions, positions
    ):
        if s2a_atom["element"] != s2a_position[0] or final_atom["element"] != final_position[0]:
            raise ValueError("S2a/S2b 原子顺序或元素与标准结构不一致")
        s2a_atom["fractional_xyz"] = s2a_position[1]
        final_atom["fractional_xyz"] = final_position[1]
        final_atom["origin"] = "optimized_S2b"

    detected_number, detected_symbol = _spglib_check(final_cell, final_atoms, 1e-3)
    gemmi_cell = gemmi.UnitCell(
        final_cell["a_angstrom"], final_cell["b_angstrom"], final_cell["c_angstrom"],
        final_cell["alpha_deg"], final_cell["beta_deg"], final_cell["gamma_deg"],
    )
    bonds, bond_status, degrees = _infer_periodic_bonds(gemmi_cell, final_atoms)
    dataset = _reflection_dataset(case)
    reflection_rows, metrics = calculate_reflection_metrics(
        final_cell, final_atoms, dataset, use_current_cell_d=True
    )
    s0_metrics = s0["reflection_validation"]
    s1_metrics = s1["diffraction_validation"]
    s2a_metrics = s2a["diffraction_validation"]
    delta_r1_s0 = metrics["R1_vs_Fobs_all_rows"] - s0_metrics["R1_vs_Fobs_all_rows"]
    delta_r1_s1 = metrics["R1_vs_Fobs_all_rows"] - s1_metrics["R1_vs_Fobs_all_rows"]
    delta_r1_s2a = metrics["R1_vs_Fobs_all_rows"] - s2a_metrics["R1_vs_Fobs_all_rows"]
    warning_threshold = 0.01
    diffraction_status = "warning" if delta_r1_s0 > warning_threshold else "pass"
    d_relative = [
        abs(row["d_current_cell_angstrom"] - row["d_angstrom"]) / row["d_angstrom"]
        for row in reflection_rows if row["d_angstrom"]
    ]

    def cell_changes(reference: dict[str, Any]) -> dict[str, Any]:
        return {
            name: {
                "reference_angstrom": reference[f"{name}_angstrom"],
                "S2b_angstrom": final_cell[f"{name}_angstrom"],
                "delta_angstrom": final_cell[f"{name}_angstrom"] - reference[f"{name}_angstrom"],
                "delta_percent": 100.0 * (final_cell[f"{name}_angstrom"] / reference[f"{name}_angstrom"] - 1.0),
            }
            for name in ("a", "b", "c")
        }

    changes_s0, changes_s2a = cell_changes(source_cell), cell_changes(s2a_cell)
    angles_ok = _angles_preserved(source_cell, final_cell)
    output_dir.mkdir(parents=True, exist_ok=True)
    cif_path = output_dir / "S2b_full_lengths_full_cell_P1.cif"
    _write_s2b_cif(cif_path, final_cell, final_atoms)
    reflections_path = output_dir / f"S2b_Fcalc_{len(reflection_rows)}_reflections.csv"
    with reflections_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(reflection_rows[0]))
        writer.writeheader(); writer.writerows(reflection_rows)

    energies = [float(value) for value in re.findall(r"!\s+total energy\s+=\s+([-0-9.]+) Ry", text)]
    final_enthalpy_match = re.search(r"Final enthalpy\s*=\s*([-0-9.]+) Ry", text)
    force_values = [float(value) for value in re.findall(r"Total force\s+=\s+([0-9.]+)", text)]
    force_vectors = [
        tuple(float(component) for component in match)
        for match in re.findall(
            r"atom\s+\d+\s+type\s+\d+\s+force\s+=\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)", text,
        )
    ]
    final_vectors = force_vectors[-len(final_atoms):]
    step_matches = re.findall(
        r"number of scf cycles\s*=\s*(\d+)\s*\n\s*number of bfgs steps\s*=\s*(\d+)", text
    )
    convergence_match = re.search(r"bfgs converged in\s+(\d+) scf cycles and\s+(\d+) bfgs steps", text)
    stress_blocks = re.findall(
        r"total\s+stress.*?P=\s*([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\n"
        r"\s*[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+[-+0-9.Ee]+\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)",
        text, re.S,
    )
    if not energies or not final_enthalpy_match or not force_values or not final_vectors or not step_matches or not stress_blocks:
        raise ValueError("QE S2b 收敛输出缺少能量、力、步骤或应力信息")
    final_max_force = max(math.sqrt(x*x + y*y + z*z) for x, y, z in final_vectors)
    last_stress = stress_blocks[-1]
    stress_kbar = {
        "pressure": float(last_stress[0]),
        "xx": float(last_stress[1]), "xy": float(last_stress[2]), "xz": float(last_stress[3]),
        "yx": float(last_stress[4]), "yy": float(last_stress[5]), "yz": float(last_stress[6]),
        "zx": float(last_stress[7]), "zy": float(last_stress[8]), "zz": float(last_stress[9]),
    }
    all_length_stress_ok = max(abs(stress_kbar[key]) for key in ("xx", "yy", "zz")) <= manifest["method"]["pressure_convergence_kbar"]
    scf_cycles = int(convergence_match.group(1)) if convergence_match else int(step_matches[-1][0])
    bfgs_steps = int(convergence_match.group(2)) if convergence_match else int(step_matches[-1][1])

    warnings = []
    if diffraction_status == "warning":
        warnings.append("S2b 相对 S0 的绝对 R1 增幅超过暂定 0.01 阈值。")
    expected_number = _expected_space_group_number(case)
    if detected_number != expected_number:
        warnings.append(f"S2b 最终结构识别为空间群 #{detected_number}，与输入结构 #{expected_number} 不一致。")
    if bond_status != "pass":
        warnings.append("S2b 最终结构未通过周期成键检查。")
    if not angles_ok:
        warnings.append("S2b 最终晶胞角偏离了本阶段应固定的输入晶胞角。")
    if not all_length_stress_ok:
        warnings.append("S2b 最终 a/b/c 方向应力未全部达到设定阈值。")
    advisories = []
    if abs(changes_s0["c"]["delta_percent"]) > 1.0:
        advisories.append("链周期 c 相对实验值改变超过 1%，S2b 应作为敏感性结果重点审阅。")
    if max(abs(changes_s0[name]["delta_percent"]) for name in ("a", "b", "c")) > 3.0:
        advisories.append("至少一个晶胞长度相对实验值改变超过 3%。")
    if max(d_relative) > 0.03:
        advisories.append("至少一条反射的 d 间距相对实验值偏差超过 3%。")

    record = {
        "record_type": "polycryst_stage_result", "stage": "S2b_full_lengths_relax",
        "status": "complete" if not warnings else "complete_with_warnings",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parents": {
            "confirmed_case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
            "S0_record": {"path": str(s0_record_path.resolve()), "sha256": _sha256(s0_record_path)},
            "S1_record": {"path": str(s1_record_path.resolve()), "sha256": _sha256(s1_record_path)},
            "S2a_record": {"path": str(s2a_record_path.resolve()), "sha256": _sha256(s2a_record_path)},
            "S2b_input_manifest": {"path": str(input_manifest_path.resolve()), "sha256": _sha256(input_manifest_path)},
        },
        "qe_run": {
            "output": str(qe_output_path.resolve()), "sha256": _sha256(qe_output_path),
            "job_done": True, "bfgs_converged": True, "scf_cycles": scf_cycles,
            "bfgs_steps": bfgs_steps, "initial_energy_Ry": energies[0],
            "final_energy_Ry": energies[-1], "final_enthalpy_Ry": float(final_enthalpy_match.group(1)),
            "energy_change_Ry": energies[-1] - energies[0],
            "energy_change_from_S2a_final_Ry": energies[-1] - s2a["qe_run"]["final_energy_Ry"],
            "final_total_force_Ry_per_Bohr": force_values[-1],
            "final_max_atom_force_Ry_per_Bohr": final_max_force,
            "final_stress_kbar": stress_kbar,
            "all_length_stress_pass": all_length_stress_ok,
        },
        "structure_validation": {
            "cell_freedom": "a, b and c lengths; all angles fixed",
            "final_cell": final_cell, "cell_changes_from_S0": changes_s0,
            "cell_changes_from_S2a": changes_s2a, "orthogonal_angles_pass": angles_ok,
            "atom_count": len(final_atoms), "detected_space_group_number": detected_number,
            "detected_space_group_symbol": detected_symbol,
            "periodic_bond_status": bond_status, "periodic_bond_count": len(bonds),
            "coordination_numbers": degrees,
            "displacement_from_S2a": _displacements(final_cell, s2a_atoms, final_atoms),
            "cif": str(cif_path.resolve()),
        },
        "diffraction_validation": {
            **metrics,
            "d_spacing_mean_absolute_relative_error": sum(d_relative) / len(d_relative),
            "d_spacing_max_absolute_relative_error": max(d_relative),
            "thermal_parameter_policy": "为隔离几何变化，沿用 S0 文献 ADP；Fcalc 使用 S2b 晶胞计算的 d。",
            "S0_R1_vs_Fobs_all_rows": s0_metrics["R1_vs_Fobs_all_rows"],
            "S1_R1_vs_Fobs_all_rows": s1_metrics["R1_vs_Fobs_all_rows"],
            "S2a_R1_vs_Fobs_all_rows": s2a_metrics["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": delta_r1_s0, "delta_R1_from_S1": delta_r1_s1,
            "delta_R1_from_S2a": delta_r1_s2a,
            "provisional_warning_threshold_absolute_R1": warning_threshold,
            "status": diffraction_status, "details_csv": str(reflections_path.resolve()),
        },
        "warnings": warnings, "advisories": advisories,
        "decision": {
            "workflow_complete_through_S2b": True,
            "automatic_final_structure_selection": False,
            "reason": "S2b 是全长度敏感性检查；最终用于性质计算的结构需并列比较 S0/S1/S2a/S2b 的实验一致性与能量。",
        },
    }
    record_path = output_dir / "S2b_full_lengths_record.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record
