#!/usr/bin/env python3
"""Expand Tashiro's Pnam asymmetric unit and prepare an AIREBO benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


PNAM_OPERATIONS = (
    lambda x, y, z: (x, y, z),
    lambda x, y, z: (-x, -y, -z),
    lambda x, y, z: (-x, -y, z + 0.5),
    lambda x, y, z: (x, y, -z + 0.5),
    lambda x, y, z: (x + 0.5, -y + 0.5, -z + 0.5),
    lambda x, y, z: (-x + 0.5, y + 0.5, z + 0.5),
    lambda x, y, z: (-x + 0.5, y + 0.5, -z),
    lambda x, y, z: (x + 0.5, -y + 0.5, z),
)


def wrap(value: float) -> float:
    return value % 1.0


def expand_atom(frac):
    unique = []
    for operation in PNAM_OPERATIONS:
        point = tuple(wrap(v) for v in operation(*frac))
        key = tuple(round(v, 8) for v in point)
        if key not in {tuple(round(v, 8) for v in old) for old in unique}:
            unique.append(point)
    return unique


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("holdout_json", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("airebo_file", type=Path)
    args = parser.parse_args()

    source = json.loads(args.holdout_json.read_text(encoding="utf-8"))
    a, b, c = map(float, source["reported_cell_angstrom"])
    full_atoms = []
    for atom in source["asymmetric_unit_atoms"]:
        orbit = expand_atom(atom["fract_xyz"])
        if len(orbit) != 4:
            raise ValueError(f"Expected Pnam 4c multiplicity for {atom['label']}; got {len(orbit)}")
        for fx, fy, fz in orbit:
            full_atoms.append((atom["element"], fx, fy, fz, atom["label"]))
    if len(full_atoms) != 12:
        raise ValueError(f"Expected C4H8 unit cell; got {len(full_atoms)} atoms")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    cif = [
        "data_tashiro_reference_full_cell_P1",
        "_audit_creation_method 'Pnam expansion of source-reported asymmetric unit'",
        "_symmetry_space_group_name_H-M 'P 1'",
        "_symmetry_Int_Tables_number 1",
        f"_cell_length_a {a:.8f}",
        f"_cell_length_b {b:.8f}",
        f"_cell_length_c {c:.8f}",
        "_cell_angle_alpha 90",
        "_cell_angle_beta 90",
        "_cell_angle_gamma 90",
        "loop_",
        "_atom_site_label",
        "_atom_site_type_symbol",
        "_atom_site_fract_x",
        "_atom_site_fract_y",
        "_atom_site_fract_z",
        "_atom_site_occupancy",
    ]
    element_count = {"C": 0, "H": 0}
    for element, fx, fy, fz, _ in full_atoms:
        element_count[element] += 1
        cif.append(f"{element}{element_count[element]} {element} {fx:.8f} {fy:.8f} {fz:.8f} 1.0")
    (args.output_dir / "tashiro_reference_full_cell_P1.cif").write_text("\n".join(cif) + "\n", encoding="utf-8")

    nx, ny, nz = 3, 5, 9
    atom_rows = []
    atom_id = 1
    type_map = {"C": 1, "H": 2}
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for element, fx, fy, fz, _ in full_atoms:
                    atom_rows.append((atom_id, type_map[element], (fx + ix) * a, (fy + iy) * b, (fz + iz) * c))
                    atom_id += 1
    data = [
        "Tashiro 1997 PE full-cell coordinates expanded from Pnam asymmetric unit",
        "",
        f"{len(atom_rows)} atoms",
        "2 atom types",
        "",
        f"0.0 {nx*a:.12f} xlo xhi",
        f"0.0 {ny*b:.12f} ylo yhi",
        f"0.0 {nz*c:.12f} zlo zhi",
        "",
        "Masses",
        "",
        "1 12.011 # C",
        "2 1.008  # H",
        "",
        "Atoms # atomic",
        "",
    ]
    data.extend(f"{i} {t} {x:.12f} {y:.12f} {z:.12f}" for i, t, x, y, z in atom_rows)
    (args.output_dir / "tashiro_reference_3x5x9.data").write_text("\n".join(data) + "\n", encoding="utf-8")

    potential = args.airebo_file.resolve().as_posix()
    lmp = f"""# Strict AIREBO benchmark starting from Tashiro's reported coordinates
clear
units metal
dimension 3
boundary p p p
atom_style atomic
read_data tashiro_reference_3x5x9.data
pair_style airebo 3.0 1 1
pair_coeff * * \"{potential}\" C H
neighbor 2.0 bin
neigh_modify every 1 delay 0 check yes
thermo 20
thermo_style custom step atoms pe press pxx pyy pzz lx ly lz fmax

# Stage 1: relax atoms while holding the experimental cell fixed.
min_style cg
min_modify dmax 0.05 line quadratic
minimize 1.0e-8 1.0e-10 3000 30000

# Stage 2: relax all three orthorhombic cell lengths toward 0 bar.
fix CELL all box/relax aniso 0.0 vmax 0.0005
minimize 1.0e-8 1.0e-10 5000 50000
unfix CELL

variable final_a equal lx/3.0
variable final_b equal ly/5.0
variable final_c equal lz/9.0
print \"FINAL_UNIT_CELL_A=$(v_final_a:%.6f) angstrom\"
print \"FINAL_UNIT_CELL_B=$(v_final_b:%.6f) angstrom\"
print \"FINAL_UNIT_CELL_C=$(v_final_c:%.6f) angstrom\"
write_data tashiro_reference_airebo_cell_relaxed.data
write_dump all custom tashiro_reference_airebo_cell_relaxed.lammpstrj id type element x y z modify element C H sort id
print \"TASHIRO_REFERENCE_AIREBO_BENCHMARK_OK\"
"""
    (args.output_dir / "in.tashiro_reference_airebo_benchmark.lmp").write_text(lmp, encoding="utf-8")

    manifest = {
        "purpose": "validation-only AIREBO benchmark against Tashiro coordinates",
        "source_holdout": str(args.holdout_json.resolve()),
        "source_sha256": source["source_sha256"],
        "reported_space_group_setting": "Pnam (#62, non-standard setting)",
        "symmetry_operations_source": "https://xraytools.com/spacegroups?sg=Pnam",
        "asymmetric_unit_atoms": 3,
        "full_cell_atoms": len(full_atoms),
        "supercell_atoms": len(atom_rows),
        "experimental_cell_angstrom": [a, b, c],
        "replication": [nx, ny, nz],
        "success_marker": "TASHIRO_REFERENCE_AIREBO_BENCHMARK_OK",
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
