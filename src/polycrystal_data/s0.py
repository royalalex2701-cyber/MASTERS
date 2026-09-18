"""Tashiro 聚乙烯的正式 S0 建立与 59 行结构因子回归。"""

from __future__ import annotations

import cmath
import csv
import json
import math
import os
import stat
from collections import defaultdict
from pathlib import Path
from typing import Any

import gemmi

from .models import DataRole, DerivationEvent, FileArtifact, ProvenancedValue
from .provenance import sha256_file, write_json_new
from .validation import recommend_route, run_three_level_validation


CROMER_MANN = {
    "H": ([0.493002, 0.322912, 0.140191, 0.040810], [10.5109, 26.1257, 3.14236, 57.7997], 0.003038),
    "C": ([2.31000, 1.02000, 1.58860, 0.865000], [20.8439, 10.2075, 0.568700, 51.6512], 0.215600),
}


def _atomic_form_factor(element: str, s: float) -> float:
    aa, bb, cc = CROMER_MANN[element]
    return sum(a * math.exp(-b * s * s) for a, b in zip(aa, bb)) + cc


def _thermal_factor(atom, h: int, k: int, l: int, cell) -> float:
    adp = atom.adp
    if not adp:
        raise ValueError(f"原子 {atom.atom_site_id} 缺少位移参数，不能复现 Tashiro Fcalc。")
    if adp.get("parameterization") == "Uiso":
        uiso = adp.get("uiso")
        if uiso is None:
            raise ValueError(f"原子 {atom.atom_site_id} 的 Uiso 为空。")
        reciprocal_square = (h / cell.a_angstrom) ** 2 + (k / cell.b_angstrom) ** 2 + (l / cell.c_angstrom) ** 2
        return math.exp(-2.0 * math.pi**2 * uiso * reciprocal_square)
    if adp.get("parameterization") == "Uij":
        u11, u22, u33 = adp.get("u11"), adp.get("u22"), adp.get("u33")
        if None in (u11, u22, u33):
            raise ValueError(f"原子 {atom.atom_site_id} 缺少 U11/U22/U33。")
        exponent = -2.0 * math.pi**2 * (
            u11 * (h / cell.a_angstrom) ** 2
            + u22 * (k / cell.b_angstrom) ** 2
            + u33 * (l / cell.c_angstrom) ** 2
        )
        return math.exp(exponent)
    raise ValueError(f"不支持的位移参数类型: {adp.get('parameterization')}")


def _f_amplitude(atoms, cell, reflection) -> float:
    h, k, l = reflection.h, reflection.k, reflection.l
    d = reflection.d_angstrom
    if d is None:
        d = gemmi.UnitCell(
            cell.a_angstrom,
            cell.b_angstrom,
            cell.c_angstrom,
            cell.alpha_deg,
            cell.beta_deg,
            cell.gamma_deg,
        ).calculate_d([h, k, l])
    s = 1.0 / (2.0 * d)
    total = 0.0j
    for atom in atoms:
        if atom.element not in CROMER_MANN:
            raise ValueError(f"当前 S0 回归尚未登记元素 {atom.element} 的散射因子。")
        occupancy = atom.occupancy if atom.occupancy is not None else 1.0
        x, y, z = atom.fractional_xyz
        total += (
            occupancy
            * _atomic_form_factor(atom.element, s)
            * _thermal_factor(atom, h, k, l, cell)
            * cmath.exp(2j * math.pi * (h * x + k * y + l * z))
        )
    return abs(total)


def _scale_and_r1(observed: list[float], calculated: list[float]) -> tuple[float, float, list[float]]:
    denominator = sum(value * value for value in calculated)
    if denominator == 0:
        raise ValueError("计算结构因子全部为零，无法缩放。")
    scale = sum(obs * calc for obs, calc in zip(observed, calculated)) / denominator
    scaled = [scale * value for value in calculated]
    r1 = sum(abs(obs - calc) for obs, calc in zip(observed, scaled)) / sum(abs(value) for value in observed)
    return scale, r1, scaled


def _correlation(first: list[float], second: list[float]) -> float:
    mean_first = sum(first) / len(first)
    mean_second = sum(second) / len(second)
    numerator = sum((x - mean_first) * (y - mean_second) for x, y in zip(first, second))
    denominator = math.sqrt(
        sum((x - mean_first) ** 2 for x in first)
        * sum((y - mean_second) ** 2 for y in second)
    )
    return numerator / denominator if denominator else 0.0


def _grouped_vectors(reflections, calculated: list[float]) -> tuple[list[float], list[float]]:
    groups: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for reflection, value in zip(reflections, calculated):
        key = reflection.overlap_group or reflection.reflection_id
        groups[key][0] += float(reflection.f_observed) ** 2
        groups[key][1] += value**2
    return (
        [math.sqrt(value[0]) for value in groups.values()],
        [math.sqrt(value[1]) for value in groups.values()],
    )


