#!/usr/bin/env python3
"""Audit generated PE seeds for interchain contacts inside AIREBO REBO cutoffs."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path


# rcmax values read from the bundled CH.airebo parameter file.
REBO_CUTOFF_A = {("C", "C"): 2.0, ("C", "H"): 1.8, ("H", "H"): 1.7}


def pair_key(a: str, b: str):
    return tuple(sorted((a, b)))


def pbc_distance(p, q, cell):
    delta = [((float(x) - float(y) + length / 2) % length) - length / 2 for x, y, length in zip(p, q, cell)]
    return math.sqrt(sum(value * value for value in delta))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_dir", type=Path)
    parser.add_argument("representatives_txt", type=Path)
    parser.add_argument("output_csv", type=Path)
    args = parser.parse_args()

    names = [line.strip() for line in args.representatives_txt.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = []
    for name in names:
        seed = json.loads((args.candidate_dir / f"{name}.json").read_text(encoding="utf-8"))
        atoms = seed["atoms"]
        cell = seed["cell_angstrom"]
        minima = {("C", "C"): float("inf"), ("C", "H"): float("inf"), ("H", "H"): float("inf")}
        violations = 0
        for i, atom_i in enumerate(atoms):
            for atom_j in atoms[i + 1 :]:
                if atom_i["chain_id"] == atom_j["chain_id"]:
                    continue
                key = pair_key(atom_i["element"], atom_j["element"])
                distance = pbc_distance(atom_i["position_angstrom"], atom_j["position_angstrom"], cell)
                minima[key] = min(minima[key], distance)
                if distance <= REBO_CUTOFF_A[key]:
                    violations += 1
        rows.append(
            {
                "candidate": name,
                "min_CC_A": minima[("C", "C")],
                "min_CH_A": minima[("C", "H")],
                "min_HH_A": minima[("H", "H")],
                "interchain_pairs_inside_REBO_cutoff": violations,
                "airebo_safe_to_start": violations == 0,
            }
        )

    args.output_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "audited_representatives": len(rows),
        "safe_to_start": sum(row["airebo_safe_to_start"] for row in rows),
        "unsafe_to_start": sum(not row["airebo_safe_to_start"] for row in rows),
        "criterion": "no interchain C-C <=2.0 A, C-H <=1.8 A, or H-H <=1.7 A",
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
