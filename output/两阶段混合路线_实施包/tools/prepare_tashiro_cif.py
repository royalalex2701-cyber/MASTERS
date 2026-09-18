#!/usr/bin/env python3
"""Split the source-report-only Tashiro CIF into search and holdout layers.

This is a deliberately narrow adapter for the accompanying polyethylene
benchmark. It is not a general CIF parser and it never edits the source file.
It uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
from pathlib import Path


NUMBER_WITH_ESD = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)(?:\(\d+\))?$")


def cif_tokens(line: str) -> list[str]:
    return shlex.split(line, posix=True)


def parse_number(value: str):
    if value in {"?", "."}:
        return None
    match = NUMBER_WITH_ESD.match(value)
    if not match:
        raise ValueError(f"Cannot parse CIF number: {value}")
    number = float(match.group(1))
    return int(number) if number.is_integer() and "." not in match.group(1) else number


def parse_cif(text: str):
    lines = text.splitlines()
    scalars: dict[str, str] = {}
    loops: list[tuple[list[str], list[dict[str, str]]]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("_"):
            continue
        parts = cif_tokens(stripped)
        if len(parts) >= 2:
            scalars[parts[0]] = parts[1]

    i = 0
    while i < len(lines):
        if lines[i].strip().lower() != "loop_":
            i += 1
            continue
        i += 1
        columns: list[str] = []
        while i < len(lines) and lines[i].strip().startswith("_"):
            columns.append(lines[i].strip().split()[0])
            i += 1
        rows: list[dict[str, str]] = []
        while i < len(lines):
            stripped = lines[i].strip()
            if not stripped or stripped.startswith("#"):
                i += 1
                continue
            if stripped.lower() == "loop_" or stripped.lower().startswith("data_") or stripped.startswith("_"):
                break
            if stripped == ";":
                raise ValueError("Unexpected multiline value inside a loop")
            values = cif_tokens(stripped)
            if len(values) != len(columns):
                raise ValueError(
                    f"Loop row has {len(values)} values for {len(columns)} columns: {stripped}"
                )
            rows.append(dict(zip(columns, values)))
            i += 1
        loops.append((columns, rows))
    return scalars, loops


def find_loop(loops, required: set[str]):
    for columns, rows in loops:
        if required.issubset(columns):
            return rows
    raise ValueError(f"Required CIF loop not found: {sorted(required)}")


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare search-only and reference-holdout data from the Tashiro PE CIF."
    )
    parser.add_argument("source_cif", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    source = args.source_cif.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if args.out.exists():
        raise FileExistsError(f"Output already exists; choose a new directory: {args.out}")

    raw = source.read_bytes()
    text = raw.decode("utf-8-sig")
    source_hash = hashlib.sha256(raw).hexdigest().upper()
    scalars, loops = parse_cif(text)

    required_scalars = [
        "_chemical_name_common",
        "_cell_length_a",
        "_cell_length_b",
        "_cell_length_c",
        "_symmetry_cell_setting",
        "_symmetry_space_group_name_H-M",
        "_diffrn_radiation_wavelength",
        "_diffrn_measurement_method",
    ]
    missing = [tag for tag in required_scalars if tag not in scalars]
    if missing:
        raise ValueError(f"Required scalar fields missing: {missing}")
    if scalars["_chemical_name_common"].lower() != "polyethylene":
        raise ValueError("This narrow adapter only accepts the polyethylene benchmark")
    if scalars["_symmetry_cell_setting"].lower() != "orthorhombic":
        raise ValueError("Expected the reported orthorhombic cell setting")

    atom_rows = find_loop(
        loops,
        {
            "_atom_site_label",
            "_atom_site_type_symbol",
            "_atom_site_fract_x",
            "_atom_site_fract_y",
            "_atom_site_fract_z",
        },
    )
    reflection_rows = find_loop(
        loops,
        {
            "_refln_index_h",
            "_refln_index_k",
            "_refln_index_l",
            "_refln_d_spacing",
            "_refln_F_meas",
            "_refln_F_calc",
        },
    )

    cell = [parse_number(scalars[f"_cell_length_{axis}"]) for axis in "abc"]
    reported_angles = [scalars.get(f"_cell_angle_{name}", "?") for name in ("alpha", "beta", "gamma")]
    derived_angles = [90.0, 90.0, 90.0]

    search_input = {
        "schema": "pe_geometric_seed_v1",
        "polymer": "polyethylene",
        "chemical_repeat": "CH2",
        "translation_repeat": "C2H4",
        "chains_per_cell": 2,
        "cell_angstrom": cell,
        "cell_angles_deg": derived_angles,
        "cell_angle_provenance": "derived_from_reported_orthorhombic_crystal_system; source values are unknown",
        "space_group_enforced": "P1",
        "reported_space_group_for_validation": scalars["_symmetry_space_group_name_H-M"],
        "source_setting_note": "Reported Pnam setting retained; not renamed to Pnma",
        "source_cif": str(source).replace("\\", "/"),
        "source_sha256": source_hash,
        "assumptions": [
            "all-trans planar infinite PE chains",
            "two chains per cell for the teaching benchmark",
            "fixed reported cell lengths",
            "90 degree angles derived from orthorhombic crystal-system constraint",
            "chain centres at fractional xy=(0.25,0.25),(0.75,0.75)",
            "reference atomic coordinates excluded",
            "Fcalc excluded",
            "no automatic Fobs scoring before reflection audit",
        ],
        "grid": {"angle_count_each_chain": 6, "axial_shift_count": 6},
        "bond_CC_angstrom": 1.54,
        "bond_CH_angstrom": 1.09,
        "min_interchain_distance_angstrom": 1.6,
    }

    experiment_rows = []
    fcalc_rows = []
    for index, row in enumerate(reflection_rows, 1):
        identity = {
            "datum_id": f"refl_{index:03d}",
            "h": int(parse_number(row["_refln_index_h"])),
            "k": int(parse_number(row["_refln_index_k"])),
            "l": int(parse_number(row["_refln_index_l"])),
            "d_angstrom": parse_number(row["_refln_d_spacing"]),
            "overlap_group": None
            if row.get("_polycryst_refln_overlap_group", ".") in {".", "?"}
            else row["_polycryst_refln_overlap_group"],
        }
        experiment_rows.append(
            {
                **identity,
                "F_observed": parse_number(row["_refln_F_meas"]),
                "approved_for_scoring": False,
                "reason": "Reflection independence, overlap repartitioning and uncertainties require review",
            }
        )
        fcalc_rows.append({**identity, "F_calculated_reference": parse_number(row["_refln_F_calc"])})

    experiment_input = {
        "schema": "tashiro_fiber_reflections_review_v1",
        "source_cif": str(source).replace("\\", "/"),
        "source_sha256": source_hash,
        "radiation_type": scalars.get("_diffrn_radiation_type"),
        "wavelength_angstrom": parse_number(scalars["_diffrn_radiation_wavelength"]),
        "measurement_method": scalars["_diffrn_measurement_method"],
        "reported_observed_reflection_count": parse_number(scalars.get("_reflns_number_total", "?")),
        "transcribed_row_count": len(experiment_rows),
        "quantity": "structure_factor_amplitude_F",
        "automatic_scoring_enabled": False,
        "rows": experiment_rows,
    }

    holdout_atoms = []
    for row in atom_rows:
        holdout_atoms.append(
            {
                "label": row["_atom_site_label"],
                "element": row["_atom_site_type_symbol"],
                "fract_x_raw": row["_atom_site_fract_x"],
                "fract_y_raw": row["_atom_site_fract_y"],
                "fract_z_raw": row["_atom_site_fract_z"],
                "fract_xyz": [
                    parse_number(row["_atom_site_fract_x"]),
                    parse_number(row["_atom_site_fract_y"]),
                    parse_number(row["_atom_site_fract_z"]),
                ],
                "occupancy_raw": row.get("_atom_site_occupancy"),
                "U_iso_or_equiv_raw": row.get("_atom_site_U_iso_or_equiv"),
                "adp_type": row.get("_atom_site_adp_type"),
            }
        )

    reference_holdout = {
        "schema": "tashiro_reference_holdout_partial_v1",
        "access_policy": "validation_only_after_candidate_list_and_ranking_are_frozen",
        "source_cif": str(source).replace("\\", "/"),
        "source_sha256": source_hash,
        "limitations": [
            "source CIF does not report explicit symmetry operations",
            "source CIF cell angles and occupancies are unknown",
            "this is an asymmetric-unit coordinate record, not an operational full-cell CIF",
        ],
        "reported_cell_angstrom": cell,
        "reported_cell_angles_raw": reported_angles,
        "reported_space_group_setting": scalars["_symmetry_space_group_name_H-M"],
        "asymmetric_unit_atoms": holdout_atoms,
        "reference_Fcalc_rows": fcalc_rows,
        "reported_refinement": {
            "R_factor_all": parse_number(scalars.get("_refine_ls_R_factor_all", "?")),
            "wR_factor_ref": parse_number(scalars.get("_refine_ls_wR_factor_ref", "?")),
            "structure_factor_coefficient": scalars.get("_refine_ls_structure_factor_coef"),
        },
    }

    manifest = {
        "schema": "cif_blind_split_manifest_v1",
        "source": {
            "path": str(source).replace("\\", "/"),
            "size_bytes": len(raw),
            "sha256": source_hash,
        },
        "search_layer": {
            "files": ["search_input.json", "experiment_input_NEEDS_REVIEW.json"],
            "contains_atomic_coordinates": False,
            "contains_Fcalc": False,
            "automatic_experimental_scoring": False,
        },
        "holdout_layer": {
            "file": "reference_holdout_partial.json",
            "contains_atomic_coordinates": True,
            "contains_Fcalc": True,
            "use": "validation_only",
        },
    }

    args.out.mkdir(parents=True)
    write_json(args.out / "search_input.json", search_input)
    write_json(args.out / "experiment_input_NEEDS_REVIEW.json", experiment_input)
    write_json(args.out / "reference_holdout_partial.json", reference_holdout)
    write_json(args.out / "split_manifest.json", manifest)

    overlap_count = sum(row["overlap_group"] is not None for row in experiment_rows)
    report = f"""# CIF盲拆分审计报告