def _artifact(path: Path, artifact_id: str, role: str, media_type: str) -> FileArtifact:
    try:
        os.chmod(path, stat.S_IREAD)
    except OSError:
        pass
    return FileArtifact(
        artifact_id=artifact_id,
        role=role,
        original_path=str(path.resolve()),
        snapshot_path=str(path.resolve()),
        sha256=sha256_file(path),
        size_bytes=path.stat().st_size,
        media_type=media_type,
        read_only_snapshot=True,
    )


def _write_s0_cif(record, path: Path) -> None:
    working = record.normalized.polymer_working_representation
    cell = working.cell
    atoms = working.coordinates.atoms
    lines = [
        "data_tashiro_pe_S0_reported_full_cell",
        "# S0 MODEL: coordinates and cell are unchanged from the source-derived full cell.",
        "# Source occupancies were unreported; occupancy 1.0 is an explicit program-branch assumption.",
        "_audit_creation_method 'polycrystal-data S0 reported model v1'",
        f"_cell_length_a {cell.a_angstrom:.10g}",
        f"_cell_length_b {cell.b_angstrom:.10g}",
        f"_cell_length_c {cell.c_angstrom:.10g}",
        f"_cell_angle_alpha {cell.alpha_deg:.10g}",
        f"_cell_angle_beta {cell.beta_deg:.10g}",
        f"_cell_angle_gamma {cell.gamma_deg:.10g}",
        "_space_group_name_H-M_alt 'P 1'",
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
        x, y, z = atom.fractional_xyz
        lines.append(f"{atom.label} {atom.element} {x:.10g} {y:.10g} {z:.10g} 1")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


def build_s0_reported(record, output_directory: str | Path):
    """建立带显式满占位假设的 S0 分支并复算 59 行 Fcalc。"""

    prepared = record.model_copy(deep=True)
    if prepared.processing.crystallography is None or not prepared.processing.crystallography.automatic_steps_complete:
        raise ValueError("晶体学自动准备尚未通过，不能建立 S0。")
    working = prepared.normalized.polymer_working_representation
    if working.cell is None or working.coordinates is None:
        raise ValueError("缺少完整晶胞工作表示。")
    experiment = prepared.normalized.experiment
    dataset = next((item for item in experiment.datasets if item.kind == "hkl_fobs"), None)
    if dataset is None or len(dataset.reflections) != 59:
        raise ValueError("正式 Tashiro S0 回归要求当前已转录的 59 行 hkl/Fobs。")
    if any(item.f_observed is None or item.f_calculated_reported is None for item in dataset.reflections):
        raise ValueError("Fobs 或文献 Fcalc 存在空值。")

    for assumption in prepared.processing.assumptions:
        if assumption.assumption_id == "full_occupancy_pending_confirmation":
            assumption.status = "accepted"
            assumption.accepted_by = "program_branch"
            assumption.acceptance_note = "仅在 S0 模型分支采用 1.0；原始和规范化来源坐标仍保留 occupancy=null。"
        if assumption.assumption_id == "candidate_cell_contents_pending_symmetry_check":
            assumption.status = "accepted"
            assumption.accepted_by = "program_branch"
            assumption.acceptance_note = "Gemmi 展开得到 C4H8，周期拓扑与 spglib #62 检查通过。"

    calculated = [_f_amplitude(working.coordinates.atoms, working.cell, item) for item in dataset.reflections]
    observed = [float(item.f_observed) for item in dataset.reflections]
    reported = [float(item.f_calculated_reported) for item in dataset.reflections]
    scale, r1_all, scaled = _scale_and_r1(observed, calculated)
    nonoverlap_indices = [index for index, item in enumerate(dataset.reflections) if item.overlap_group is None]
    _, r1_nonoverlap, _ = _scale_and_r1(
        [observed[index] for index in nonoverlap_indices],
        [calculated[index] for index in nonoverlap_indices],
    )
    grouped_observed, grouped_calculated = _grouped_vectors(dataset.reflections, calculated)
    _, r1_grouped, _ = _scale_and_r1(grouped_observed, grouped_calculated)
    _, r1_vs_reported, _ = _scale_and_r1(reported, calculated)
    _, reported_vs_obs_r1, _ = _scale_and_r1(observed, reported)

    gemmi_cell = gemmi.UnitCell(
        working.cell.a_angstrom,
        working.cell.b_angstrom,
        working.cell.c_angstrom,
        working.cell.alpha_deg,
        working.cell.beta_deg,
        working.cell.gamma_deg,
    )
    detail_rows: list[dict[str, Any]] = []
    maximum_d_difference = 0.0
    for reflection, raw_calc, scaled_calc in zip(dataset.reflections, calculated, scaled):
        d_cell = gemmi_cell.calculate_d([reflection.h, reflection.k, reflection.l])
        d_difference = abs(d_cell - reflection.d_angstrom)
        maximum_d_difference = max(maximum_d_difference, d_difference)
        detail_rows.append(
            {
                "reflection_id": reflection.reflection_id,
                "h": reflection.h,
                "k": reflection.k,
                "l": reflection.l,
                "d_reported_angstrom": reflection.d_angstrom,
                "d_from_cell_angstrom": d_cell,
                "overlap_group": reflection.overlap_group,
                "F_observed": reflection.f_observed,
                "F_calculated_reported": reflection.f_calculated_reported,
                "F_calculated_S0_raw": raw_calc,
                "F_calculated_S0_scaled": scaled_calc,
            }
        )

    output_dir = Path(output_directory).resolve()
    structure_dir = output_dir / "structure"
    diffraction_dir = output_dir / "diffraction"
    reports_dir = output_dir / "reports"
    cif_path = structure_dir / "tashiro_PE_S0_reported_full_cell_P1.cif"
    _write_s0_cif(prepared, cif_path)
    diffraction_dir.mkdir(parents=True, exist_ok=True)
    csv_path = diffraction_dir / "tashiro_S0_Fcalc_59_rows.csv"
    with csv_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(detail_rows[0]))
        writer.writeheader()
        writer.writerows(detail_rows)

    summary = {
        "status": "S0_complete_with_explicit_program_branch_assumptions",
        "row_count": len(detail_rows),
        "limitations": [
            "论文报告 68 个观测反射，当前只转录 59 行。",
            "来源对重叠反射做过迭代强度分配。",
            "反射不确定度未报告。",
            "来源逐原子占有率未报告；本 S0 分支显式采用 1.0。",
        ],
        "scale_to_Fobs": scale,
        "R1_all_59_rows": r1_all,
        "R1_nonoverlap_rows": r1_nonoverlap,
        "R1_overlap_intensity_grouped": r1_grouped,
        "pearson_F_all_rows": _correlation(observed, scaled),
        "implementation_validation_R1_vs_reported_Fcalc": r1_vs_reported,
        "source_reported_Fcalc_R1_vs_Fobs": reported_vs_obs_r1,
        "maximum_abs_d_difference_angstrom": maximum_d_difference,
        "method": {
            "scattering_factors": "Cromer-Mann neutral atom coefficients for C and H",
            "thermal_factors": "reported diagonal carbon Uij and hydrogen Uiso in source Pnam axes",
            "overlap_metric": "sum F^2 within each reported overlap group, then compare square roots",
        },
    }
    summary_path = write_json_new(reports_dir / "tashiro_S0_summary_v1.json", summary)

    cif_artifact = _artifact(cif_path, "tashiro_s0_cif", "S0_structure", "chemical/x-cif")
    csv_artifact = _artifact(csv_path, "tashiro_s0_fcalc_table", "S0_diffraction_table", "text/csv")
    summary_artifact = _artifact(summary_path, "tashiro_s0_summary", "S0_validation_summary", "application/json")
    prepared.parent_record_id = record.record_id
    prepared.record_id = "tashiro_1997_orthorhombic_pe_S0_reported_v1"
    prepared.results.s0.status = "complete"
    prepared.results.s0.structure_artifact = cif_artifact
    prepared.results.s0.output_artifacts = [csv_artifact, summary_artifact]
    prepared.results.s0.cell = working.cell.model_copy(deep=True)
    prepared.results.s0.diffraction_metrics = {
        "row_count": str(len(detail_rows)),
        "R1_all_59_rows": r1_all,
        "R1_nonoverlap_rows": r1_nonoverlap,
        "R1_overlap_intensity_grouped": r1_grouped,
        "pearson_F_all_rows": _correlation(observed, scaled),
        "implementation_validation_R1_vs_reported_Fcalc": r1_vs_reported,
        "maximum_abs_d_difference_angstrom": maximum_d_difference,
    }
    prepared.results.s0.notes = [
        "S0 保持来源晶胞和来源派生坐标不变。",
        "占有率 1.0 只属于本 S0 建模分支；raw_source 与 normalized source 均未覆盖。",
        "59 行结果用于实现回归，不等同于重新完成原文 68 反射精修。",
    ]
    prepared.processing.derivations.append(
        DerivationEvent(
            derivation_id="build_tashiro_s0_reported",
            event_type="S0_structure_and_diffraction_validation",
            input_paths=[
                "normalized.polymer_working_representation",
                "normalized.experiment.datasets[hkl_fobs]",
            ],
            output_paths=["results.s0"],
            rule_id="TASHIRO_S0_FCALC_CROMER_MANN_ADP_V1",
            method="保持晶胞与坐标不变，以显式满占位假设计算 59 行 Fcalc，并与 Fobs/文献 Fcalc 分别比较。",
            automatically_applied=True,
            assumptions=["unreported atom occupancies are 1.0 in this S0 branch only"],
        )
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared, summary

