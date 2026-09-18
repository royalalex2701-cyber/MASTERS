#!/usr/bin/env python3
"""Prepare one LAMMPS-GUI input that ranks exact-unique PE candidates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def write_data(seed, path: Path, replication=(3, 5, 9)) -> None:
    a, b, c = map(float, seed["cell_angstrom"])
    nx, ny, nz = replication
    rows = []
    atom_id = 1
    type_map = {"C": 1, "H": 2}
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for atom in seed["atoms"]:
                    x, y, z = map(float, atom["position_angstrom"])
                    rows.append((atom_id, type_map[atom["element"]], x + ix*a, y + iy*b, z + iz*c))
                    atom_id += 1
    lines = [
        f"{seed['id']} PE candidate, 3x5x9 supercell",
        "", f"{len(rows)} atoms", "2 atom types", "",
        f"0.0 {nx*a:.12f} xlo xhi", f"0.0 {ny*b:.12f} ylo yhi", f"0.0 {nz*c:.12f} zlo zhi", "",
        "Masses", "", "1 12.011 # C", "2 1.008 # H", "", "Atoms # atomic", "",
    ]
    lines.extend(f"{i} {t} {x:.12f} {y:.12f} {z:.12f}" for i, t, x, y, z in rows)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_dir", type=Path)
    parser.add_argument("representatives_txt", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("airebo_file", type=Path)
    args = parser.parse_args()

    names = [line.strip() for line in args.representatives_txt.read_text(encoding="utf-8").splitlines() if line.strip()]
    data_dir = args.output_dir / "data"
    dump_dir = args.output_dir / "relaxed_dumps"
    data_dir.mkdir(parents=True, exist_ok=True)
    dump_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        seed = json.loads((args.candidate_dir / f"{name}.json").read_text(encoding="utf-8"))
        write_data(seed, data_dir / f"{name}.data")

    potential = args.airebo_file.resolve().as_posix()
    blocks = [
        "# Batch fixed-cell AIREBO screening of 50 exact-unique PE candidates",
        "# All candidates have identical composition and identical 3x5x9 cell.",
        'print "candidate,total_energy_eV,energy_per_unit_cell_eV,pressure_bar,fmax_eV_per_A" file candidate_energies.csv screen no',
        "",
    ]
    for index, name in enumerate(names, start=1):
        blocks.extend(
            [
                "clear",
                "units metal",
                "dimension 3",
                "boundary p p p",
                "atom_style atomic",
                f"read_data data/{name}.data",
                "pair_style airebo 3.0 1 1",
                f'pair_coeff * * "{potential}" C H',
                "neighbor 2.0 bin",
                "neigh_modify every 1 delay 0 check yes",
                "thermo 100",
                "thermo_style custom step atoms pe press fmax",
                "min_style cg",
                "min_modify dmax 0.05 line quadratic",
                "minimize 1.0e-8 1.0e-10 2000 20000",
                "variable total_e equal pe",
                "variable unit_e equal pe/135.0",
                "variable final_p equal press",
                "variable final_f equal fmax",
                f'print "{name},$(v_total_e:%.12f),$(v_unit_e:%.12f),$(v_final_p:%.6f),$(v_final_f:%.9f)" append candidate_energies.csv screen yes',
                f"write_dump all custom relaxed_dumps/{name}_relaxed.lammpstrj id type element x y z modify element C H sort id",
                f'print "COMPLETED {index}/{len(names)} {name}"',
                "",
            ]
        )
    blocks.append('print "PE_AIREBO_50_CANDIDATE_BATCH_OK"')
    (args.output_dir / "in.batch_50_candidates_fixed_cell.lmp").write_text("\n".join(blocks) + "\n", encoding="utf-8")
    manifest = {
        "purpose": "low-cost fixed-experimental-cell energy screening",
        "candidate_count": len(names),
        "candidates": names,
        "replication": [3, 5, 9],
        "unit_cells_per_supercell": 135,
        "cell_relaxation": False,
        "energy_output": "candidate_energies.csv",
        "success_marker": "PE_AIREBO_50_CANDIDATE_BATCH_OK",
    }
    (args.output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "candidates"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
