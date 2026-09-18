#!/usr/bin/env python3
"""Exploratory F-amplitude scoring for the Tashiro PE reflection table.

The source table is incomplete (59 transcribed rows versus 68 reported) and
contains repartitioned overlaps, so this is a diagnostic score, not yet a
publication-grade crystallographic refinement.
"""

from __future__ import annotations

import argparse
import cmath
import csv
import json
import math
from pathlib import Path


CROMER_MANN = {
    "H": ([0.493002, 0.322912, 0.140191, 0.040810], [10.5109, 26.1257, 3.14236, 57.7997], 0.003038),
    "C": ([2.31000, 1.02000, 1.58860, 0.865000], [20.8439, 10.2075, 0.568700, 51.6512], 0.215600),
}


def read_p1_cif(path: Path):
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    values = {}
    for line in lines:
        parts = line.split()
        if parts[0].startswith("_cell_length_"):
            values[parts[0]] = float(parts[1])
    cell = [values["_cell_length_a"], values["_cell_length_b"], values["_cell_length_c"]]
    start = lines.index("_atom_site_occupancy") + 1
    atoms = []
    for line in lines[start:]:
        if line.startswith("_") or line == "loop_":
            break
        parts = line.split()
        if len(parts) < 6:
            break
        atoms.append((parts[1], tuple(map(float, parts[2:5]))))
    return cell, atoms


def atomic_form_factor(element, s):
    aa, bb, cc = CROMER_MANN[element]
    return sum(a * math.exp(-b * s * s) for a, b in zip(aa, bb)) + cc


def thermal_factor(element, h, k, l, cell):
    a, b, c = cell
    if element == "C":
        u11, u22, u33 = 0.076, 0.055, 0.050
        exponent = -2.0 * math.pi**2 * (u11*(h/a)**2 + u22*(k/b)**2 + u33*(l/c)**2)
    else:
        uiso = 0.101
        exponent = -2.0 * math.pi**2 * uiso * ((h/a)**2 + (k/b)**2 + (l/c)**2)
    return math.exp(exponent)


def f_amplitude(cell, atoms, row):
    h, k, l = row["h"], row["k"], row["l"]
    s = 1.0 / (2.0 * row["d_angstrom"])
    total = 0.0j
    for element, (x, y, z) in atoms:
        f = atomic_form_factor(element, s)
        dw = thermal_factor(element, h, k, l, cell)
        total += f * dw * cmath.exp(2j * math.pi * (h*x + k*y + l*z))
    return abs(total)


def scale_and_r1(observed, calculated):
    scale = sum(o*c for o, c in zip(observed, calculated)) / sum(c*c for c in calculated)
    scaled = [scale*c for c in calculated]
    r1 = sum(abs(o-c) for o, c in zip(observed, scaled)) / sum(abs(o) for o in observed)
    return scale, r1


def correlation(x, y):
    mx, my = sum(x)/len(x), sum(y)/len(y)
    numerator = sum((a-mx)*(b-my) for a, b in zip(x, y))
    denominator = math.sqrt(sum((a-mx)**2 for a in x) * sum((b-my)**2 for b in y))
    return numerator / denominator if denominator else 0.0


def grouped_vectors(rows, calculated):
    groups = {}
    for row, value in zip(rows, calculated):
        key = row["overlap_group"] or row["datum_id"]
        record = groups.setdefault(key, [0.0, 0.0])
        record[0] += row["F_observed"] ** 2
        record[1] += value ** 2
    observed = [math.sqrt(value[0]) for value in groups.values()]
    calc = [math.sqrt(value[1]) for value in groups.values()]
    return observed, calc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment_json", type=Path)
    parser.add_argument("reference_holdout_json", type=Path)
    parser.add_argument("cif_directory", type=Path)
    parser.add_argument("reference_cif", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()

    experiment = json.loads(args.experiment_json.read_text(encoding="utf-8"))
    holdout = json.loads(args.reference_holdout_json.read_text(encoding="utf-8"))
    rows = experiment["rows"]
    source_fcalc = {row["datum_id"]: row["F_calculated_reference"] for row in holdout["reference_Fcalc_rows"]}
    structures = [("Tashiro_reference", args.reference_cif)] + [(path.stem, path) for path in sorted(args.cif_directory.glob("*.cif"))]

    results = []
    detail_rows = []
    for name, path in structures:
        cell, atoms = read_p1_cif(path)
        calculated = [f_amplitude(cell, atoms, row) for row in rows]
        observed = [row["F_observed"] for row in rows]
        scale, r1_all = scale_and_r1(observed, calculated)
        scaled = [scale*x for x in calculated]
        non_indices = [i for i, row in enumerate(rows) if row["overlap_group"] is None]
        _, r1_non = scale_and_r1([observed[i] for i in non_indices], [calculated[i] for i in non_indices])
        group_obs, group_calc = grouped_vectors(rows, calculated)
        _, r1_group = scale_and_r1(group_obs, group_calc)
        results.append({
            "structure": name,
            "cif": str(path.resolve()),
            "atom_count": len(atoms),
            "scale_to_Fobs": scale,
            "R1_all_59_rows": r1_all,
            "R1_nonoverlap_rows": r1_non,
            "R1_overlap_intensity_grouped": r1_group,
            "pearson_F_all_rows": correlation(observed, scaled),
        })
        for row, raw, scaled_value in zip(rows, calculated, scaled):
            detail_rows.append({
                "structure": name,
                "datum_id": row["datum_id"], "h": row["h"], "k": row["k"], "l": row["l"],
                "overlap_group": row["overlap_group"] or "", "F_observed": row["F_observed"],
                "F_calculated_raw": raw, "F_calculated_scaled": scaled_value,
            })

    # Internal validation: our reference calculation versus Tashiro's reported Fcalc.
    ref_calc = []
    reported_calc = []
    cell, atoms = read_p1_cif(args.reference_cif)
    for row in rows:
        ref_calc.append(f_amplitude(cell, atoms, row))
        reported_calc.append(source_fcalc[row["datum_id"]])
    _, validation_r1 = scale_and_r1(reported_calc, ref_calc)
    _, source_vs_obs_r1 = scale_and_r1([row["F_observed"] for row in rows], reported_calc)

    results.sort(key=lambda row: row["R1_overlap_intensity_grouped"])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "structure_factor_scores.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader(); writer.writerows(results)
    with (args.output_dir / "reflection_details.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(detail_rows[0]))
        writer.writeheader(); writer.writerows(detail_rows)
    summary = {
        "status": "exploratory_diagnostic_not_final_refinement",
        "reasons": ["59 transcribed rows versus 68 reflections reported", "overlap contributions were repartitioned in the source", "reflection uncertainties are unavailable"],
        "reference_formula_validation_R1_vs_reported_Fcalc": validation_r1,
        "source_reported_Fcalc_R1_vs_Fobs_with_L2_scale": source_vs_obs_r1,
        "ranking_metric": "R1_overlap_intensity_grouped",
        "ranking": results,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "ranking"}, indent=2, ensure_ascii=False))
    for index, row in enumerate(results, 1):
        print(index, row["structure"], f"Rgroup={row['R1_overlap_intensity_grouped']:.5f}", f"Rall={row['R1_all_59_rows']:.5f}")


if __name__ == "__main__":
    main()
