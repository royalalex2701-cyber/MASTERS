"""S0 X 射线结构因子复算；第一版支持确定占位的有机晶体。"""

from __future__ import annotations

import cmath
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _scale_and_r1(observed: list[float], calculated: list[float]) -> tuple[float, float]:
    denominator = sum(value * value for value in calculated)
    if denominator == 0 or not observed:
        raise ValueError("不能对空数据或全零 Fcalc 求比例因子")
    scale = sum(o * c for o, c in zip(observed, calculated)) / denominator
    scaled = [scale * value for value in calculated]
    r1 = sum(abs(o - c) for o, c in zip(observed, scaled)) / sum(abs(value) for value in observed)
    return scale, r1


def _correlation(first: list[float], second: list[float]) -> float:
    mean_first = sum(first) / len(first)
    mean_second = sum(second) / len(second)
    numerator = sum((a - mean_first) * (b - mean_second) for a, b in zip(first, second))
    denominator = math.sqrt(
        sum((a - mean_first) ** 2 for a in first) * sum((b - mean_second) ** 2 for b in second)
    )
    return numerator / denominator if denominator else 0.0


def _thermal_factor(atom: dict[str, Any], h: int, k: int, l: int, d_angstrom: float, cell: dict[str, Any]) -> float:
    displacement = atom["displacement_parameters"]
    parameterization = displacement["parameterization"]
    if parameterization == "Uiso":
        uiso = displacement["u_iso_angstrom2"]
        if uiso is None:
            return 1.0
        return math.exp(-8.0 * math.pi**2 * uiso * (1.0 / (2.0 * d_angstrom)) ** 2)
    if parameterization == "Uij":
        tensor = displacement["u_aniso_angstrom2"]
        if tensor is None:
            return 1.0
        angles = (cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"])
        if not all(math.isclose(value, 90.0, abs_tol=1e-7) for value in angles):
            raise ValueError("第一版 Uij 结构因子计算仅支持正交晶胞")
        reciprocal_components = [h / cell["a_angstrom"], k / cell["b_angstrom"], l / cell["c_angstrom"]]
        exponent_sum = 0.0
        for i in range(3):
            for j in range(3):
                value = tensor[i][j]
                if value is not None:
                    exponent_sum += value * reciprocal_components[i] * reciprocal_components[j]
        return math.exp(-2.0 * math.pi**2 * exponent_sum)
    return 1.0


def _f_amplitude(
    cell: dict[str, Any],
    atoms: list[dict[str, Any]],
    reflection: dict[str, Any],
    *,
    use_current_cell_d: bool = False,
) -> float:
    h, k, l = reflection["h"], reflection["k"], reflection["l"]
    d_angstrom = reflection["d_angstrom"]
    if use_current_cell_d or d_angstrom is None:
        unit_cell = gemmi.UnitCell(
            cell["a_angstrom"], cell["b_angstrom"], cell["c_angstrom"],
            cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"],
        )
        d_angstrom = unit_cell.calculate_d([h, k, l])
    stol2 = (1.0 / (2.0 * d_angstrom)) ** 2
    total = 0.0j
    for atom in atoms:
        occupancy = atom["occupancy"]
        if occupancy is None:
            raise ValueError(f"原子 {atom['atom_site_id']} 的占位率仍为空")
        scattering = gemmi.Element(atom["element"]).it92.calculate_sf(stol2)
        thermal = _thermal_factor(atom, h, k, l, d_angstrom, cell)
        x, y, z = atom["fractional_xyz"]
        phase = cmath.exp(2j * math.pi * (h * x + k * y + l * z))
        total += occupancy * scattering * thermal * phase
    return abs(total)


def _grouped_vectors(rows: list[dict[str, Any]], calculated: list[float]) -> tuple[list[float], list[float]]:
    groups: dict[str, list[float]] = {}
    for row, value in zip(rows, calculated):
        key = row["overlap_group"] or row["datum_id"]
        bucket = groups.setdefault(key, [0.0, 0.0])
        bucket[0] += row["f_observed"] ** 2
        bucket[1] += value**2
    return (
        [math.sqrt(values[0]) for values in groups.values()],
        [math.sqrt(values[1]) for values in groups.values()],
    )


def _write_s0_cif(path: Path, cell: dict[str, Any], atoms: list[dict[str, Any]], *, data_name: str = "masters_S0_reported") -> None:
    lines = [
        "data_" + "".join(char if char.isalnum() or char == "_" else "_" for char in data_name),
        "# S0 reported structure: coordinates and cell unchanged from the accepted literature model.",
        "# Full-cell atoms are explicit; P1 prevents a viewer from expanding them again.",
        f"_cell_length_a {cell['a_angstrom']:.8f}",
        f"_cell_length_b {cell['b_angstrom']:.8f}",
        f"_cell_length_c {cell['c_angstrom']:.8f}",
        f"_cell_angle_alpha {cell['alpha_deg']:.8f}",
        f"_cell_angle_beta {cell['beta_deg']:.8f}",
        f"_cell_angle_gamma {cell['gamma_deg']:.8f}",
        "_space_group_name_H-M_alt 'P 1'",
        "_space_group_IT_number 1",
        "loop_",
        "_space_group_symop_id",
        "_space_group_symop_operation_xyz",
        "1 'x,y,z'",
        "loop_",
        "_atom_site_label",
        "_atom_site_type_symbol",
        "_atom_site_fract_x",
        "_atom_site_fract_y",
        "_atom_site_fract_z",
        "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['atom_site_id']} {atom['element']} {x:.10f} {y:.10f} {z:.10f} {atom['occupancy']:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def calculate_reflection_metrics(
    cell: dict[str, Any],
    atoms: list[dict[str, Any]],
    dataset: dict[str, Any],
    *,
    use_current_cell_d: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, float | int | None]]:
    """用同一散射模型计算逐反射 Fcalc 和诊断指标。"""
    source_rows = [
        row for row in dataset["reflections"]
        if row.get("f_observed") is not None or row.get("i_observed") is not None
    ]
    if not source_rows:
        raise ValueError("反射表没有可计算的 Fobs 或 Iobs。")
    rows = []
    for source_row in source_rows:
        row = dict(source_row)
        row["f_observed"] = (
            float(source_row["f_observed"])
            if source_row.get("f_observed") is not None
            else math.sqrt(float(source_row["i_observed"]))
        )
        rows.append(row)
    raw_calculated = [
        _f_amplitude(cell, atoms, row, use_current_cell_d=use_current_cell_d)
        for row in rows
    ]
    observed = [row["f_observed"] for row in rows]
    scale_obs, r1_obs = _scale_and_r1(observed, raw_calculated)
    scaled_obs = [scale_obs * value for value in raw_calculated]
    nonoverlap_indices = [index for index, row in enumerate(rows) if row["overlap_group"] is None] or list(range(len(rows)))
    _, r1_nonoverlap = _scale_and_r1(
        [observed[index] for index in nonoverlap_indices],
        [raw_calculated[index] for index in nonoverlap_indices],
    )
    grouped_observed, grouped_calculated = _grouped_vectors(rows, raw_calculated)
    _, r1_grouped = _scale_and_r1(grouped_observed, grouped_calculated)
    reported_rows = [row for row in rows if row["reported_f_calculated"] is not None]
    calculated_by_id = {row["datum_id"]: value for row, value in zip(rows, raw_calculated)}
    reported_values = [row["reported_f_calculated"] for row in reported_rows]
    current_for_reported = [calculated_by_id[row["datum_id"]] for row in reported_rows]
    if reported_rows:
        scale_reported, r1_reported = _scale_and_r1(reported_values, current_for_reported)
        _, reported_vs_obs_r1 = _scale_and_r1(
            [row["f_observed"] for row in reported_rows], reported_values
        )
    else:
        scale_reported = r1_reported = reported_vs_obs_r1 = None
    details = []
    unit_cell = gemmi.UnitCell(
        cell["a_angstrom"], cell["b_angstrom"], cell["c_angstrom"],
        cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"],
    )
    for row, raw, scaled in zip(rows, raw_calculated, scaled_obs):
        current_d = unit_cell.calculate_d([row["h"], row["k"], row["l"]])
        details.append(
            {
                "datum_id": row["datum_id"], "h": row["h"], "k": row["k"], "l": row["l"],
                "d_angstrom": row["d_angstrom"], "d_current_cell_angstrom": current_d,
                "delta_d_angstrom": current_d - row["d_angstrom"] if row["d_angstrom"] is not None else None,
                "overlap_group": row["overlap_group"] or "",
                "Fobs": row["f_observed"], "Iobs": row.get("i_observed"), "Fcalc_reported": row["reported_f_calculated"],
                "Fcalc_raw": raw, "Fcalc_scaled_to_Fobs": scaled,
            }
        )
    metrics: dict[str, float | int | None] = {
        "reflection_count": len(rows),
        "reported_fcalc_count": len(reported_rows),
        "scale_to_fobs": scale_obs,
        "R1_vs_Fobs_all_rows": r1_obs,
        "R1_vs_Fobs_nonoverlap_rows": r1_nonoverlap,
        "R1_vs_Fobs_overlap_intensity_grouped": r1_grouped,
        "pearson_Fcalc_vs_Fobs": _correlation(observed, scaled_obs),
        "scale_to_reported_Fcalc": scale_reported,
        "R1_recalculated_vs_reported_Fcalc": r1_reported,
        "R1_reported_Fcalc_vs_Fobs": reported_vs_obs_r1,
    }
    return details, metrics


