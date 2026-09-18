"""PE teaching example: audit -> geometric seeds -> optional QE inputs.

Standard library only. No energy calculation and no structure determination.
The chain centres, cell and all-trans conformation are explicit priors.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def value(obj):
    return obj.get("value") if isinstance(obj, dict) else obj


def new_dir(path):
    path = Path(path)
    if path.exists():
        raise ValueError(f"输出目录已存在，请另选一个目录以保留旧结果：{path}")
    path.mkdir(parents=True)
    return path


def audit(source, destination):
    source = Path(source)
    data = read_json(source)
    if "source_report" in data:
        report = data["source_report"]
        cells = report.get("unit_cells", [])
        if len(cells) != 1:
            raise ValueError("本教学适配器要求恰好一个晶胞；多个晶胞需要先选择目标相态。")
        cell = cells[0]
        if value(cell.get("crystal_system")) != "orthorhombic":
            raise ValueError("本教学适配器仅支持正交聚乙烯晶胞。")
        lengths = [value(cell.get("length_" + ax)) for ax in "abc"]
        for ax in "abc":
            if cell.get("length_" + ax, {}).get("unit") != "angstrom":
                raise ValueError("晶胞长度必须明确使用 angstrom；请先审核单位。")
        refs = []
        for ds in report.get("datasets", []):
            if ds.get("dataset_type") == "structure_factor_table":
                for r in ds.get("reflections", []):
                    refs.append({
                        "datum_id": r.get("datum_id"),
                        "h": value(r.get("index_h")),
                        "k": value(r.get("index_k")),
                        "l": value(r.get("index_l")),
                        "d_angstrom": value(r.get("d_spacing")),
                        "F_observed": value(r.get("f_measured")),
                    })
        details = {
            "coordinate_models_present": bool(report.get("structure_models")),
            "datasets": [{k: d.get(k) for k in ["dataset_id", "dataset_type", "availability"]}
                         for d in report.get("datasets", [])],
        }
    elif data.get("schema") == "pe_teaching_extraction_v1":
        lengths = data["cell_angstrom"]
        refs = data["reflection_rows_for_review"]
        details = data["source_audit_context"]
    else:
        raise ValueError("输入格式不支持；本例不是任意聚合物 JSON 的自动适配器。")
    if len(lengths) != 3 or any(not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in lengths):
        raise ValueError("晶胞参数不完整或无效。")
    out = new_dir(destination)
    config = {
        "schema": "pe_geometric_seed_v1", "polymer": "polyethylene",
        "chemical_repeat": "CH2", "translation_repeat": "C2H4",
        "chains_per_cell": 2, "cell_angstrom": lengths,
        "cell_angles_deg": [90, 90, 90], "space_group_enforced": "P1",
        "source_setting_note": "Input cell retained. Pnam is not renamed to Pnma.",
        "assumptions": ["all-trans planar infinite PE chains", "fixed experimental cell",
                        "chain centres at fractional xy=(0.25,0.25),(0.75,0.75)",
                        "no reference atomic coordinates used", "no intensity scoring"],
        "grid": {"angle_count_each_chain": 6, "axial_shift_count": 6},
        "bond_CC_angstrom": 1.54, "bond_CH_angstrom": 1.09,
        "min_interchain_distance_angstrom": 1.6,
    }
    write_json(out / "search_input.json", config)
    review = [{**r, "approved_for_scoring": False,
               "reason": "Independence, overlap allocation and uncertainties require review"} for r in refs]
    write_json(out / "reflections_NEEDS_REVIEW.json", review)
    evidence = {"source_filename": source.name,
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "reflection_row_count": len(refs), "Fcalc_imported": False,
                "reference_coordinates_imported": False,
                "derived_density_used_as_observation": False,
                "intensity_scoring_enabled": False, "source_context": details}
    write_json(out / "audit.json", evidence)
    text = f"""# 输入审计结果

源文件：{source.name}

