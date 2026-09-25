#!/usr/bin/env python3
"""Run positive and negative regression tests for the PolyCryst schema suite."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

from validate_record import (
    REFINEMENT_PROFILE_ITEM_CODES,
    csp_readiness,
    minimum_scope_c,
    refinement_reproducibility,
    schema_findings,
    semantic_findings,
)


PROJECT_DIR = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_DIR / "dist" / "polycryst-literature-record-1.0.0.schema.json"
EXAMPLES_DIR = PROJECT_DIR / "examples"
SEMANTIC_RULES_PATH = PROJECT_DIR / "rules" / "semantic_validation_rules_v1.json"
RISK_PROFILE_PATH = PROJECT_DIR / "rules" / "risk_review_profile_v1.json"


def load(name: str):
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


def rule_ids(findings):
    return {item["rule_id"] for item in findings}


def require(condition: bool, message: str):
    if not condition:
        raise AssertionError(message)


def claim(claim_id: str, evidence_span_id: str, status: str = "human_verified"):
    return {
        "claim_id": claim_id,
        "global_id": f"urn:polycryst:claim:test:{claim_id.replace('_', '-')}",
        "status": "active",
        "evidence_span_ids": [evidence_span_id],
        "review": {"risk_level": "critical", "status": status, "extraction_confidence": 1.0},
    }


def reported_number(claim_id: str, value: float, text: str, evidence_span_id: str):
    return {"claim": claim(claim_id, evidence_span_id), "value": value, "reported_text": text}


def reported_quantity(claim_id: str, value: float, unit: str, text: str, evidence_span_id: str):
    result = reported_number(claim_id, value, text, evidence_span_id)
    result["unit"] = unit
    return result


def reported_text(claim_id: str, value: str, text: str, evidence_span_id: str):
    return {"claim": claim(claim_id, evidence_span_id), "value": value, "reported_text": text}


def reported_group(claim_id: str, text: str, evidence_span_id: str):
    return {"claim": claim(claim_id, evidence_span_id), "reported_text": text}


def csp_status(record, assessment_type: str, phase_state_id: str):
    matches = [
        item for item in csp_readiness(record)
        if item["assessment_type"] == assessment_type and item.get("phase_state_id") == phase_state_id
    ]
    require(len(matches) == 1, f"expected one {assessment_type} assessment for {phase_state_id}")
    return matches[0]


def csp_ready_variant(record):
    result = copy.deepcopy(record)
    feature = result["source_report"]["polymer_crystal_features"][0]
    feature["repeat_units_per_fiber_repeat"] = reported_number(
        "claim_repeat_units_ready", 1, "one repeat unit per fiber repeat", "evidence_cell_complete"
    )
    cell = result["source_report"]["unit_cells"][0]
    cell["reported_setting"] = reported_text(
        "claim_setting_ready", "standard Pnma setting", "standard Pnma setting", "evidence_cell_complete"
    )
    experiment = result["source_report"]["diffraction_experiments"][0]
    experiment["wavelength"] = reported_quantity(
        "claim_wavelength_ready", 1.5406, "angstrom", "Cu K-alpha, 1.5406 A", "evidence_refinement_complete"
    )
    experiment["geometry"] = reported_group(
        "claim_geometry_ready", "fiber transmission geometry", "evidence_refinement_complete"
    )
    result["review_events"].append({
        "review_event_id": "review_dataset_ready",
        "global_id": "urn:polycryst:review-event:test:dataset-ready",
        "risk_category": "large_dataset_transcription",
        "risk_level": "critical",
        "targets": [{"target_type": "dataset", "local_id": "dataset_fiber_profile"}],
        "decision": "verified",
        "rationale": "Machine-readable profile and its phase-state assignment were checked.",
        "reviewer": "Test reviewer",
        "reviewed_at": "2026-09-03T00:00:00Z",
    })
    return result


def main() -> int:
    subprocess.run([sys.executable, str(PROJECT_DIR / "scripts" / "bundle_schema.py")], check=True)
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    defined_rules = {
        item["rule_id"]
        for item in json.loads(SEMANTIC_RULES_PATH.read_text(encoding="utf-8"))["rules"]
    }
    emitted_rules = set(re.findall(
        r"PCX-[A-Z]+-[0-9]{3}",
        (PROJECT_DIR / "scripts" / "validate_record.py").read_text(encoding="utf-8"),
    ))
    require(emitted_rules <= defined_rules, f"validator emits undefined rule IDs: {sorted(emitted_rules - defined_rules)}")

    risk_profile = json.loads(RISK_PROFILE_PATH.read_text(encoding="utf-8"))
    critical_patterns = set(risk_profile.get("critical_field_patterns", []))
    require({
        "/source_report/structure_models/*/source_chemical_representation_ids",
        "/source_report/structure_models/*/bonds/*",
        "/source_report/structure_models/*/periodic_bonds/*",
    } <= critical_patterns, "risk policy must classify structure-model chemistry and connectivity as critical")
    digitization_trigger = next(
        item for item in risk_profile.get("risk_triggers", []) if item.get("trigger_id") == "PCX-RISK-002"
    )
    digitization_conditions = digitization_trigger.get("when", {}).get("conditions", [])
    require(
        any(
            item.get("field_pattern") == "/source_report/structure_models/*/capture_origin"
            and item.get("value") == "digitized_from_figure"
            for item in digitization_conditions
        ),
        "risk policy must trigger on digitized structure models",
    )
    require(
        "refinement_reproducibility" in digitization_trigger.get("blocks_dimensions_until_reviewed", []),
        "unreviewed digitization must block refinement reproducibility",
    )

    example_names = [
        "minimum_indexed_record.json",
        "complete_refined_structure.json",
        "conflicting_source_values.json",
        "digitized_from_figure.json",
        "source_name_with_project_reference_repeat_unit.json",
        "accepted_and_rejected_candidates.json"
    ]
    examples = {name: load(name) for name in example_names}

    for name, record in examples.items():
        require(not schema_findings(record, schema), f"{name} failed JSON Schema validation")
        require(not semantic_findings(record), f"{name} failed semantic validation")

    # The v1 corpus scope is intentionally limited to one unambiguous
    # constitutional repeat unit per polymer.  Keep these negative checks so
    # copolymer/blend compatibility cannot be reintroduced accidentally.
    removed_copolymer_fields = {
        "composition_type": reported_text(
            "claim_removed_composition_type", "copolymer", "copolymer", "evidence_polymer_x"
        ),
        "components": [{"component_id": "component_a", "name": reported_text(
            "claim_removed_component", "A", "A", "evidence_polymer_x"
        )}],
        "sequence_description": reported_text(
            "claim_removed_sequence", "random", "random", "evidence_polymer_x"
        ),
    }
    for field_name, field_value in removed_copolymer_fields.items():
        out_of_scope = copy.deepcopy(examples["minimum_indexed_record.json"])
        out_of_scope["source_report"]["polymer_entities"][0][field_name] = field_value
        require(
            schema_findings(out_of_scope, schema),
            f"removed copolymer field {field_name} must be rejected",
        )

    multi_polymer_sample = copy.deepcopy(examples["minimum_indexed_record.json"])
    multi_polymer_sample["source_report"]["samples"][0]["polymer_ids"] = ["polymer_x", "polymer_y"]
    require(
        schema_findings(multi_polymer_sample, schema),
        "a sample linked to multiple polymers must be rejected",
    )

    multi_polymer_phase = copy.deepcopy(examples["minimum_indexed_record.json"])
    multi_polymer_phase["source_report"]["phases"][0]["polymer_ids"] = ["polymer_x", "polymer_y"]
    require(
        schema_findings(multi_polymer_phase, schema),
        "a crystalline phase linked to multiple polymers must be rejected",
    )

    partial_adp = copy.deepcopy(examples["complete_refined_structure.json"])
    partial_adp["source_report"]["structure_models"][0]["atom_sites"][0]["adp"] = {
        "parameterization": "Uij",
        "component_completeness": "partial",
        "anisotropic_11": {
            "claim": {
                "claim_id": "claim_c1_u11",
                "global_id": "urn:polycryst:claim:example:complete:c1-u11",
                "status": "active",
                "evidence_span_ids": ["evidence_atoms_complete"],
                "review": {"risk_level": "critical", "status": "human_verified", "extraction_confidence": 1.0}
            },
            "value": 0.012,
            "reported_text": "U11 = 0.012"
        },
        "convention_description": {"status": "missing", "reason": "not_reported"}
    }
    require(not schema_findings(partial_adp, schema), "partial unitless historical ADP must be representable")
    require(not semantic_findings(partial_adp), "partial unitless historical ADP must preserve valid references")

    untitled_supplement = copy.deepcopy(examples["minimum_indexed_record.json"])
    untitled_supplement["associated_resources"] = [{
        "resource_id": "resource_supplement",
        "global_id": "urn:polycryst:resource:example:minimum-cell:supplement",
        "relation": "supplement_to",
        "title": {"status": "missing", "reason": "not_reported"},
        "artifact": {
            "artifact_id": "artifact_supplement_pdf",
            "global_id": "urn:polycryst:artifact:example:minimum-cell:supplement",
            "origin": "source_provided",
            "role": "supplementary_document",
            "availability": "available",
            "uri": "https://example.org/supplement.pdf",
            "media_type": "application/pdf"
        }
    }]
    require(not schema_findings(untitled_supplement, schema), "an untitled linked supplement must be representable without inventing a title")
    require(not semantic_findings(untitled_supplement), "an untitled linked supplement must preserve valid identifiers")

    correction_source = copy.deepcopy(examples["minimum_indexed_record.json"])
    correction_source["associated_resources"] = [{
        "resource_id": "resource_correction",
        "global_id": "urn:polycryst:resource:test:minimum-cell-correction",
        "relation": "correction_to",
        "title": "Correction to the indexed-cell report",
        "artifact": {
            "artifact_id": "artifact_correction_pdf",
            "global_id": "urn:polycryst:artifact:test:minimum-cell-correction",
            "origin": "source_provided",
            "role": "correction_document",
            "availability": "available",
            "uri": "https://example.org/correction.pdf",
            "media_type": "application/pdf",
        },
    }]
    correction_source["source_report"]["evidence_spans"][0]["source_artifact_id"] = "artifact_correction_pdf"
    require(not schema_findings(correction_source, schema), "a linked correction document must be a valid source resource")
    require(not semantic_findings(correction_source), "claims may cite a source-provided correction document")
    require(
        minimum_scope_c(correction_source)["status"] == "met",
        "a reviewed qualifying cell reported by a linked correction may meet minimum scope C",
    )

    external_registry_input = copy.deepcopy(examples["source_name_with_project_reference_repeat_unit.json"])
    external_registry_input["normalization_layer"]["normalization_events"].append({
        "normalization_id": "normalization_external_registry_test",
        "global_id": "urn:polycryst:normalization:test:external-registry",
        "operation_class": "identifier_normalization",
        "inputs": [{
            "reference_type": "external_registry_entity",
            "global_id": "urn:polycryst:registry:polymer:polyethylene",
        }],
        "rule_id": "test-external-registry-input",
        "rule_version": "1.0.0",
        "outputs": [{
            "output_id": "output_external_registry_test",
            "subject_ref": {"entity_type": "source_polymer_entity", "local_id": "polymer_pe_name_only"},
            "predicate": "normalized_external_registry_identifier",
            "value": "urn:polycryst:registry:polymer:polyethylene",
            "value_origin": "normalized",
            "not_reported_by_source": True,
        }],
        "review": {
            "risk_level": "high", "status": "human_verified", "extraction_confidence": 1.0,
            "reviewer": "Test reviewer", "reviewed_at": "2026-09-03T00:00:00Z",
        },
        "not_reported_by_source": True,
    })
    require(
        not schema_findings(external_registry_input, schema),
        "external_registry_entity input must use global_id without an invented local_id",
    )
    require(
        not semantic_findings(external_registry_input),
        "a global-only external-registry input must not be treated as a dangling local reference",
    )

    bad_project_link = copy.deepcopy(examples["source_name_with_project_reference_repeat_unit.json"])
    bad_project_link["normalization_layer"]["project_reference_chemical_models"][0]["canonical_entity_link_id"] = "link_missing"
    require(
        "PCX-NORM-005" in rule_ids(semantic_findings(bad_project_link)),
        "a project reference chemical model must resolve its explicit canonical link",
    )
    nonexact_project_link = copy.deepcopy(examples["source_name_with_project_reference_repeat_unit.json"])
    nonexact_project_link["normalization_layer"]["canonical_entity_links"][0]["mapping_strength"] = "close_match"
    require(
        "PCX-NORM-005" in rule_ids(semantic_findings(nonexact_project_link)),
        "a non-exact canonical mapping cannot authorize a project repeat-unit model",
    )
    unreviewed_project_link = copy.deepcopy(examples["source_name_with_project_reference_repeat_unit.json"])
    unreviewed_project_link["normalization_layer"]["canonical_entity_links"][0]["review"]["status"] = "machine_checked"
    require(
        "PCX-NORM-005" in rule_ids(semantic_findings(unreviewed_project_link)),
        "machine checking cannot replace the human verification required for a project chemical reference",
    )
    mismatched_project_canonical_id = copy.deepcopy(examples["source_name_with_project_reference_repeat_unit.json"])
    mismatched_project_canonical_id["normalization_layer"]["project_reference_chemical_models"][0]["canonical_polymer_global_id"] = (
        "urn:polycryst:registry:polymer:not-the-linked-polymer"
    )
    require(
        "PCX-NORM-005" in rule_ids(semantic_findings(mismatched_project_canonical_id)),
        "the project model canonical global ID must equal the linked canonical entity ID",
    )

    internal_input_without_local_id = copy.deepcopy(external_registry_input)
    internal_reference = internal_input_without_local_id["normalization_layer"]["normalization_events"][0]["inputs"][0]
    internal_reference.clear()
    internal_reference.update({
        "reference_type": "entity",
        "global_id": "urn:polycryst:source-polymer:example:pe-name-only",
    })
    require(
        schema_findings(internal_input_without_local_id, schema),
        "an internal input reference must not omit local_id even when global_id is present",
    )

    structural_relationship = copy.deepcopy(examples["minimum_indexed_record.json"])
    structural_relationship["relationships"] = [{
        "relationship_id": "relationship_phase_polymer",
        "global_id": "urn:polycryst:relationship:test:phase-polymer",
        "subject_ref": {"entity_type": "source_phase", "local_id": "phase_form_i"},
        "predicate": "describes_polymer",
        "object_ref": {"entity_type": "source_polymer_entity", "local_id": "polymer_x"},
        "relationship_layer": "record_structural",
        "review": {
            "risk_level": "high", "status": "human_verified", "extraction_confidence": 1.0,
            "reviewer": "Test reviewer", "reviewed_at": "2026-09-03T00:00:00Z",
        },
    }]
    require(not schema_findings(structural_relationship, schema), "a structural relationship needs no author-claim basis")
    require(not semantic_findings(structural_relationship), "a structural relationship without a provenance claim must be valid")

    disguised_source_relationship = copy.deepcopy(structural_relationship)
    disguised_source_relationship["relationships"][0]["basis_claim_ids"] = ["claim_polymer_name"]
    require(
        "PCX-NORM-006" in rule_ids(semantic_findings(disguised_source_relationship)),
        "record_structural relationships must not carry author-claim provenance as though source-reported",
    )

    require(minimum_scope_c(examples["minimum_indexed_record.json"])["status"] == "met", "minimum example must meet scope C")
    require(minimum_scope_c(examples["digitized_from_figure.json"])["status"] == "not_met", "figure-only example must not meet scope C")
    conservative_csp = csp_readiness(examples["complete_refined_structure.json"])
    require(
        all(item["status"] == "not_ready" for item in conservative_csp),
        "coordinates or a structure model must not hide missing chain periodicity, setting, or dataset context",
    )
    csp_ready = csp_ready_variant(examples["complete_refined_structure.json"])
    require(not schema_findings(csp_ready, schema), "CSP-ready edge variant must remain schema-valid")
    require(not semantic_findings(csp_ready), "CSP-ready edge variant must remain semantically valid")
    require(
        all(item["status"] == "ready" for item in csp_readiness(csp_ready)),
        "the fully reviewed, same-phase-state CSP edge variant must be ready for all three profiles",
    )

    no_refinement_assessment = refinement_reproducibility(examples["minimum_indexed_record.json"])
    require(
        len(no_refinement_assessment) == 1 and no_refinement_assessment[0]["status"] == "not_applicable",
        "a record that reports indexing but no refinement must be not_applicable, not failed",
    )
    pending_refinement_record = copy.deepcopy(examples["minimum_indexed_record.json"])
    pending_refinement_record["source_report"]["coverage"]["refinement"]["extraction_progress"] = "not_started"
    require(
        refinement_reproducibility(pending_refinement_record)[0]["status"] == "not_evaluated",
        "an unexamined refinement section must remain distinct from a checked source that reports no refinement",
    )
    refinement_assessments = refinement_reproducibility(examples["complete_refined_structure.json"])
    require(len(refinement_assessments) == 1, "emit exactly one reproducibility assessment per source-reported refinement")
    refinement_assessment = refinement_assessments[0]
    require(refinement_assessment["refinement_id"] == "refinement_pe", "the assessment must identify its refinement target")
    require(
        [item["code"] for item in refinement_assessment["check_items"]] == REFINEMENT_PROFILE_ITEM_CODES,
        "the validator must emit each refinement-profile item exactly once and in profile order",
    )
    require(refinement_assessment["status"] != "ready", "a sparse historical refinement report must not be overstated as publication-level ready")
    require("score" not in refinement_assessment, "refinement reproducibility must never collapse to a numeric score")
    require(
        any(item.endswith(":source_not_reported") for item in refinement_assessment["missing_items"]),
        "checked source omissions must be labelled source_not_reported",
    )
    method_only_refinement = copy.deepcopy(examples["complete_refined_structure.json"])
    method_only_refinement["source_report"]["refinements"][0]["status"] = "method_only"
    require(
        refinement_reproducibility(method_only_refinement)[0]["status"] == "not_applicable",
        "a method mention without a reported refinement outcome is not an applicable reproducibility target",
    )
    invalid_refinement_cell = copy.deepcopy(examples["complete_refined_structure.json"])
    invalid_cell = invalid_refinement_cell["source_report"]["unit_cells"][0]
    invalid_cell["angle_alpha"]["value"] = 10
    invalid_cell["angle_beta"]["value"] = 10
    invalid_cell["angle_gamma"]["value"] = 170
    invalid_refinement_assessment = refinement_reproducibility(invalid_refinement_cell)[0]
    require(
        "PCX-CELL-002" in invalid_refinement_assessment["blocking_rule_ids"],
        "a cell-metric rule cited by the refinement profile must reach that assessment even if blocks_dimensions metadata omits it",
    )
    require(
        invalid_refinement_assessment["status"] == "not_ready",
        "a fatal/error profile rule must prevent refinement reproducibility readiness",
    )

    missing_source = copy.deepcopy(examples["minimum_indexed_record.json"])
    del missing_source["source_report"]
    require(schema_findings(missing_source, schema), "missing source_report must fail JSON Schema")

    released_without_report = copy.deepcopy(examples["complete_refined_structure.json"])
    del released_without_report["validation_report"]
    require(schema_findings(released_without_report, schema), "released record without validation_report must fail JSON Schema")

    stale_embedded_assessment = copy.deepcopy(examples["complete_refined_structure.json"])
    embedded_scope = next(
        item for item in stale_embedded_assessment["validation_report"]["assessments"]
        if item["assessment_type"] == "minimum_scope_c"
    )
    embedded_scope["status"] = "conditionally_met"
    require(not schema_findings(stale_embedded_assessment, schema), "a stale but well-formed embedded status is a semantic issue")
    require(
        "PCX-VAL-001" in rule_ids(semantic_findings(stale_embedded_assessment)),
        "an embedded assessment status must match the current non-recursive derivation",
    )

    stale_source_fidelity = copy.deepcopy(examples["complete_refined_structure.json"])
    embedded_fidelity = next(
        item for item in stale_source_fidelity["validation_report"]["assessments"]
        if item["assessment_type"] == "source_fidelity"
    )
    embedded_fidelity["status"] = "conditionally_ready"
    require(not schema_findings(stale_source_fidelity, schema), "a stale source-fidelity status is a semantic issue")
    require(
        "PCX-VAL-001" in rule_ids(semantic_findings(stale_source_fidelity)),
        "source_fidelity status must be recomputed from its own rules without recursive embedded checks",
    )

    incomplete_embedded_contract = copy.deepcopy(examples["complete_refined_structure.json"])
    embedded_fidelity = next(
        item for item in incomplete_embedded_contract["validation_report"]["assessments"]
        if item["assessment_type"] == "source_fidelity"
    )
    embedded_fidelity.pop("warning_rule_ids")
    require(not schema_findings(incomplete_embedded_contract, schema), "profile output fields may be stricter than the generic assessment schema")
    require(
        "PCX-VAL-001" in rule_ids(semantic_findings(incomplete_embedded_contract)),
        "a readiness-profile assessment must inherit every common required output field",
    )

    dangling_phase = copy.deepcopy(examples["minimum_indexed_record.json"])
    dangling_phase["source_report"]["phase_states"][0]["phase_id"] = "phase_does_not_exist"
    require("PCX-ID-002" in rule_ids(semantic_findings(dangling_phase)), "dangling reference must trigger PCX-ID-002")

    false_raw = copy.deepcopy(examples["digitized_from_figure.json"])
    false_raw["source_report"]["artifacts"][0]["role"] = "raw_diffraction_data"
    require("PCX-EVD-006" in rule_ids(semantic_findings(false_raw)), "extractor derivative labelled raw must trigger PCX-EVD-006")

    invalid_selection = copy.deepcopy(examples["conflicting_source_values.json"])
    invalid_selection["conflict_sets"][0]["selection"]["preferred_claim_id"] = "claim_polymer_y"
    require("PCX-ID-005" in rule_ids(semantic_findings(invalid_selection)), "out-of-set preferred claim must trigger PCX-ID-005")

    nonpositive_cell = copy.deepcopy(examples["minimum_indexed_record.json"])
    nonpositive_cell["source_report"]["unit_cells"][0]["length_a"]["value"] = -7.4
    require("PCX-CELL-001" in rule_ids(semantic_findings(nonpositive_cell)), "non-positive reported cell must trigger review")

    false_reconstructable_cell = copy.deepcopy(examples["minimum_indexed_record.json"])
    false_reconstructable_cell["source_report"]["unit_cells"][0]["reported_completeness"] = "metric_reconstructable_from_reported_symmetry"
    false_reconstructable_cell["source_report"]["unit_cells"][0]["crystal_system"] = reported_text(
        "claim_false_reconstructable_system", "orthorhombic", "orthorhombic", "evidence_cell_table"
    )
    del false_reconstructable_cell["source_report"]["unit_cells"][0]["length_c"]
    require(
        not schema_findings(false_reconstructable_cell, schema),
        "the structural schema intentionally permits semantic review of a claimed reconstructible metric",
    )
    require(
        "PCX-CELL-003" in rule_ids(semantic_findings(false_reconstructable_cell)),
        "a reconstructible completeness label without enough independent parameters must trigger PCX-CELL-003",
    )

    indefinite_metric = copy.deepcopy(examples["minimum_indexed_record.json"])
    indefinite_metric["source_report"]["unit_cells"][0]["angle_alpha"]["value"] = 10
    indefinite_metric["source_report"]["unit_cells"][0]["angle_beta"]["value"] = 10
    indefinite_metric["source_report"]["unit_cells"][0]["angle_gamma"]["value"] = 170
    require(
        "PCX-CELL-002" in rule_ids(semantic_findings(indefinite_metric)),
        "individually bounded angles that form an indefinite metric must trigger PCX-CELL-002",
    )
    require(
        minimum_scope_c(indefinite_metric)["status"] != "met",
        "a non-positive-definite cell metric must not meet minimum scope C",
    )

    anomalous_reported_fraction = copy.deepcopy(examples["complete_refined_structure.json"])
    anomalous_reported_fraction["source_report"]["refinements"][0]["fit_statistics"]["r_wp"]["value"] = -0.5
    require(
        not schema_findings(anomalous_reported_fraction, schema),
        "a negative source-reported fraction-like value must remain structurally representable",
    )
    require(
        "PCX-NUM-001" in rule_ids(semantic_findings(anomalous_reported_fraction)),
        "an out-of-range reported fraction must be preserved and flagged for review",
    )

    ordered_reported_range = copy.deepcopy(examples["minimum_indexed_record.json"])
    ordered_reported_range["source_report"]["phase_states"][0]["conditions"] = {
        "temperature": {
            "claim": claim("claim_temperature_range", "evidence_cell_table"),
            "lower_value": 290,
            "upper_value": 310,
            "unit": "K",
            "reported_text": "290-310 K",
        }
    }
    require(not schema_findings(ordered_reported_range, schema), "an ordered source-reported range must be representable")
    require(
        "PCX-NUM-002" not in rule_ids(semantic_findings(ordered_reported_range)),
        "an ordered source-reported range must not trigger PCX-NUM-002",
    )
    inverted_reported_range = copy.deepcopy(ordered_reported_range)
    inverted_reported_range["source_report"]["phase_states"][0]["conditions"]["temperature"].update({
        "lower_value": 310,
        "upper_value": 290,
        "reported_text": "310-290 K",
    })
    require(not schema_findings(inverted_reported_range, schema), "an inverted reported range must be preserved structurally")
    require(
        "PCX-NUM-002" in rule_ids(semantic_findings(inverted_reported_range)),
        "an inverted reported range must trigger review without swapping its bounds",
    )

    ordered_negative_uncertainty_bounds = copy.deepcopy(examples["minimum_indexed_record.json"])
    ordered_negative_uncertainty_bounds["source_report"]["unit_cells"][0]["length_a"]["scientific_uncertainty"] = {
        "kind": "confidence_interval",
        "lower_bound": -0.2,
        "upper_bound": 0.3,
        "unit": "angstrom",
        "reported_text": "-0.2 to 0.3 A",
    }
    require(
        not schema_findings(ordered_negative_uncertainty_bounds, schema),
        "negative interval bounds are valid coordinates of an uncertainty interval, not negative magnitudes",
    )
    ordered_uncertainty_rules = rule_ids(semantic_findings(ordered_negative_uncertainty_bounds))
    require("PCX-UNC-003" not in ordered_uncertainty_rules, "a negative lower interval bound must not be treated as a negative error magnitude")
    require("PCX-UNC-005" not in ordered_uncertainty_rules, "ordered scientific uncertainty bounds must not trigger interval review")
    inverted_uncertainty_bounds = copy.deepcopy(ordered_negative_uncertainty_bounds)
    uncertainty = inverted_uncertainty_bounds["source_report"]["unit_cells"][0]["length_a"]["scientific_uncertainty"]
    uncertainty["lower_bound"], uncertainty["upper_bound"] = 0.3, -0.2
    require(not schema_findings(inverted_uncertainty_bounds, schema), "an inverted uncertainty interval must remain structurally representable")
    require(
        "PCX-UNC-005" in rule_ids(semantic_findings(inverted_uncertainty_bounds)),
        "inverted scientific uncertainty bounds must trigger review without rewriting",
    )

    no_digitization_metadata = copy.deepcopy(examples["digitized_from_figure.json"])
    no_digitization_metadata["source_report"]["figure_digitizations"] = []
    require("PCX-EVD-005" in rule_ids(semantic_findings(no_digitization_metadata)), "digitized data without metadata must trigger PCX-EVD-005")

    wrong_digitization_reference_type = copy.deepcopy(examples["digitized_from_figure.json"])
    wrong_digitization_reference_type["source_report"]["datasets"][0]["digitization_ids"] = ["evidence_curve_figure"]
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(wrong_digitization_reference_type)),
        "digitization_ids must resolve specifically to figure_digitizations",
    )

    unrelated_digitization = copy.deepcopy(examples["digitized_from_figure.json"])
    unrelated_task = copy.deepcopy(unrelated_digitization["source_report"]["figure_digitizations"][0])
    unrelated_task["digitization_id"] = "digitization_unrelated_task"
    unrelated_task["global_id"] = "urn:polycryst:digitization:test:unrelated-task"
    unrelated_task["evidence_span_id"] = "evidence_digitized_identity"
    unrelated_digitization["source_report"]["figure_digitizations"].append(unrelated_task)
    unrelated_digitization["source_report"]["datasets"][0]["digitization_ids"] = ["digitization_unrelated_task"]
    require(
        "PCX-EVD-005" in rule_ids(semantic_findings(unrelated_digitization)),
        "an unrelated digitization task elsewhere in the record must not satisfy a dataset link",
    )

    unreviewed_digitization_task = copy.deepcopy(examples["digitized_from_figure.json"])
    unreviewed_digitization_task["source_report"]["figure_digitizations"][0]["review"]["status"] = "machine_checked"
    require(
        "PCX-EVD-005" in rule_ids(semantic_findings(unreviewed_digitization_task)),
        "a linked digitization task must complete human review",
    )

    no_digitization_limit_record = copy.deepcopy(examples["digitized_from_figure.json"])
    no_digitization_limit_record["source_report"]["figure_digitizations"][0].pop("notes", None)
    for point in no_digitization_limit_record["source_report"]["datasets"][0]["profile_points"]:
        point["position"].pop("digitization_uncertainty", None)
        point["observed"].pop("digitization_uncertainty", None)
    require(
        "PCX-EVD-005" in rule_ids(semantic_findings(no_digitization_limit_record)),
        "a linked digitization must retain value-level uncertainty or a reviewed limitation note",
    )

    contradictory_coverage = copy.deepcopy(examples["minimum_indexed_record.json"])
    contradictory_coverage["source_report"]["coverage"]["unit_cell"]["source_availability"] = "not_reported"
    require("PCX-EVD-007" in rule_ids(semantic_findings(contradictory_coverage)), "coverage/content mismatch must trigger PCX-EVD-007")

    falsely_complete_adp = copy.deepcopy(partial_adp)
    falsely_complete_adp["source_report"]["structure_models"][0]["atom_sites"][0]["adp"]["component_completeness"] = "all_six_explicitly_reported"
    require(schema_findings(falsely_complete_adp, schema), "an ADP declared as all-six-reported must contain all six components")

    bond_ids_as_endpoints = copy.deepcopy(examples["complete_refined_structure.json"])
    bond_model = bond_ids_as_endpoints["source_report"]["structure_models"][0]
    bond_model["bonds"][0]["atom_1"] = "site_c1"
    bond_model["bonds"][0]["atom_2"] = "site_c2"
    bond_model["periodic_bonds"][0]["atom_1"] = "site_c2"
    bond_model["periodic_bonds"][0]["atom_2"] = "site_c1"
    require(not schema_findings(bond_ids_as_endpoints, schema), "bond endpoints may explicitly use atom_site_id values")
    require(not semantic_findings(bond_ids_as_endpoints), "both label and atom_site_id endpoint forms must resolve in their own model")

    broken_ordinary_bond = copy.deepcopy(examples["complete_refined_structure.json"])
    broken_ordinary_bond["source_report"]["structure_models"][0]["bonds"][0]["atom_2"] = "C999"
    require(
        "PCX-MOD-011" in rule_ids(semantic_findings(broken_ordinary_bond)),
        "an ordinary bond endpoint outside its structure model must trigger PCX-MOD-011",
    )
    broken_periodic_bond = copy.deepcopy(examples["complete_refined_structure.json"])
    broken_periodic_bond["source_report"]["structure_models"][0]["periodic_bonds"][0]["atom_2"] = "C999"
    require(
        "PCX-MOD-009" in rule_ids(semantic_findings(broken_periodic_bond)),
        "a structure-model periodic bond endpoint outside that model must trigger PCX-MOD-009",
    )
    unresolved_source_chemistry = copy.deepcopy(examples["complete_refined_structure.json"])
    unresolved_source_chemistry["source_report"]["structure_models"][0]["source_chemical_representation_ids"] = ["representation_missing"]
    require(
        "PCX-MOD-012" in rule_ids(semantic_findings(unresolved_source_chemistry)),
        "a structure model must not infer its source chemical representation from array position",
    )

    abstract_unscoped_periodic_bond = copy.deepcopy(examples["complete_refined_structure.json"])
    abstract_unscoped_periodic_bond["source_report"]["polymer_crystal_features"][0]["periodic_bonds"] = [{
        "bond_id": "bond_abstract_periodic",
        "global_id": "urn:polycryst:bond:test:abstract-periodic",
        "atom_1": "repeat_left",
        "atom_2": "repeat_right",
        "cell_translation": [0, 0, 1],
        "claim": claim("claim_abstract_periodic", "evidence_atoms_complete"),
        "reported_text": "chain continues to the next repeat",
    }]
    require(not schema_findings(abstract_unscoped_periodic_bond, schema), "an abstract polymer-feature periodic bond must remain representable")
    require(
        "PCX-MOD-009" not in rule_ids(semantic_findings(abstract_unscoped_periodic_bond)),
        "an abstract polymer-feature periodic bond without one model context must not receive a false fatal endpoint check",
    )

    duplicate_local_across_types = copy.deepcopy(examples["minimum_indexed_record.json"])
    duplicate_local_across_types["primary_document"]["source_artifact"]["artifact_id"] = "polymer_x"
    for evidence in duplicate_local_across_types["source_report"]["evidence_spans"]:
        evidence["source_artifact_id"] = "polymer_x"
    require(
        "PCX-ID-001" in rule_ids(semantic_findings(duplicate_local_across_types)),
        "a local ID reused by different entity types must trigger PCX-ID-001",
    )

    duplicate_global = copy.deepcopy(examples["minimum_indexed_record.json"])
    duplicate_global["primary_document"]["source_artifact"]["global_id"] = duplicate_global["source_report"]["polymer_entities"][0]["global_id"]
    require("PCX-ID-003" in rule_ids(semantic_findings(duplicate_global)), "duplicate global IDs must trigger PCX-ID-003")

    duplicate_atom_global = copy.deepcopy(examples["complete_refined_structure.json"])
    atom_sites = duplicate_atom_global["source_report"]["structure_models"][0]["atom_sites"]
    atom_sites[1]["global_id"] = atom_sites[0]["global_id"]
    require(
        "PCX-ID-003" in rule_ids(semantic_findings(duplicate_atom_global)),
        "global IDs on atom sites must participate in package-wide uniqueness checking",
    )

    phase_result_id_collision = copy.deepcopy(examples["complete_refined_structure.json"])
    phase_result_id_collision["source_report"]["refinements"][0]["phase_specific_results"] = [{
        "phase_result_id": "model_pe_refined",
        "global_id": "urn:polycryst:phase-result:test:collision",
        "phase_state_id": "state_pe_form_i",
        "notes": reported_group("claim_phase_result_note", "phase-specific result", "evidence_refinement_complete"),
    }]
    require(not schema_findings(phase_result_id_collision, schema), "phase-specific refinement results must be structurally representable")
    require(
        "PCX-ID-001" in rule_ids(semantic_findings(phase_result_id_collision)),
        "phase_result_id must participate in package-wide local-ID uniqueness checking",
    )

    wrong_reference_type = copy.deepcopy(examples["minimum_indexed_record.json"])
    wrong_reference_type["source_report"]["phase_states"][0]["phase_id"] = "polymer_x"
    require("PCX-ID-002" in rule_ids(semantic_findings(wrong_reference_type)), "wrong-type references must trigger PCX-ID-002")

    bad_related_phase = copy.deepcopy(examples["minimum_indexed_record.json"])
    bad_related_phase["source_report"]["phases"][0]["related_phase_ids"] = ["sample_fiber"]
    require("PCX-ID-002" in rule_ids(semantic_findings(bad_related_phase)), "related_phase_ids must resolve specifically to phases")

    mismatched_entity_global = copy.deepcopy(external_registry_input)
    reference = mismatched_entity_global["normalization_layer"]["normalization_events"][0]["inputs"][0]
    reference.clear()
    reference.update({
        "reference_type": "entity",
        "local_id": "polymer_pe_name_only",
        "global_id": "urn:polycryst:source-polymer:test:not-the-resolved-object",
    })
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(mismatched_entity_global)),
        "an input reference global_id must match the object resolved by its local_id",
    )

    wrong_review_target_type = copy.deepcopy(csp_ready)
    wrong_review_target_type["review_events"][-1]["targets"][0]["local_id"] = "cell_pe_orthorhombic"
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(wrong_review_target_type)),
        "review targets must resolve to the type declared by target_type",
    )

    wrong_atom_review_target = copy.deepcopy(examples["complete_refined_structure.json"])
    wrong_atom_review_target["review_events"].append({
        "review_event_id": "review_wrong_atom_target",
        "global_id": "urn:polycryst:review-event:test:wrong-atom-target",
        "risk_category": "critical_crystallographic_field",
        "risk_level": "critical",
        "targets": [{"target_type": "atom_site", "local_id": "bond_c1_c2"}],
        "decision": "verified",
        "rationale": "Deliberately wrong target type for regression testing.",
        "reviewer": "Test reviewer",
        "reviewed_at": "2026-09-03T00:00:00Z",
    })
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(wrong_atom_review_target)),
        "newly typed atom-site review targets must not resolve to a bond merely because that ID exists",
    )
    wrong_bond_subtype_target = copy.deepcopy(examples["complete_refined_structure.json"])
    wrong_bond_subtype_target["review_events"].append({
        "review_event_id": "review_wrong_bond_subtype",
        "global_id": "urn:polycryst:review-event:test:wrong-bond-subtype",
        "risk_category": "periodic_connectivity",
        "risk_level": "critical",
        "targets": [{"target_type": "bond", "local_id": "bond_periodic_c2_c1"}],
        "decision": "verified",
        "rationale": "Deliberately treats a periodic bond as an ordinary bond.",
        "reviewer": "Test reviewer",
        "reviewed_at": "2026-09-03T00:00:00Z",
    })
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(wrong_bond_subtype_target)),
        "ordinary-bond and periodic-bond review targets must remain distinct despite sharing bond_id syntax",
    )

    generated_evidence_source = copy.deepcopy(examples["minimum_indexed_record.json"])
    generated_evidence_source["primary_document"]["source_artifact"]["origin"] = "extractor_generated"
    require(
        "PCX-EVD-002" in rule_ids(semantic_findings(generated_evidence_source)),
        "source_artifact_id must not resolve to an extractor-generated derivative",
    )

    restricted_source = copy.deepcopy(examples["minimum_indexed_record.json"])
    restricted_source["primary_document"]["source_artifact"]["availability"] = "restricted"
    require(not schema_findings(restricted_source, schema), "a restricted source artifact must remain schema-valid")
    require(
        "PCX-EVD-002" not in rule_ids(semantic_findings(restricted_source)),
        "a source-provided restricted artifact must remain a valid evidence source",
    )
    require(
        minimum_scope_c(restricted_source)["status"] == "met",
        "distribution restrictions must not invalidate evidence that was reviewed from the source artifact",
    )

    unavailable_source = copy.deepcopy(examples["minimum_indexed_record.json"])
    unavailable_source["primary_document"]["source_artifact"]["availability"] = "unavailable"
    unavailable_source["primary_document"]["source_artifact"]["missing_reason"] = "unavailable"
    require(not schema_findings(unavailable_source, schema), "an unavailable source artifact state must remain representable")
    require(
        "PCX-EVD-002" in rule_ids(semantic_findings(unavailable_source)),
        "an unavailable artifact cannot substantiate evidence even when its identifier resolves",
    )
    require(
        minimum_scope_c(unavailable_source)["status"] != "met",
        "unavailable source evidence must not satisfy minimum scope C",
    )

    unowned_source_attachment = copy.deepcopy(examples["complete_refined_structure.json"])
    unowned_source_attachment["source_report"]["artifacts"][0].pop("source_document_or_resource_id", None)
    require(
        "PCX-SRC-001" in rule_ids(semantic_findings(unowned_source_attachment)),
        "a source-provided attachment inside source_report must identify its source document or resource",
    )

    wrong_attachment_owner = copy.deepcopy(examples["complete_refined_structure.json"])
    wrong_attachment_owner["source_report"]["artifacts"][0]["source_document_or_resource_id"] = "polymer_pe_reported"
    wrong_owner_rules = rule_ids(semantic_findings(wrong_attachment_owner))
    require(
        {"PCX-ID-002", "PCX-SRC-001"} <= wrong_owner_rules,
        "an attachment owner of the wrong entity type must fail typed-reference and source-scope checks",
    )

    wrong_derivative_parent = copy.deepcopy(examples["digitized_from_figure.json"])
    wrong_derivative_parent["source_report"]["artifacts"][0]["derived_from_artifact_ids"] = ["polymer_z"]
    require(
        "PCX-ID-002" in rule_ids(semantic_findings(wrong_derivative_parent)),
        "derived_from_artifact_ids must resolve specifically to artifacts",
    )

    missing_identity = copy.deepcopy(examples["minimum_indexed_record.json"])
    polymer = missing_identity["source_report"]["polymer_entities"][0]
    missing_identity["source_report"]["polymer_entities"][0] = {
        "polymer_id": polymer["polymer_id"],
        "global_id": polymer["global_id"],
        "identity_missing": {"status": "missing", "reason": "not_reported"},
    }
    missing_identity["source_report"]["coverage"]["polymer_identity"]["source_availability"] = "not_reported"
    require(not schema_findings(missing_identity, schema), "identity_missing plus not_reported coverage must be schema-valid")
    require(not semantic_findings(missing_identity), "identity_missing plus not_reported coverage must not be contradictory")

    illegible_identity = copy.deepcopy(missing_identity)
    illegible_identity["source_report"]["polymer_entities"][0]["identity_missing"]["reason"] = "illegible"
    illegible_identity["source_report"]["coverage"]["polymer_identity"]["source_availability"] = "illegible"
    require(not semantic_findings(illegible_identity), "matching illegible identity and coverage states must be accepted")

    empty_metric = copy.deepcopy(examples["minimum_indexed_record.json"])
    cell = empty_metric["source_report"]["unit_cells"][0]
    for field in ("length_a", "length_b", "length_c", "angle_alpha", "angle_beta", "angle_gamma"):
        cell.pop(field, None)
    cell["reported_completeness"] = "partial"
    cell["status_basis_claim_ids"] = ["claim_polymer_name"]
    empty_metric["source_report"]["indexing_results"] = []
    empty_metric["source_report"]["coverage"]["indexing"] = {
        "source_availability": "not_reported", "extraction_progress": "reviewed_complete"
    }
    require(not schema_findings(empty_metric, schema), "accepted but empty partial cell edge case must be schema-valid")
    require(
        minimum_scope_c(empty_metric)["status"] == "conditionally_met",
        "an accepted cell with no reconstructible metric must not pass through all([])",
    )

    one_good_path = copy.deepcopy(examples["minimum_indexed_record.json"])
    one_good_path["source_report"]["indexing_results"][0]["candidates"][0]["author_disposition"] = "candidate"
    require(
        minimum_scope_c(one_good_path)["status"] == "met",
        "one valid accepted-cell path must suffice even when a separate indexing path fails",
    )

    candidate_only_selection = copy.deepcopy(one_good_path)
    candidate_only_selection["source_report"]["unit_cells"][0]["author_disposition"] = "candidate"
    require(
        minimum_scope_c(candidate_only_selection)["status"] == "conditionally_met",
        "an accepted_solution label with only candidate disposition must not meet scope C",
    )

    unreviewed_gate = copy.deepcopy(examples["minimum_indexed_record.json"])
    unreviewed_gate["source_report"]["unit_cells"][0]["angle_gamma"]["claim"]["review"]["status"] = "machine_checked"
    require(
        minimum_scope_c(unreviewed_gate)["status"] == "conditionally_met",
        "one unreviewed reconstruction-critical metric must prevent scope C from being met",
    )

    unreviewed_evidence_span = copy.deepcopy(examples["minimum_indexed_record.json"])
    unreviewed_evidence_span["source_report"]["evidence_spans"][0]["review"]["status"] = "machine_checked"
    require(
        minimum_scope_c(unreviewed_evidence_span)["status"] == "conditionally_met",
        "human-reviewed claims must not qualify when their source evidence span itself is unreviewed",
    )

    visual_chemistry = copy.deepcopy(csp_ready)
    representation = visual_chemistry["source_report"]["polymer_entities"][0]["source_chemical_representations"][0]
    representation["representation_type"] = "structure_figure"
    representation.pop("connection_atom_labels", None)
    require(
        csp_status(visual_chemistry, "csp_energy_search_ready", "state_pe_form_i")["status"] == "not_ready",
        "a chemical structure figure alone must never make polymer CSP ready",
    )

    missing_source_identity_for_csp = copy.deepcopy(csp_ready)
    csp_polymer = missing_source_identity_for_csp["source_report"]["polymer_entities"][0]
    csp_polymer.pop("reported_names", None)
    csp_polymer["identity_missing"] = {"status": "missing", "reason": "ambiguous_in_source"}
    require(
        csp_status(missing_source_identity_for_csp, "csp_source_input_complete", "state_pe_form_i")["status"] == "not_ready",
        "a machine-readable representation must not conceal an explicitly missing source polymer identity",
    )

    missing_periodic_connections = copy.deepcopy(csp_ready)
    del missing_periodic_connections["source_report"]["polymer_entities"][0]["source_chemical_representations"][0]["connection_atom_labels"]
    require(
        csp_status(missing_periodic_connections, "csp_energy_search_ready", "state_pe_form_i")["status"] == "not_ready",
        "machine-readable chemistry without periodic connection sites must not be CSP-ready",
    )

    missing_setting = copy.deepcopy(csp_ready)
    del missing_setting["source_report"]["unit_cells"][0]["reported_setting"]
    require(
        csp_status(missing_setting, "csp_energy_search_ready", "state_pe_form_i")["status"] == "not_ready",
        "missing setting alignment must prevent energy-search readiness",
    )

    nonpositive_chain_repeat = copy.deepcopy(csp_ready)
    nonpositive_chain_repeat["source_report"]["polymer_crystal_features"][0]["fiber_repeat"]["value"] = 0
    require(
        csp_status(nonpositive_chain_repeat, "csp_energy_search_ready", "state_pe_form_i")["status"] == "not_ready",
        "a non-positive fiber repeat must not satisfy chain periodicity",
    )

    split_states = copy.deepcopy(csp_ready)
    second_state = copy.deepcopy(split_states["source_report"]["phase_states"][0])
    second_state["phase_state_id"] = "state_pe_form_i_second"
    second_state["global_id"] = "urn:polycryst:phase-state:test:pe-form-i-second"
    split_states["source_report"]["phase_states"].append(second_state)
    split_states["source_report"]["polymer_crystal_features"][0]["phase_state_id"] = "state_pe_form_i_second"
    require(
        csp_status(split_states, "csp_energy_search_ready", "state_pe_form_i")["status"] == "not_ready",
        "cell, symmetry and chain inputs from different phase states must not be merged",
    )

    unreviewed_dataset = copy.deepcopy(csp_ready)
    unreviewed_dataset["review_events"] = [
        event for event in unreviewed_dataset["review_events"]
        if event.get("review_event_id") != "review_dataset_ready"
    ]
    require(
        csp_status(unreviewed_dataset, "csp_diffraction_guided_ready", "state_pe_form_i")["status"] != "ready",
        "an unreviewed target diffraction dataset must not be marked ready",
    )

    no_dataset_coordinate_context = copy.deepcopy(csp_ready)
    no_dataset_coordinate_context["source_report"]["datasets"][0]["dataset_type"] = "reflection_table"
    del no_dataset_coordinate_context["source_report"]["datasets"][0]["position_axis"]
    require(
        not schema_findings(no_dataset_coordinate_context, schema),
        "an artifact reflection table with unrecorded coordinate context remains representable",
    )
    require(
        csp_status(no_dataset_coordinate_context, "csp_diffraction_guided_ready", "state_pe_form_i")["status"] == "not_ready",
        "an opaque artifact dataset without a recorded coordinate system must not be diffraction-guided ready",
    )

    later_reviewed_dataset = copy.deepcopy(csp_ready)
    first_dataset = copy.deepcopy(later_reviewed_dataset["source_report"]["datasets"][0])
    first_dataset["dataset_id"] = "dataset_unreviewed_first"
    first_dataset["global_id"] = "urn:polycryst:dataset:test:unreviewed-first"
    later_reviewed_dataset["source_report"]["datasets"].insert(0, first_dataset)
    require(
        csp_status(later_reviewed_dataset, "csp_diffraction_guided_ready", "state_pe_form_i")["status"] == "ready",
        "an earlier unreviewed dataset must not hide a later fully reviewed qualifying dataset",
    )

    later_reviewed_symmetry = copy.deepcopy(csp_ready)
    first_symmetry = copy.deepcopy(later_reviewed_symmetry["source_report"]["symmetry_assignments"][0])
    first_symmetry["symmetry_id"] = "symmetry_unreviewed_first"
    first_symmetry["global_id"] = "urn:polycryst:symmetry:test:unreviewed-first"
    first_symmetry["assignment_status"] = "candidate_only"
    first_symmetry["candidate_space_groups"] = [first_symmetry.pop("accepted_space_group")]
    first_symmetry_claim = first_symmetry["candidate_space_groups"][0]["name_hm"]["claim"]
    first_symmetry_claim["claim_id"] = "claim_symmetry_unreviewed_first"
    first_symmetry_claim["global_id"] = "urn:polycryst:claim:test:symmetry-unreviewed-first"
    first_symmetry_claim["review"]["status"] = "machine_checked"
    first_symmetry["status_basis_claim_ids"] = ["claim_symmetry_unreviewed_first"]
    later_reviewed_symmetry["source_report"]["symmetry_assignments"].insert(0, first_symmetry)
    require(
        csp_status(later_reviewed_symmetry, "csp_energy_search_ready", "state_pe_form_i")["status"] == "ready",
        "an earlier unreviewed symmetry assignment must not hide a later reviewed accepted assignment",
    )

    wrong_state_dataset = copy.deepcopy(csp_ready)
    second_state = copy.deepcopy(wrong_state_dataset["source_report"]["phase_states"][0])
    second_state["phase_state_id"] = "state_dataset_other"
    second_state["global_id"] = "urn:polycryst:phase-state:test:dataset-other"
    wrong_state_dataset["source_report"]["phase_states"].append(second_state)
    wrong_state_dataset["source_report"]["datasets"][0]["phase_state_ids"] = ["state_dataset_other"]
    require(
        csp_status(wrong_state_dataset, "csp_diffraction_guided_ready", "state_pe_form_i")["status"] == "not_ready",
        "a diffraction dataset for another phase_state must not satisfy the target state",
    )
    require(
        "PCX-PHS-006" in rule_ids(semantic_findings(wrong_state_dataset)),
        "a dataset and linked experiment/refinement must not silently use incompatible phase states",
    )

    wrong_phase_specific_output = copy.deepcopy(examples["complete_refined_structure.json"])
    second_state = copy.deepcopy(wrong_phase_specific_output["source_report"]["phase_states"][0])
    second_state["phase_state_id"] = "state_phase_result_other"
    second_state["global_id"] = "urn:polycryst:phase-state:test:phase-result-other"
    wrong_phase_specific_output["source_report"]["phase_states"].append(second_state)
    refinement = wrong_phase_specific_output["source_report"]["refinements"][0]
    refinement["phase_state_ids"].append("state_phase_result_other")
    refinement["phase_specific_results"] = [{
        "phase_result_id": "phase_result_wrong_model_state",
        "global_id": "urn:polycryst:phase-result:test:wrong-model-state",
        "phase_state_id": "state_phase_result_other",
        "output_model_ids": ["model_pe_refined"],
    }]
    require(not schema_findings(wrong_phase_specific_output, schema), "phase compatibility across linked processes is semantic")
    require(
        "PCX-PHS-006" in rule_ids(semantic_findings(wrong_phase_specific_output)),
        "a phase-specific refinement output model must match that result's exact phase_state",
    )

    print(f"PASS: {len(example_names)} positive examples and extended fidelity/readiness regression cases")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