源文件：`{source}`

SHA-256：`{source_hash}`

## 搜索层

- 晶胞长度：{cell} Å。
- 晶胞角：源文件为 {reported_angles}；搜索输入中的 `[90, 90, 90]` 由正交晶系约束推导。
- 原始空间群设置：`{scalars['_symmetry_space_group_name_H-M']}`；几何候选仍在P1中显式生成。
- 原子坐标：未导入。
- Fcalc：未导入。
- Fobs：导出到待审核文件，自动评分关闭。

## 反射审计状态

- 论文报告观测反射数：{experiment_input['reported_observed_reflection_count']}。
- 当前表格行数：{len(experiment_rows)}。
- 属于重叠组的表格行数：{overlap_count}。
- 实验量：结构因子振幅F，不是普通粉末峰高。

## 隔离参考层

- 不对称单元原子数：{len(holdout_atoms)}。
- 参考Fcalc行数：{len(fcalc_rows)}。
- 参考层只允许在候选列表、参数和排名冻结后用于验收。
- 因缺少显式对称操作、占位率和源报告晶胞角，该参考层仍是部分记录，不能冒充完整可计算CIF。
"""
    (args.out / "audit_report.md").write_text(report, encoding="utf-8")
    print(f"Prepared blind split in {args.out.resolve()}")
    print(f"Search reflections: {len(experiment_rows)}; holdout atoms: {len(holdout_atoms)}")


if __name__ == "__main__":
    main()

