#!/usr/bin/env python3
"""Convert a one-frame orthogonal LAMMPS custom dump to P1 CIF."""

from __future__ import annotations

import argparse
from pathlib import Path


def read_dump(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        n = int(lines[3])
        bounds = [tuple(map(float, lines[i].split()[:2])) for i in range(5, 8)]
        fields = lines[8].split()[2:]
    except (IndexError, ValueError) as exc:
        raise ValueError("Unsupported LAMMPS custom dump header") from exc
    rows = []
    for line in lines[9 : 9 + n]:
        values = line.split()
        row = dict(zip(fields, values))
        rows.append(
            {
                "id": int(row["id"]),
                "element": row["element"],
                "x": float(row["x"]),
                "y": float(row["y"]),
                "z": float(row["z"]),
            }
        )
    rows.sort(key=lambda item: item["id"])
    lengths = tuple(hi - lo for lo, hi in bounds)
    origins = tuple(lo for lo, _ in bounds)
    return lengths, origins, rows


def write_cif(path: Path, cell, origin, atoms, title: str) -> None:
    a, b, c = cell
    ox, oy, oz = origin
    counts = {}
    lines = [
        f"data_{title}",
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
    for atom in atoms:
        element = atom["element"]
        counts[element] = counts.get(element, 0) + 1
        fx = ((atom["x"] - ox) / a) % 1.0
        fy = ((atom["y"] - oy) / b) % 1.0
        fz = ((atom["z"] - oz) / c) % 1.0
        lines.append(f"{element}{counts[element]} {element} {fx:.10f} {fy:.10f} {fz:.10f} 1.0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dump", type=Path)
    parser.add_argument("output_cif", type=Path)
    parser.add_argument("--first-atoms", type=int)
    parser.add_argument("--cell", nargs=3, type=float, metavar=("A", "B", "C"))
    args = parser.parse_args()

    dump_cell, origin, atoms = read_dump(args.dump)
    cell = tuple(args.cell) if args.cell else dump_cell
    if args.first_atoms is not None:
        atoms = atoms[: args.first_atoms]
        origin = (0.0, 0.0, 0.0)
    args.output_cif.parent.mkdir(parents=True, exist_ok=True)
    write_cif(args.output_cif, cell, origin, atoms, args.output_cif.stem)
    print(f"Wrote {len(atoms)} atoms to {args.output_cif}")


if __name__ == "__main__":
    main()