def build_s0_record(case_path: str | Path, output_dir: str | Path) -> dict[str, Any]:
    case_path = Path(case_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    if case["route_decision"]["status"] != "ready_for_s0":
        raise ValueError("case 尚未通过人工确认并进入 ready_for_s0")

    representation = case["representations"]["working"]
    cell = representation["cell"]
    atoms = representation["atoms"]
    dataset = next(
        (
            item for item in case["diffraction_inputs"]
            if item["kind"] in {"hkl_fobs", "hkl_iobs"}
            and item.get("usage") == "compute_and_compare"
        ),
        None,
    )
    if dataset is None:
        available = sorted({item.get("kind", "unknown") for item in case["diffraction_inputs"]})
        raise ValueError(
            "S0逐反射结构因子基线需要 hkl+Fobs 或 hkl+Iobs；当前只有："
            + "、".join(available)
            + "。完整PXRD曲线和峰表的匹配后端尚未接入。"
        )
    details, metrics = calculate_reflection_metrics(cell, atoms, dataset)
    details_path = output_dir / f"S0_Fcalc_{len(details)}_reflections.csv"
    with details_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fields = [
            "datum_id", "h", "k", "l", "d_angstrom", "d_current_cell_angstrom",
            "delta_d_angstrom", "overlap_group", "Fobs", "Iobs", "Fcalc_reported",
            "Fcalc_raw", "Fcalc_scaled_to_Fobs",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(details)

    cif_path = output_dir / "S0_reported_full_cell_P1.cif"
    _write_s0_cif(cif_path, cell, atoms, data_name=f"{case['case_id']}_S0_reported")
    limitations = []
    if any(row.get("overlap_group") for row in dataset["reflections"]):
        limitations.append("部分衍射点存在重叠；程序同时给出逐行和按重叠强度合并的诊断指标。")
    if not any(row.get("reported_f_calculated") is not None for row in dataset["reflections"]):
        limitations.append("来源未提供文献 Fcalc，因此只比较本次计算值与实验 Fobs/Iobs。")
    limitations.append("来源未提供逐反射不确定度时，当前 R1 是未加权诊断值，不等同于带权精修指标。")
    if any(
        (atom.get("displacement_parameters") or {}).get("component_completeness")
        in {"partial", "diagonal_only", "not_reported", "unknown"}
        for atom in atoms
    ):
        limitations.append("部分位移参数不完整；Fcalc仅使用来源中实际提供的分量。")
    metrics["dataset_id"] = dataset["source_dataset_id"]
    metrics["details_csv"] = str(details_path.resolve())
    record = {
        "schema_id": "urn:polycryst:schema:s0-record:1.0.0",
        "schema_version": "1.0.0",
        "s0_id": f"{case['case_id']}.S0_reported",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "stage": "S0_reported",
        "status": "complete_with_warnings" if limitations else "complete",
        "parent_case": {"case_id": case["case_id"], "path": str(case_path.resolve()), "sha256": _sha256(case_path)},
        "structure": {
            "source_representation": "working",
            "coordinate_policy": "文献坐标和实验晶胞保持不变；ASU 仅做对称展开，未做几何优化。",
            "cell": cell,
            "atom_count": len(atoms),
            "cell_composition": case["crystallography_preparation"]["empirical_formula"],
            "occupancy": "全部原子经用户确认采用 1.0",
            "cif_path": str(cif_path.resolve()),
        },
        "scattering_model": {
            "radiation": dataset["radiation"],
            "wavelength_angstrom": dataset["wavelength_angstrom"],
            "atomic_form_factors": "Gemmi IT92 neutral-atom X-ray scattering factors",
            "thermal_motion": "使用各原子来源记录中的 Uiso/Uij；缺失分量不臆造",
            "occupancy_treatment": "user-confirmed full occupancy",
        },
        "reflection_validation": metrics,
        "limitations": limitations,
        "next_step": [
            "人工查看 S0 CIF，确认无限聚合物链和晶胞边界连接。",
            "将 S0 作为不可覆盖基线，建立 S1 固定实验晶胞的 DFT 原子优化输入。",
            f"S1 完成后重新计算相同 {len(details)} 条 Fcalc 并与本 S0 比较。",
        ],
    }
    return record
