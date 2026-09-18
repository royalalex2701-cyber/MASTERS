from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from polycrystal_data.models import DerivedRecord
from polycrystal_data.provenance import sha256_file


ROOT = Path(__file__).resolve().parents[1]
S0_ROOT = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0_v1"
S0_RECORD_PATH = S0_ROOT / "derived" / "tashiro_1997_pe_S0_reported_v1.json"
PREPARED_PATH = (
    ROOT
    / "output"
    / "标准数据模型_v1"
    / "tashiro_crystallography_v1"
    / "derived"
    / "tashiro_1997_pe_crystallography_prepared_v1.json"
)


def _load(path: Path) -> DerivedRecord:
    return DerivedRecord.model_validate_json(path.read_text(encoding="utf-8"))


def test_s0_is_complete_but_later_dft_stages_are_not() -> None:
    record = _load(S0_RECORD_PATH)
    assert record.results.s0.status == "complete"
    assert record.results.s1.status == "not_started"
    assert record.results.s2a.status == "not_started"
    assert record.results.s2b.status == "not_started"


def test_s0_does_not_change_cell_or_coordinates() -> None:
    before = _load(PREPARED_PATH)
    after = _load(S0_RECORD_PATH)
    assert after.normalized.polymer_working_representation.cell == before.normalized.polymer_working_representation.cell
    assert after.normalized.polymer_working_representation.coordinates == before.normalized.polymer_working_representation.coordinates


def test_s0_structure_factor_regression_matches_historical_result() -> None:
    summary = json.loads((S0_ROOT / "reports" / "tashiro_S0_summary_v1.json").read_text(encoding="utf-8"))
    assert summary["row_count"] == 59
    assert math.isclose(summary["R1_overlap_intensity_grouped"], 0.11214806798978717, abs_tol=1e-12)
    assert math.isclose(summary["implementation_validation_R1_vs_reported_Fcalc"], 0.011094035168631599, abs_tol=1e-12)
    assert summary["maximum_abs_d_difference_angstrom"] < 0.04


def test_s0_fcalc_table_has_59_rows() -> None:
    with (S0_ROOT / "diffraction" / "tashiro_S0_Fcalc_59_rows.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 59
    assert all(row["F_observed"] and row["F_calculated_S0_raw"] for row in rows)


def test_full_occupancy_is_branch_assumption_not_source_mutation() -> None:
    record = _load(S0_RECORD_PATH)
    source_atoms = record.normalized.source_representation.coordinates.atoms
    working_atoms = record.normalized.polymer_working_representation.coordinates.atoms
    assert all(atom.occupancy is None for atom in source_atoms)
    assert all(atom.occupancy is None for atom in working_atoms)
    assumption = next(
        item for item in record.processing.assumptions
        if item.assumption_id == "full_occupancy_pending_confirmation"
    )
    assert assumption.status == "accepted"
    assert assumption.accepted_by == "program_branch"


def test_s0_artifact_hashes_are_current() -> None:
    record = _load(S0_RECORD_PATH)
    artifacts = [record.results.s0.structure_artifact, *record.results.s0.output_artifacts]
    for artifact in artifacts:
        assert sha256_file(artifact.snapshot_path) == artifact.sha256
