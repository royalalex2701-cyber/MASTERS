from __future__ import annotations

import math
from pathlib import Path

import gemmi
import pytest

from polycrystal_data.models import CoordinateScope, DerivedRecord


ROOT = Path(__file__).resolve().parents[1]
PREPARED_PATH = (
    ROOT
    / "output"
    / "标准数据模型_v1"
    / "tashiro_crystallography_v1"
    / "derived"
    / "tashiro_1997_pe_crystallography_prepared_v1.json"
)


@pytest.fixture()
def prepared() -> DerivedRecord:
    return DerivedRecord.model_validate_json(PREPARED_PATH.read_text(encoding="utf-8"))


def _cell(rep) -> gemmi.UnitCell:
    cell = rep.cell
    return gemmi.UnitCell(
        cell.a_angstrom,
        cell.b_angstrom,
        cell.c_angstrom,
        cell.alpha_deg,
        cell.beta_deg,
        cell.gamma_deg,
    )


def test_asu_expansion_and_two_library_crosscheck(prepared: DerivedRecord) -> None:
    report = prepared.processing.crystallography
    assert report is not None
    assert report.automatic_steps_complete
    assert report.status == "needs_review"
    assert report.source_asu_atom_count == 3
    assert report.expanded_atom_count == 12
    assert report.element_counts == {"C": 4, "H": 8}
    assert report.empirical_formula == "C4H8"
    assert report.chains_per_cell == 2
    assert report.spglib_detected_number == 62
    assert report.spglib_detected_symbol == "Pnma"
    assert not report.forbidden_observed_reflection_ids
    assert not report.reported_absence_mismatches


def test_three_representations_have_correct_scope_and_axis(prepared: DerivedRecord) -> None:
    source = prepared.normalized.source_representation
    standard = prepared.normalized.standard_crystallographic_representation
    working = prepared.normalized.polymer_working_representation
    assert source.coordinates.scope == CoordinateScope.ASYMMETRIC_UNIT
    assert len(source.coordinates.atoms) == 3
    assert source.space_group.hm_symbol == "Pnam"
    assert len(source.space_group.operations) == 8
    assert standard.coordinates.scope == CoordinateScope.ASYMMETRIC_UNIT
    assert len(standard.coordinates.atoms) == 3
    assert standard.space_group.hm_symbol == "Pnma"
    assert standard.chain_axis == "b"
    assert working.coordinates.scope == CoordinateScope.FULL_CELL
    assert len(working.coordinates.atoms) == 12
    assert working.space_group.hm_symbol == "Pnam"
    assert working.chain_axis == "c"


def test_hkl_transformation_preserves_d_spacing(prepared: DerivedRecord) -> None:
    dataset = next(item for item in prepared.normalized.experiment.datasets if item.kind == "hkl_fobs")
    source = prepared.normalized.source_representation
    standard = prepared.normalized.standard_crystallographic_representation
    working = prepared.normalized.polymer_working_representation
    source_set = dataset.reflection_sets_by_representation[source.representation_id]
    standard_set = dataset.reflection_sets_by_representation[standard.representation_id]
    working_set = dataset.reflection_sets_by_representation[working.representation_id]
    assert len(source_set) == len(standard_set) == len(working_set) == 59
    for source_refl, standard_refl, working_refl in zip(source_set, standard_set, working_set):
        source_d = _cell(source).calculate_d([source_refl.h, source_refl.k, source_refl.l])
        standard_d = _cell(standard).calculate_d([standard_refl.h, standard_refl.k, standard_refl.l])
        working_d = _cell(working).calculate_d([working_refl.h, working_refl.k, working_refl.l])
        assert math.isclose(source_d, standard_d, abs_tol=1e-10)
        assert math.isclose(source_d, working_d, abs_tol=1e-10)
        assert (source_refl.h, source_refl.k, source_refl.l) == (working_refl.h, working_refl.k, working_refl.l)


def test_periodic_topology_matches_polyethylene_valence(prepared: DerivedRecord) -> None:
    report = prepared.processing.crystallography
    working = prepared.normalized.polymer_working_representation
    element_by_id = {atom.atom_site_id: atom.element for atom in working.coordinates.atoms}
    degree = {atom_id: 0 for atom_id in element_by_id}
    for bond in report.full_cell_bonds:
        degree[bond.atom1_id] += 1
        degree[bond.atom2_id] += 1
    assert len(report.full_cell_bonds) == 12
    for atom_id, element in element_by_id.items():
        assert degree[atom_id] == (4 if element == "C" else 1)


def test_unknown_occupancy_remains_unknown_in_json(prepared: DerivedRecord) -> None:
    for representation in (
        prepared.normalized.source_representation,
        prepared.normalized.standard_crystallographic_representation,
        prepared.normalized.polymer_working_representation,
    ):
        assert all(atom.occupancy is None for atom in representation.coordinates.atoms)


def test_all_automatic_completion_items_are_resolved(prepared: DerivedRecord) -> None:
    assert prepared.processing.validation.fatal_count == 0
    assert prepared.processing.validation.auto_completion_count == 0
    assert prepared.processing.validation.warning_count == 5
    assert prepared.processing.route_decision.status == "needs_human_review"

