#!/usr/bin/env python3
"""Compare the first relaxed supercell image with its source unit-cell seed."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from lammps_dump_to_cif import read_dump


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("seed_json", type=Path)
    parser.add_argument("dump", type=Path)
    parser.add_argument("output_json", type=Path)
    args = parser.parse_args()

    seed = json.loads(args.seed_json.read_text(encoding="utf-8"))
    cell = list(map(float, seed["cell_angstrom"]))
    _, _, relaxed = read_dump(args.dump)
    initial = seed["atoms"]
    relaxed = relaxed[: len(initial)]

    displacements = []
    for before, after in zip(initial, relaxed):
        delta = []
        for p0, p1, length in zip(before["position_angstrom"], (after["x"], after["y"], after["z"]), cell):
            delta.append(((p1 - float(p0) + length / 2.0) % length) - length / 2.0)
        displacements.append(math.sqrt(sum(value * value for value in delta)))

    report = {
        "seed_id": seed["id"],
        "compared_atoms": len(displacements),
        "rms_atomic_displacement_A": math.sqrt(sum(value * value for value in displacements) / len(displacements)),
        "mean_atomic_displacement_A": sum(displacements) / len(displacements),
        "max_atomic_displacement_A": max(displacements),
        "interpretation": "Small values mean fixed-cell relaxation preserved the starting packing geometry.",
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
