"""把 S0、S1、S2a、S2b 汇总为 GUI 可直接读取的比较记录。"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RY_TO_EV = 13.605693122994


def _load(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_stage_comparison(
    case_path: str | Path,
    s0_path: str | Path,
    s1_path: str | Path,
    s2a_path: str | Path,
    s2b_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    case, s0, s1, s2a, s2b = [_load(path) for path in (case_path, s0_path, s1_path, s2a_path, s2b_path)]
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    experimental_cell = case["representations"]["working"]["cell"]
    s1_energy = s1["qe_run"]["final_energy_Ry"]
    repeat_units = float(case["crystallography_preparation"]["repeat_units_per_cell"])
    working_symmetry = case["representations"]["working"].get("symmetry") or {}
    s0_space_group = (
        working_symmetry.get("hm_symbol")
        or case["crystallography_preparation"].get("spglib_detected_symbol")
    )
    s0_space_group_number = (
        working_symmetry.get("it_number")
        or case["crystallography_preparation"].get("spglib_detected_number")
    )

    rows = [
        {
            "stage": "S0", "role": "reported_experimental_baseline", "cell": experimental_cell,
            "energy_Ry": None, "total_force_Ry_per_Bohr": None, "max_atom_force_Ry_per_Bohr": None,
            "space_group": s0_space_group, "space_group_number": s0_space_group_number,
            "periodic_bond_status": case["crystallography_preparation"]["bond_validation_status"],
            "R1": s0["reflection_validation"]["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": 0.0, "status": s0["status"],
        },
        {
            "stage": "S1", "role": "experiment_anchored_DFT_atomic_relaxation", "cell": experimental_cell,
            "energy_Ry": s1_energy,
            "total_force_Ry_per_Bohr": s1["qe_run"]["final_total_force_Ry_per_Bohr"],
            "max_atom_force_Ry_per_Bohr": s1["qe_run"]["final_max_atom_force_Ry_per_Bohr"],
            "space_group": s1["structure_validation"]["detected_space_group_symbol"],
            "space_group_number": s1["structure_validation"]["detected_space_group_number"],
            "periodic_bond_status": s1["structure_validation"]["periodic_bond_status"],
            "R1": s1["diffraction_validation"]["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": s1["diffraction_validation"]["delta_R1_all_rows"],
            "status": s1["status"],
        },
        {
            "stage": "S2a", "role": "transverse_packing_sensitivity_fixed_chain_period",
            "cell": s2a["structure_validation"]["final_cell"],
            "energy_Ry": s2a["qe_run"]["final_energy_Ry"],
            "total_force_Ry_per_Bohr": s2a["qe_run"]["final_total_force_Ry_per_Bohr"],
            "max_atom_force_Ry_per_Bohr": s2a["qe_run"]["final_max_atom_force_Ry_per_Bohr"],
            "space_group": s2a["structure_validation"]["detected_space_group_symbol"],
            "space_group_number": s2a["structure_validation"]["detected_space_group_number"],
            "periodic_bond_status": s2a["structure_validation"]["periodic_bond_status"],
            "R1": s2a["diffraction_validation"]["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": s2a["diffraction_validation"]["delta_R1_from_S0"],
            "status": s2a["status"],
        },
        {
            "stage": "S2b", "role": "zero_pressure_DFT_full_length_sensitivity",
            "cell": s2b["structure_validation"]["final_cell"],
            "energy_Ry": s2b["qe_run"]["final_energy_Ry"],
            "total_force_Ry_per_Bohr": s2b["qe_run"]["final_total_force_Ry_per_Bohr"],
            "max_atom_force_Ry_per_Bohr": s2b["qe_run"]["final_max_atom_force_Ry_per_Bohr"],
            "space_group": s2b["structure_validation"]["detected_space_group_symbol"],
            "space_group_number": s2b["structure_validation"]["detected_space_group_number"],
            "periodic_bond_status": s2b["structure_validation"]["periodic_bond_status"],
            "R1": s2b["diffraction_validation"]["R1_vs_Fobs_all_rows"],
            "delta_R1_from_S0": s2b["diffraction_validation"]["delta_R1_from_S0"],
            "status": s2b["status"],
        },
    ]
    for row in rows:
        energy = row["energy_Ry"]
        row["delta_energy_from_S1_eV_per_cell"] = None if energy is None else (energy - s1_energy) * RY_TO_EV
        row["delta_energy_from_S1_meV_per_repeat"] = (
            None if energy is None else (energy - s1_energy) * RY_TO_EV * 1000.0 / repeat_units
        )
        for axis in ("a", "b", "c"):
            value = row["cell"][f"{axis}_angstrom"]
            row[f"{axis}_angstrom"] = value
            row[f"{axis}_delta_percent_from_S0"] = 100.0 * (value / experimental_cell[f"{axis}_angstrom"] - 1.0)

    record = {
        "record_type": "polycryst_stage_comparison", "version": "1.0.0",
        "created_at": datetime.now(timezone.utc).isoformat(), "case_id": case["case_id"],
        "stages": rows,
        "interpretation": {
            "best_experimental_baseline": "S0",
            "recommended_experiment_anchored_DFT_structure": "S1",
            "recommended_zero_pressure_DFT_structure": "S2b",
            "S2a_role": "separates transverse packing relaxation from chain-period relaxation",
            "selection_policy": "retain all stages; the downstream property module chooses a structure by physical purpose and records that choice",
        },
    }
    json_path = output_dir / "S0_S1_S2a_S2b_comparison.json"
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = output_dir / "S0_S1_S2a_S2b_comparison.csv"
    fields = [
        "stage", "role", "a_angstrom", "b_angstrom", "c_angstrom",
        "a_delta_percent_from_S0", "b_delta_percent_from_S0", "c_delta_percent_from_S0",
        "energy_Ry", "delta_energy_from_S1_eV_per_cell", "delta_energy_from_S1_meV_per_repeat",
        "total_force_Ry_per_Bohr", "max_atom_force_Ry_per_Bohr", "space_group",
        "space_group_number", "periodic_bond_status", "R1", "delta_R1_from_S0", "status",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})
    record["artifacts"] = {"json": str(json_path.resolve()), "csv": str(csv_path.resolve())}
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record
