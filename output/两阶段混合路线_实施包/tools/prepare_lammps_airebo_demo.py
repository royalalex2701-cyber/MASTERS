#!/usr/bin/env python3
"""Prepare a fixed-cell AIREBO relaxation demo from one generated PE JSON seed.

This is a workflow/installation check.  It is not yet the production ranking
model: AIREBO must first be benchmarked against the held-out PE reference.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("seed_json", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("airebo_file", type=Path)
    parser.add_argument("--replicate", nargs=3, type=int, default=(3, 5, 9), metavar=("NX", "NY", "NZ"))
    args = parser.parse_args()

    seed = json.loads(args.seed_json.read_text(encoding="utf-8"))
    if not args.airebo_file.is_file():
        raise FileNotFoundError(f"AIREBO parameter file not found: {args.airebo_file}")

    nx, ny, nz = args.replicate
    if min(nx, ny, nz) < 1:
        raise ValueError("Replication factors must be positive integers")
    a, b, c = map(float, seed["cell_angstrom"])
    atoms0 = seed["atoms"]

    atoms = []
    atom_id = 1
    type_map = {"C": 1, "H": 2}
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for atom in atoms0:
                    element = atom["element"]
                    if element not in type_map:
                        raise ValueError(f"Unsupported element for CH.airebo: {element}")
                    x, y, z = map(float, atom["position_angstrom"])
                    atoms.append((atom_id, type_map[element], x + ix * a, y + iy * b, z + iz * c))
                    atom_id += 1

    args.output_dir.mkdir(parents=True, exist_ok=True)
    data_path = args.output_dir / f"{seed['id']}_3x5x9.data"
    input_path = args.output_dir / "in.pe_airebo_fixed_cell.lmp"

    lines = [
        f"LAMMPS data generated from {seed['id']} for an AIREBO workflow test",
        "",
        f"{len(atoms)} atoms",
        "2 atom types",
        "",
        f"0.0 {nx * a:.12f} xlo xhi",
        f"0.0 {ny * b:.12f} ylo yhi",
        f"0.0 {nz * c:.12f} zlo zhi",
        "",
        "Masses",
        "",
        "1 12.011 # C",
        "2 1.008  # H",
        "",
        "Atoms # atomic",
        "",
    ]
    lines.extend(f"{i} {t} {x:.12f} {y:.12f} {z:.12f}" for i, t, x, y, z in atoms)
    data_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    potential = args.airebo_file.resolve().as_posix()
    script = f"""# PE fixed-cell atomic relaxation: workflow test only
clear
units metal
dimension 3
boundary p p p
atom_style atomic

read_data {data_path.name}

pair_style airebo 3.0 1 1
pair_coeff * * \"{potential}\" C H

neighbor 2.0 bin
neigh_modify every 1 delay 0 check yes

thermo 20
thermo_style custom step atoms pe press pxx pyy pzz lx ly lz fmax

min_style cg
min_modify dmax 0.05 line quadratic
minimize 1.0e-8 1.0e-10 2000 20000

write_data {seed['id']}_airebo_relaxed.data
write_dump all custom {seed['id']}_airebo_relaxed.lammpstrj id type element x y z modify element C H sort id

print \"PE_AIREBO_FIXED_CELL_TEST_OK\"
"""
    input_path.write_text(script, encoding="utf-8")

    manifest = {
        "purpose": "PE workflow test; not yet a validated production ranking model",
        "source_seed": str(args.seed_json.resolve()),
        "source_seed_id": seed["id"],
        "replication": [nx, ny, nz],
        "unit_cell_angstrom": [a, b, c],
        "supercell_angstrom": [nx * a, ny * b, nz * c],
        "unit_cell_atoms": len(atoms0),
        "supercell_atoms": len(atoms),
        "potential": str(args.airebo_file.resolve()),
        "relaxation": "atomic coordinates only; cell fixed",
        "success_marker": "PE_AIREBO_FIXED_CELL_TEST_OK",
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    readme = f"""# 本步骤做什么

这是 `seed_0001` 的聚乙烯 AIREBO **流程测试**。程序把原来的 12 原子晶胞复制为
`{nx} × {ny} × {nz}` 超胞（{len(atoms)} 个原子），固定晶胞，只优化原子位置。

## 在 LAMMPS-GUI 中运行

1. 在白色编辑器窗口选 **File → Open**。
2. 打开本文件夹中的 `in.pe_airebo_fixed_cell.lmp`。
3. 选 **Run → Run**（或点击绿色运行按钮）。
4. 等待输出末尾出现 `PE_AIREBO_FIXED_CELL_TEST_OK`。

运行成功后会产生：

- `{seed['id']}_airebo_relaxed.data`：优化后的 LAMMPS 结构；
- `{seed['id']}_airebo_relaxed.lammpstrj`：可供 OVITO 查看；
- 原始的 `{seed['id']}.cif` 可作为优化前结构，用于前后对比。

## 科学含义

本步骤只回答“聚乙烯结构能否由 LAMMPS 正常读取和优化”。AIREBO 尚未在本项目中通过
晶格参数、结构保持性和候选排序基准验证，因此此处的能量不能直接用来决定最终结构。
"""
    (args.output_dir / "说明.md").write_text(readme, encoding="utf-8")

    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
