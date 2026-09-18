#!/usr/bin/env python3
"""Rank, topology-audit, reference-match, and near-deduplicate PE dumps."""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
from pathlib import Path

from lammps_dump_to_cif import read_dump


REBO_CUTOFF_A = {("C", "C"): 2.0, ("C", "H"): 1.8, ("H", "H"): 1.7}


def pair_key(a, b):
    return tuple(sorted((a, b)))


def frac_atoms(dump_path: Path, cell, count=12):
    _, _, rows = read_dump(dump_path)
    result = []
    for row in rows[:count]:
        result.append((row["element"], tuple((row[k] / length) % 1.0 for k, length in zip(("x", "y", "z"), cell))))
    return result


def periodic_cost(a, b, cell):
    return sum(((((x - y + 0.5) % 1.0) - 0.5) * length) ** 2 for x, y, length in zip(a, b, cell))


def assignment_cost(cost):
    """Hungarian algorithm for a square minimum-cost matrix."""
    n = len(cost)
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    return -v[0]


def structure_rmsd(a_atoms, b_atoms, cell):
    a_anchor = next(frac for element, frac in a_atoms if element == "C")
    b_carbon = [frac for element, frac in b_atoms if element == "C"]
    best = float("inf")
    for signs in itertools.product((-1, 1), repeat=3):
        signed = [(element, tuple((sign * x) % 1.0 for sign, x in zip(signs, frac))) for element, frac in b_atoms]
        for b_anchor_raw in b_carbon:
            b_anchor = tuple((sign * x) % 1.0 for sign, x in zip(signs, b_anchor_raw))
            shift = tuple(x - y for x, y in zip(a_anchor, b_anchor))
            moved = [(element, tuple((x + d) % 1.0 for x, d in zip(frac, shift))) for element, frac in signed]
            total = 0.0
            for element in ("C", "H"):
                aa = [frac for el, frac in a_atoms if el == element]
                bb = [frac for el, frac in moved if el == element]
                matrix = [[periodic_cost(x, y, cell) for y in bb] for x in aa]
                total += assignment_cost(matrix)
            best = min(best, total)
    return math.sqrt(best / len(a_atoms))


def interchain_violations(atoms, chain_ids, cell):
    violations = 0
    min_cross = float("inf")
    for i, (el_i, frac_i) in enumerate(atoms):
        for j in range(i + 1, len(atoms)):
            if chain_ids[i] == chain_ids[j]:
                continue
            el_j, frac_j = atoms[j]
            distance = math.sqrt(periodic_cost(frac_i, frac_j, cell))
            min_cross = min(min_cross, distance)
            if distance <= REBO_CUTOFF_A[pair_key(el_i, el_j)]:
                violations += 1
    return violations, min_cross


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("energy_csv", type=Path)
    parser.add_argument("dump_dir", type=Path)
    parser.add_argument("candidate_dir", type=Path)
    parser.add_argument("reference_dump", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--dedup-rmsd", type=float, default=0.05)
    args = parser.parse_args()

    with args.energy_csv.open(encoding="utf-8-sig", newline="") as handle:
        energies = list(csv.DictReader(handle))
    energies.sort(key=lambda row: float(row["energy_per_unit_cell_eV"]))
    cell = [7.432, 4.929, 2.545]
    reference = frac_atoms(args.reference_dump, cell)
    records = []
    structures = {}
    minimum = float(energies[0]["energy_per_unit_cell_eV"])
    for rank, row in enumerate(energies, start=1):
        name = row["candidate"]
        seed = json.loads((args.candidate_dir / f"{name}.json").read_text(encoding="utf-8"))
        atoms = frac_atoms(args.dump_dir / f"{name}_relaxed.lammpstrj", cell)
        structures[name] = atoms
        chain_ids = [atom["chain_id"] for atom in seed["atoms"]]
        violations, min_cross = interchain_violations(atoms, chain_ids, cell)
        energy = float(row["energy_per_unit_cell_eV"])
        records.append({
            "energy_rank": rank,
            "candidate": name,
            "energy_per_unit_cell_eV": energy,
            "relative_energy_meV_per_cell": (energy - minimum) * 1000.0,
            "pressure_bar": float(row["pressure_bar"]),
            "fmax_eV_per_A": float(row["fmax_eV_per_A"]),
            "rmsd_to_fixed_relaxed_Tashiro_A": structure_rmsd(reference, atoms, cell),
            "interchain_pairs_inside_REBO_cutoff": violations,
            "minimum_interchain_distance_A": min_cross,
            "topology_pass": violations == 0,
            "phi1_deg": seed["phi1_deg"],
            "phi2_deg": seed["phi2_deg"],
            "shift_c_fraction": seed["shift_c_fraction"],
        })

    # Union-find near-duplicate relaxed structures.
    parent = {row["candidate"]: row["candidate"] for row in records}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx
    names = [row["candidate"] for row in records]
    for i, name_i in enumerate(names):
        for name_j in names[i + 1:]:
            if structure_rmsd(structures[name_i], structures[name_j], cell) <= args.dedup_rmsd:
                union(name_i, name_j)
    groups = {}
    for name in names:
        groups.setdefault(find(name), []).append(name)
    ordered = sorted(groups.values(), key=lambda group: min(next(r["energy_rank"] for r in records if r["candidate"] == n) for n in group))
    membership = {}
    for index, group in enumerate(ordered, 1):
        group.sort(key=lambda n: next(r["energy_rank"] for r in records if r["candidate"] == n))
        for name in group:
            membership[name] = (f"relaxed_group_{index:03d}", group[0], len(group))
    for row in records:
        group_id, representative, size = membership[row["candidate"]]
        row.update({"relaxed_group": group_id, "relaxed_representative": representative, "relaxed_group_size": size})

    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "ranked_candidates.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    summary = {
        "candidate_count": len(records),
        "all_topology_pass": all(row["topology_pass"] for row in records),
        "reference_fixed_cell_energy_eV_per_cell": -51.355152030446,
        "minimum_candidate_energy_eV_per_cell": minimum,
        "candidate_minimum_minus_reference_meV_per_cell": (minimum + 51.355152030446) * 1000.0,
        "near_duplicate_RMSD_threshold_A": args.dedup_rmsd,
        "relaxed_unique_group_count": len(ordered),
        "top_10": records[:10],
        "groups": [{"group": f"relaxed_group_{i:03d}", "representative": group[0], "members": group} for i, group in enumerate(ordered, 1)],
    }
    (args.output_dir / "analysis_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("top_10", "groups")}, indent=2, ensure_ascii=False))
    print("Top 10:")
    for row in records[:10]:
        print(row["energy_rank"], row["candidate"], f"dE={row['relative_energy_meV_per_cell']:.6f} meV", f"RMSDref={row['rmsd_to_fixed_relaxed_Tashiro_A']:.5f} A", row["relaxed_group"])


if __name__ == "__main__":
    main()
