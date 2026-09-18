#!/usr/bin/env python3
"""Summarize fixed-cell QE candidate energies and symmetry-tolerant RMSDs."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from analyze_airebo_batch import structure_rmsd
from score_tashiro_structure_factors import read_p1_cif


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("energy_csv", type=Path)
    parser.add_argument("cif_directory", type=Path)
    parser.add_argument("reference_cif", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()

    with args.energy_csv.open(encoding="utf-8-sig", newline="") as handle:
        energies = list(csv.DictReader(handle))

    reference_cell, reference_atoms = read_p1_cif(args.reference_cif)
    structures = {}
    for cif in sorted(args.cif_directory.glob("*.cif")):
        cell, atoms = read_p1_cif(cif)
        if any(abs(a-b) > 1.0e-6 for a, b in zip(cell, reference_cell)):
            raise ValueError(f"Cell mismatch: {cif}")
        structures[cif.stem] = atoms

    summary_rows = []
    for row in energies:
        name = f"qe_relaxed_{row['candidate']}"
        summary_rows.append({
            **row,
            "rmsd_to_Tashiro_reference_A": structure_rmsd(
                reference_atoms, structures[name], reference_cell
            ),
        })

    pairwise_rows = []
    names = list(structures)
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            pairwise_rows.append({
                "structure_1": left,
                "structure_2": right,
                "symmetry_tolerant_RMSD_A": structure_rmsd(
                    structures[left], structures[right], reference_cell
                ),
            })

    args.output_directory.mkdir(parents=True, exist_ok=True)
    with (args.output_directory / "qe_energy_and_reference_rmsd.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)
    with (args.output_directory / "qe_pairwise_rmsd.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(pairwise_rows[0]))
        writer.writeheader()
        writer.writerows(pairwise_rows)

    report = {"candidates": summary_rows, "pairwise_RMSD_A": pairwise_rows}
    (args.output_directory / "qe_analysis_summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
