#!/usr/bin/env python3
"""Exact-equivalence deduplication for the fixed orthorhombic PE seed grid.

The comparison ignores atom and chain labels, permits a global periodic
translation, and applies the eight independent sign flips of an orthorhombic
cell with unequal axes. It is intentionally limited to unrelaxed seeds that
share one fixed cell. Near-duplicate relaxed structures need a separate,
tolerance-based matcher.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def wrap(value: float) -> float:
    result = value - math.floor(value)
    return 0.0 if abs(result - 1.0) < 1e-12 or abs(result) < 1e-12 else result


def quantize(value: float, tolerance: float) -> int:
    return int(round(wrap(value) / tolerance))


def canonical_signature(seed: dict, tolerance: float):
    cell = seed["cell_angstrom"]
    atoms = [
        (
            atom["element"],
            tuple(wrap(position / length) for position, length in zip(atom["position_angstrom"], cell)),
        )
        for atom in seed["atoms"]
    ]
    carbon_indices = [index for index, (element, _) in enumerate(atoms) if element == "C"]
    if not carbon_indices:
        raise ValueError(f"No carbon anchor in {seed.get('id')}")

    signatures = []
    for signs in itertools.product((-1, 1), repeat=3):
        transformed = [
            (element, tuple(wrap(sign * coordinate) for sign, coordinate in zip(signs, frac)))
            for element, frac in atoms
        ]
        for anchor_index in carbon_indices:
            anchor = transformed[anchor_index][1]
            signature = tuple(
                sorted(
                    (
                        element,
                        quantize(frac[0] - anchor[0], tolerance),
                        quantize(frac[1] - anchor[1], tolerance),
                        quantize(frac[2] - anchor[2], tolerance),
                    )
                    for element, frac in transformed
                )
            )
            signatures.append(signature)
    return min(signatures)


def main():
    parser = argparse.ArgumentParser(description="Deduplicate exact PE geometric seeds")
    parser.add_argument("candidate_directory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--tolerance", type=float, default=1e-6)
    args = parser.parse_args()

    if args.out.exists():
        raise FileExistsError(f"Output already exists; choose a new directory: {args.out}")
    if not 0 < args.tolerance <= 1e-3:
        raise ValueError("Tolerance must be in (0, 1e-3] fractional coordinates")

    files = sorted(args.candidate_directory.glob("seed_*.json"))
    if not files:
        raise FileNotFoundError("No seed_*.json files found")
    seeds = [load_json(path) for path in files]
    reference_cell = seeds[0]["cell_angstrom"]
    for seed in seeds:
        if seed["cell_angstrom"] != reference_cell:
            raise ValueError("This exact matcher requires one fixed cell")
        if not seed.get("geometry_pass"):
            raise ValueError(f"Geometry-failed seed was included: {seed.get('id')}")

    groups = defaultdict(list)
    for seed in seeds:
        groups[canonical_signature(seed, args.tolerance)].append(seed)

    ordered_groups = sorted(groups.values(), key=lambda group: min(seed["id"] for seed in group))
    rows = []
    group_records = []
    for group_index, group in enumerate(ordered_groups, 1):
        group = sorted(group, key=lambda seed: seed["id"])
        representative = group[0]["id"]
        member_ids = [seed["id"] for seed in group]
        group_records.append(
            {
                "group_id": f"group_{group_index:04d}",
                "representative": representative,
                "size": len(group),
                "members": member_ids,
            }
        )
        for seed in group:
            rows.append(
                {
                    "candidate_id": seed["id"],
                    "representative_id": representative,
                    "group_id": f"group_{group_index:04d}",
                    "group_size": len(group),
                    "is_representative": seed["id"] == representative,
                    "phi1_deg": seed["phi1_deg"],
                    "phi2_deg": seed["phi2_deg"],
                    "shift_c_fraction": seed["shift_c_fraction"],
                }
            )

    args.out.mkdir(parents=True)
    with (args.out / "dedup_membership.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.out / "representatives.txt").write_text(
        "\n".join(group["representative"] for group in group_records) + "\n", encoding="ascii"
    )
    summary = {
        "schema": "pe_exact_seed_dedup_v1",
        "input_candidate_count": len(seeds),
        "exact_unique_count": len(group_records),
        "duplicates_removed": len(seeds) - len(group_records),
        "largest_group_size": max(group["size"] for group in group_records),
        "group_size_histogram": {
            str(size): sum(group["size"] == size for group in group_records)
            for size in sorted({group["size"] for group in group_records})
        },
        "fractional_coordinate_tolerance": args.tolerance,
        "allowed_equivalences": [
            "global periodic origin translation anchored on each carbon",
            "independent sign flips along a, b and c",
            "permutation of atoms of the same element",
            "implicit exchange of identical polymer chains when coordinates coincide",
        ],
        "not_included": [
            "axis permutation because the fixed orthorhombic cell lengths are unequal",
            "near-duplicate matching after relaxation",
            "energy or diffraction similarity",
            "general graph-isomorphism proof for arbitrary polymers",
        ],
        "groups": group_records,
    }
    (args.out / "dedup_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Input {len(seeds)}; exact unique {len(group_records)}; "
        f"removed {len(seeds) - len(group_records)}"
    )


if __name__ == "__main__":
    main()

