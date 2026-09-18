"""导出便于人工查看的 ASU 与完整晶胞 CIF。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _num(value: float) -> str:
    return f"{value:.10f}".rstrip("0").rstrip(".")


def _cif_text(
    *,
    data_name: str,
    cell: dict[str, Any],
    hm_symbol: str,
    operations: list[dict[str, Any]],
    atoms: list[dict[str, Any]],
    review_note: str,
) -> str:
    lines = [
        f"data_{data_name}",
        f"# {review_note}",
        "_audit_creation_method 'polycrystal-data crystallography preparation preview'",
        f"_cell_length_a {_num(cell['a_angstrom'])}",
        f"_cell_length_b {_num(cell['b_angstrom'])}",
        f"_cell_length_c {_num(cell['c_angstrom'])}",
        f"_cell_angle_alpha {_num(cell['alpha_deg'])}",
        f"_cell_angle_beta {_num(cell['beta_deg'])}",
        f"_cell_angle_gamma {_num(cell['gamma_deg'])}",
        f"_space_group_name_H-M_alt '{hm_symbol}'",
        "loop_",
        "_space_group_symop_id",
        "_space_group_symop_operation_xyz",
    ]
    for index, operation in enumerate(operations, start=1):
        lines.append(f"{index} '{operation['xyz']}'")
    lines.extend(
        [
            "loop_",
            "_atom_site_label",
            "_atom_site_type_symbol",
            "_atom_site_fract_x",
            "_atom_site_fract_y",
            "_atom_site_fract_z",
            "_atom_site_occupancy",
        ]
    )
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        occupancy = atom["occupancy"] if atom["occupancy"] is not None else 1.0
        safe_label = atom["atom_site_id"].replace("-", "_")
        lines.append(
            f"{safe_label} {atom['element']} {_num(x)} {_num(y)} {_num(z)} {_num(occupancy)}"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared_case")
    parser.add_argument("output_directory")
    args = parser.parse_args()

    case = json.loads(Path(args.prepared_case).read_text(encoding="utf-8"))
    output = Path(args.output_directory)
    output.mkdir(parents=True, exist_ok=True)
    source = case["representations"]["source"]
    standard = case["representations"]["standard"]
    working = case["representations"]["working"]
    note = "REVIEW PREVIEW: source occupancy was not reported; occupancy 1.0 is used for display only."

    source_path = output / "tashiro_source_asu_Pnam_review.cif"
    source_path.write_text(
        _cif_text(
            data_name="tashiro_source_asu_Pnam_review",
            cell=source["cell"],
            hm_symbol="P n a m",
            operations=case["symmetry_resolution"]["source_identity"]["operations"],
            atoms=source["atoms"],
            review_note=note,
        ),
        encoding="utf-8",
    )

    standard_asu = [atom for atom in standard["atoms"] if atom["atom_site_id"].endswith("__eq_01")]
    standard_path = output / "tashiro_standard_asu_Pnma_review.cif"
    standard_path.write_text(
        _cif_text(
            data_name="tashiro_standard_asu_Pnma_review",
            cell=standard["cell"],
            hm_symbol="P n m a",
            operations=case["symmetry_resolution"]["standard_identity"]["operations"],
            atoms=standard_asu,
            review_note=note,
        ),
        encoding="utf-8",
    )

    full_path = output / "tashiro_working_full_cell_P1_review.cif"
    full_path.write_text(
        _cif_text(
            data_name="tashiro_working_full_cell_P1_review",
            cell=working["cell"],
            hm_symbol="P 1",
            operations=[{"xyz": "x,y,z"}],
            atoms=working["atoms"],
            review_note=note + " Full-cell atoms are listed explicitly in P1 for visual inspection.",
        ),
        encoding="utf-8",
    )
    print(source_path)
    print(standard_path)
    print(full_path)


if __name__ == "__main__":
    main()