- 读到 {len(refs)} 行反射记录；这不是独立反射数量的声明。
- 晶胞：{lengths} Å。正交晶胞是此教学适配器的前提。
- 已知坐标、Fcalc、派生密度均未进入搜索输入。
- 所有反射强度默认待复核，没有进入评分。
- 本例没有图像像素，也没有构造虚假的连续实验谱。

search_input.json 可用于生成有先验的几何候选。
reflections_NEEDS_REVIEW.json 仅用于审核，不可自动用来宣称唯一结构。
从原文件提取数值不等于完成对原始论文的人工核验。
"""
    (out / "audit_report.md").write_text(text, encoding="utf-8")
    print(f"审计完成：{out}；反射行数 {len(refs)}；强度评分关闭。")
    return out / "search_input.json"


def make_atoms(cell, phi1, phi2, shift, cc, ch):
    c = cell[2]
    if not 0 < c / 2 < cc:
        raise ValueError("c 与 C-C 键长不兼容，无法构建此平面链。")
    transverse = math.sqrt(cc * cc - (c / 2) ** 2)
    hx = cc / (3 * transverse)
    if hx >= 1:
        raise ValueError("该参数组合无法构造合理的初始 C-C-H 几何。")
    hy = math.sqrt(1 - hx * hx)
    atoms, bonds = [], []
    for chain, (phi, centre, dz) in enumerate([(phi1, .25, 0), (phi2, .75, shift)]):
        angle = math.radians(phi)
        cos, sin = math.cos(angle), math.sin(angle)
        offset = len(atoms)
        for carbon in [0, 1]:
            sign = 1 if carbon == 0 else -1
            x0, z0 = sign * transverse / 2, (carbon / 2 + dz) * c
            local = [("C", x0, 0), ("H", x0 + sign * ch * hx, ch * hy),
                     ("H", x0 + sign * ch * hx, -ch * hy)]
            for symbol, x, y in local:
                xyz = [centre * cell[0] + x * cos - y * sin,
                       centre * cell[1] + x * sin + y * cos, z0]
                atoms.append({"element": symbol, "chain_id": chain,
                              "position_angstrom": xyz})
            base = offset + carbon * 3
            bonds.extend([{"i": base, "j": base + n, "image_j": [0, 0, 0], "order": 1} for n in [1, 2]])
        bonds.extend([{"i": offset, "j": offset + 3, "image_j": [0, 0, 0], "order": 1},
                      {"i": offset + 3, "j": offset, "image_j": [0, 0, 1], "order": 1}])
    return atoms, bonds


def min_interchain(atoms, cell):
    distances = []
    for a, b in itertools.combinations(atoms, 2):
        if a["chain_id"] == b["chain_id"]:
            continue
        delta = [(x - y) - round((x - y) / length) * length
                 for x, y, length in zip(a["position_angstrom"], b["position_angstrom"], cell)]
        distances.append(math.sqrt(sum(t * t for t in delta)))
    return min(distances)


def verify_generated(atoms, bonds, cell, cc, ch):
    counts = {e: sum(a["element"] == e for a in atoms) for e in ["C", "H"]}
    if counts != {"C": 4, "H": 8}:
        raise ValueError("胞内组成错误。")
    degree = [0] * len(atoms)
    for b in bonds:
        ai, aj = atoms[b["i"]], atoms[b["j"]]
        d = math.sqrt(sum((aj["position_angstrom"][k] + b["image_j"][k] * cell[k]
                           - ai["position_angstrom"][k]) ** 2 for k in range(3)))
        target = cc if ai["element"] == aj["element"] == "C" else ch
        if abs(d - target) > 1e-8:
            raise ValueError("周期键长检查失败。")
        degree[b["i"]] += 1
        degree[b["j"]] += 1
    if any(degree[i] != (4 if a["element"] == "C" else 1) for i, a in enumerate(atoms)):
        raise ValueError("价数检查失败。")


def write_cif(path, identifier, atoms, cell):
    lines = [f"data_{identifier}", "# Geometric seed only. Not an optimized prediction.",
             f"_cell_length_a {cell[0]:.9f}", f"_cell_length_b {cell[1]:.9f}",
             f"_cell_length_c {cell[2]:.9f}", "_cell_angle_alpha 90", "_cell_angle_beta 90",
             "_cell_angle_gamma 90", "_symmetry_space_group_name_H-M 'P 1'",
             "_symmetry_Int_Tables_number 1", "loop_", "_space_group_symop_operation_xyz", "'x,y,z'",
             "loop_", "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x",
             "_atom_site_fract_y", "_atom_site_fract_z", "_atom_site_occupancy"]
    counts = {"C": 0, "H": 0}
    for a in atoms:
        e = a["element"]
        counts[e] += 1
        frac = [p / l % 1 for p, l in zip(a["position_angstrom"], cell)]
        lines.append(f"{e}{counts[e]} {e} " + " ".join(f"{x:.10f}" for x in frac) + " 1")
    Path(path).write_text("\n".join(lines) + "\n", encoding="ascii")


def generate(config_path, destination):
    config = read_json(config_path)
    if config.get("schema") != "pe_geometric_seed_v1" or config.get("polymer") != "polyethylene":
        raise ValueError("仅支持本例的聚乙烯输入。")
    cell, cc, ch = config["cell_angstrom"], config["bond_CC_angstrom"], config["bond_CH_angstrom"]
    n, m = config["grid"]["angle_count_each_chain"], config["grid"]["axial_shift_count"]
    if not (isinstance(n, int) and isinstance(m, int) and 1 <= n <= 24 and 1 <= m <= 24):
        raise ValueError("教学网格每个维度需为 1-24 的整数。")
    out = new_dir(destination)
    rows = []
    for index, (p, q, r) in enumerate(itertools.product(range(n), range(n), range(m)), 1):
        phi1, phi2, dz = 180 * p / n, 180 * q / n, r / m
        atoms, bonds = make_atoms(cell, phi1, phi2, dz, cc, ch)
        verify_generated(atoms, bonds, cell, cc, ch)
        closest = min_interchain(atoms, cell)
        passed = closest >= config["min_interchain_distance_angstrom"]
        identifier = f"seed_{index:04d}"
        row = {"id": identifier, "phi1_deg": phi1, "phi2_deg": phi2, "shift_c_fraction": dz,
               "min_interchain_A": round(closest, 6), "geometry_pass": passed,
               "energy_eV": None, "experimental_score": None, "status": "unrelaxed"}
        rows.append(row)
        if passed:
            write_cif(out / f"{identifier}.cif", identifier, atoms, cell)
            write_json(out / f"{identifier}.json", {**row, "cell_angstrom": cell,
                       "atoms": atoms, "periodic_bonds": bonds, "assumptions": config["assumptions"]})
    with (out / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    survived = sum(r["geometry_pass"] for r in rows)
    write_json(out / "summary.json", {"total_grid_points": len(rows), "geometry_pass": survived,
               "rejected_by_distance": len(rows) - survived, "symmetry_deduplicated": False,
               "DFT_or_MM_performed": False, "prediction_completed": False,
               "note": "Distance is a geometric filter, not energy or experimental evidence."})
    print(f"尝试 {len(rows)} 个网格起点，几何通过 {survived} 个。能量及实验评分为空。")
    return next((out / (r["id"] + ".json") for r in rows if r["geometry_pass"]), None)


def qe_input(seed_path, pseudo_dir, carbon, hydrogen, destination, ecutwfc, ecutrho):
    seed = read_json(seed_path)
    if not seed.get("geometry_pass") or len(seed.get("atoms", [])) != 12:
        raise ValueError("请选择本例生成的合格聚乙烯候选 JSON。")
    pseudo_dir = Path(pseudo_dir)
    for element, filename in [("C", carbon), ("H", hydrogen)]:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
            raise ValueError("赝势文件名请仅用英文字母、数字、点、横线或下划线。")
        path = pseudo_dir / filename
        if not path.is_file():
            raise ValueError(f"未找到实际赝势文件：{path}")
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r'element\s*=\s*[\"\x27]\s*' + element + r'\s*[\"\x27]', text):
            raise ValueError(f"无法确认 {filename} 的 UPF 元素标记为 {element}；请使用明确的 UPF v2 文件。")
        if "PBE" not in text.upper():
            raise ValueError(f"无法确认 {filename} 为 PBE 赝势。")
    if not (0 < ecutwfc <= ecutrho):
        raise ValueError("截断能应满足 0 < ecutwfc <= ecutrho，单位 Ry。")
    out = new_dir(destination)
    (out / "pseudo").mkdir()
    import shutil
    for filename in [carbon, hydrogen]:
        shutil.copy2(pseudo_dir / filename, out / "pseudo" / filename)
    (out / "scratch").mkdir()
    lines = ["&CONTROL", " calculation='relax',", " prefix='pe',", " pseudo_dir='./pseudo/',",
             " outdir='./scratch/',", " tprnfor=.true.,", " tstress=.true.,", " nstep=200,",
             " etot_conv_thr=1.0d-5,", " forc_conv_thr=4.0d-4,", "/", "&SYSTEM", " ibrav=0,",
             " nat=12,", " ntyp=2,", f" ecutwfc={ecutwfc},", f" ecutrho={ecutrho},",
             " input_dft='PBE',", " vdw_corr='grimme-d3',", " dftd3_version=4,",
             " occupations='fixed',", " nosym=.true.,", "/", "&ELECTRONS", " conv_thr=1.0d-8,",
             " electron_maxstep=150,", " mixing_beta=0.3,", "/", "&IONS", " ion_dynamics='bfgs',", "/",
             "ATOMIC_SPECIES", f"C 12.011 {carbon}", f"H 1.008 {hydrogen}", "CELL_PARAMETERS angstrom"]
    for i in range(3):
        lines.append(" ".join(f"{seed['cell_angstrom'][i] if i == j else 0:.10f}" for j in range(3)))
    lines.append("ATOMIC_POSITIONS crystal")
    for atom in seed["atoms"]:
        frac = [x / l % 1 for x, l in zip(atom["position_angstrom"], seed["cell_angstrom"])]
        lines.append(atom["element"] + " " + " ".join(f"{f:.10f}" for f in frac))
    lines += ["K_POINTS automatic", "3 4 8 0 0 0"]
    (out / "pe_relax.in").write_text("\n".join(lines) + "\n", encoding="ascii")
    write_json(out / "provenance.json", {"seed": str(seed_path), "energy_model": "PBE-D3(BJ)",
               "not_same_as": "PSP2020 vdW-DF2 or USPEX2014 PBE-TS", "ecutwfc_Ry": ecutwfc,
               "ecutrho_Ry": ecutrho, "convergence_tested": False, "calculation_executed": False,
               "pseudopotential_sha256": {f: hashlib.sha256((pseudo_dir / f).read_bytes()).hexdigest()
                                         for f in [carbon, hydrogen]}})
    print(f"输入文件已生成：{out / 'pe_relax.in'}；尚未运行能量计算。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run local audit and geometric seed generation")
    demo.add_argument("--out", default="demo_results")
    au = commands.add_parser("audit")
    au.add_argument("input")
    au.add_argument("--out", required=True)
    ge = commands.add_parser("generate")
    ge.add_argument("input")
    ge.add_argument("--out", required=True)
    qe = commands.add_parser("qe-input")
    qe.add_argument("seed")
    qe.add_argument("--pseudo-dir", required=True)
    qe.add_argument("--carbon", required=True)
    qe.add_argument("--hydrogen", required=True)
    qe.add_argument("--ecutwfc", type=float, required=True)
    qe.add_argument("--ecutrho", type=float, required=True)
    qe.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "demo":
        out = new_dir(args.out)
        config = audit(ROOT / "pe_example_extraction.json", out / "audit")
        generate(config, out / "candidates")
    elif args.command == "audit":
        audit(args.input, args.out)
    elif args.command == "generate":
        generate(args.input, args.out)
    elif args.command == "qe-input":
        qe_input(args.seed, args.pseudo_dir, args.carbon, args.hydrogen, args.out, args.ecutwfc, args.ecutrho)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        print(f"未完成：{exc}", file=sys.stderr)
        sys.exit(1)
