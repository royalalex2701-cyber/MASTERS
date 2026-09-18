from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from polycrystal_data.models import DerivedRecord, Severity
from polycrystal_data.provenance import sha256_file, write_json_new
from polycrystal_data.validation import run_three_level_validation


ROOT = Path(__file__).resolve().parents[1]
RECORD_PATH = (
    ROOT
    / "output"
    / "标准数据模型_v1"
    / "tashiro_derived_record_v1"
    / "derived"
    / "tashiro_1997_pe_derived_record_v1.json"
)


@pytest.fixture()
def record() -> DerivedRecord:
    return DerivedRecord.model_validate_json(RECORD_PATH.read_text(encoding="utf-8"))


def test_tashiro_record_is_pydantic_valid(record: DerivedRecord) -> None:
    assert record.data_model_version == "polycrystal-derived-json/1.0.0"
    assert record.normalized.source_representation.coordinates is not None
    assert len(record.normalized.source_representation.coordinates.atoms) == 3
    reflection_table = next(
        dataset for dataset in record.normalized.experiment.datasets if dataset.kind == "hkl_fobs"
    )
    assert len(reflection_table.reflections) == 59


def test_raw_snapshots_match_registered_hashes(record: DerivedRecord) -> None:
    artifacts = [record.raw_source.primary_json, *record.raw_source.supplementary_inputs]
    for artifact in artifacts:
        assert artifact.snapshot_path is not None
        assert sha256_file(artifact.snapshot_path) == artifact.sha256


def test_unknown_occupancy_is_not_silently_filled(record: DerivedRecord) -> None:
    coordinates = record.normalized.source_representation.coordinates
    assert coordinates is not None
    assert all(atom.occupancy is None for atom in coordinates.atoms)
    assumption = next(
        item for item in record.processing.assumptions
        if item.assumption_id == "full_occupancy_pending_confirmation"
    )
    assert assumption.status == "proposed"


def test_stages_are_independent_and_not_claimed_complete(record: DerivedRecord) -> None:
    assert record.results.s0.status == "not_started"
    assert record.results.s1.status == "not_started"
    assert record.results.s2a.status == "not_started"
    assert record.results.s2b.status == "not_started"
    assert len({record.results.s0.stage, record.results.s1.stage, record.results.s2a.stage, record.results.s2b.stage}) == 4


def test_three_level_report_contains_no_fatal_for_current_input(record: DerivedRecord) -> None:
    report = run_three_level_validation(record)
    assert report.fatal_count == 0
    assert report.warning_count == 5
    assert report.auto_completion_count == 4
    assert report.can_continue
    assert {issue.severity for issue in report.issues} == {Severity.WARNING, Severity.AUTO_COMPLETION}


def test_space_group_name_number_conflict_is_fatal(record: DerivedRecord) -> None:
    broken = record.model_copy(deep=True)
    assert broken.normalized.source_representation.space_group is not None
    broken.normalized.source_representation.space_group.number = 1
    report = run_three_level_validation(broken)
    issue = next(item for item in report.issues if item.code == "SYMMETRY_NAME_NUMBER_CONFLICT")
    assert issue.severity == Severity.FATAL
    assert issue.blocks_progress
    assert not report.can_continue


def test_write_json_new_refuses_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "derived.json"
    write_json_new(target, {"version": 1})
    with pytest.raises(FileExistsError):
        write_json_new(target, {"version": 2})
    assert json.loads(target.read_text(encoding="utf-8")) == {"version": 1}


def test_extra_fields_are_rejected(record: DerivedRecord) -> None:
    payload = record.model_dump(mode="json")
    invalid = copy.deepcopy(payload)
    invalid["silent_unknown_field"] = True
    with pytest.raises(Exception):
        DerivedRecord.model_validate(invalid)
