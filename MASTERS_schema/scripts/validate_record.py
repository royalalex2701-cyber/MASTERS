#!/usr/bin/env python3
"""Validate PolyCryst records without modifying source-reported content."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = PROJECT_DIR / "dist" / "polycryst-literature-record-1.0.0.schema.json"
SEMANTIC_RULES_PATH = PROJECT_DIR / "rules" / "semantic_validation_rules_v1.json"
READINESS_PROFILES_PATH = PROJECT_DIR / "rules" / "readiness_profiles_v1.json"
MINIMUM_C_PROFILE_PATH = PROJECT_DIR / "rules" / "release_profile_minimum_c_v1.json"
RISK_PROFILE_PATH = PROJECT_DIR / "rules" / "risk_review_profile_v1.json"


def _load_semantic_rules() -> dict[str, dict[str, Any]]:
    rule_set = json.loads(SEMANTIC_RULES_PATH.read_text(encoding="utf-8"))
    return {rule["rule_id"]: rule for rule in rule_set.get("rules", [])}


SEMANTIC_RULES = _load_semantic_rules()


def _load_installed_profiles() -> dict[str, dict[str, Any]]:
    profile_set = json.loads(READINESS_PROFILES_PATH.read_text(encoding="utf-8"))
    common_required_fields = profile_set.get("required_assessment_output", [])
    profiles = []
    for raw_profile in profile_set.get("profiles", []):
        profile = dict(raw_profile)
        assessment_output = dict(profile.get("assessment_output", {}))
        profile_required_fields = assessment_output.get("required_fields", [])
        assessment_output["required_fields"] = list(dict.fromkeys([
            *common_required_fields,
            *profile_required_fields,
        ]))
        profile["assessment_output"] = assessment_output
        profiles.append(profile)
    profiles.extend([
        json.loads(MINIMUM_C_PROFILE_PATH.read_text(encoding="utf-8")),
        json.loads(RISK_PROFILE_PATH.read_text(encoding="utf-8")),
    ])
    return {
        profile["profile_id"]: profile
        for profile in profiles if isinstance(profile.get("profile_id"), str)
    }


INSTALLED_PROFILES = _load_installed_profiles()
REFINEMENT_PROFILE = INSTALLED_PROFILES["urn:polycryst:profile:refinement-reproducibility:1.0.0"]
REFINEMENT_PROFILE_ITEM_CODES = [
    item["code"]
    for dimension in REFINEMENT_PROFILE.get("check_dimensions", [])
    for item in dimension.get("items", [])
]
REFINEMENT_PROFILE_RULE_IDS = {
    rule_id
    for dimension in REFINEMENT_PROFILE.get("check_dimensions", [])
    for item in dimension.get("items", [])
    for rule_id in item.get("rule_ids", [])
}

PRIMARY_ID_PRIORITY = [
    "record_id", "document_id",
    "digitization_id", "evidence_span_id", "claim_id",
    "representation_id", "component_id", "step_id",
    "solution_id", "refinement_id", "phase_result_id", "computation_id",
    "indexing_id", "candidate_id", "dataset_id", "datum_id",
    "model_id", "atom_site_id", "parameter_id", "disorder_id",
    "bond_id",
    "unit_cell_id", "symmetry_id", "feature_set_id", "density_id", "morphology_id", "extension_id",
    "phase_state_id", "phase_id", "experiment_id", "observation_id",
    "sample_id", "polymer_id",
    "artifact_id", "resource_id", "agent_id",
    "link_id", "reference_model_id",
    "normalization_id", "output_id", "derivation_id", "relationship_id",
    "conflict_id", "review_event_id", "report_id", "finding_id", "assessment_id",
    "item_id"
]

REFERENCE_TYPES = {
    "polymer_id": "polymer_id", "polymer_ids": "polymer_id",
    "sample_id": "sample_id", "sample_ids": "sample_id",
    "phase_id": "phase_id", "phase_ids": "phase_id", "related_phase_ids": "phase_id",
    "phase_state_id": "phase_state_id", "phase_state_ids": "phase_state_id",
    "primary_phase_state_id": "phase_state_id",
    "experiment_id": "experiment_id", "experiment_ids": "experiment_id",
    "dataset_id": "dataset_id", "dataset_ids": "dataset_id",
    "input_dataset_ids": "dataset_id",
    "unit_cell_id": "unit_cell_id", "unit_cell_ids": "unit_cell_id",
    "selected_candidate_id": "candidate_id",
    "symmetry_id": "symmetry_id", "symmetry_ids": "symmetry_id",
    "model_id": "model_id", "model_ids": "model_id",
    "input_model_ids": "model_id", "output_model_ids": "model_id",
    "selected_model_id": "model_id", "structure_model_id": "model_id",
    "artifact_id": "artifact_id", "artifact_ids": "artifact_id",
    "output_artifact_ids": "artifact_id", "provenance_sidecar_artifact_id": "artifact_id",
    "derived_from_artifact_ids": "artifact_id",
    "source_artifact_id": "artifact_id",
    "evidence_span_id": "evidence_span_id", "evidence_span_ids": "evidence_span_id",
    "related_evidence_span_ids": "evidence_span_id",
    "extractor_agent_ids": "agent_id",
    "claim_id": "claim_id", "claim_ids": "claim_id", "input_claim_ids": "claim_id",
    "status_basis_claim_ids": "claim_id", "claim_level_basis_claim_ids": "claim_id",
    "replaces_claim_ids": "claim_id", "preferred_claim_id": "claim_id",
    "related_claim_ids": "claim_id", "basis_claim_ids": "claim_id",
    "normalization_ids": "normalization_id", "derivation_ids": "derivation_id",
    "disorder_model_ids": "disorder_id", "digitization_ids": "digitization_id",
    "source_chemical_representation_ids": "representation_id",
    "source_polymer_id": "polymer_id", "canonical_entity_link_id": "link_id"
}

ENTITY_TYPE_TO_ID_TYPE = {
    "record": "record_id",
    "primary_document": "document_id",
    "document": "document_id",
    "associated_resource": "resource_id",
    "artifact": "artifact_id",
    "extraction_agent": "agent_id",
    "evidence_span": "evidence_span_id",
    "claim": "claim_id",
    "source_polymer_entity": "polymer_id",
    "polymer_entity": "polymer_id",
    "polymer": "polymer_id",
    "source_sample": "sample_id",
    "sample": "sample_id",
    "source_phase": "phase_id",
    "phase": "phase_id",
    "phase_state": "phase_state_id",
    "crystal_component": "component_id",
    "diffraction_experiment": "experiment_id",
    "supporting_observation": "observation_id",
    "dataset": "dataset_id",
    "indexing_result": "indexing_id",
    "indexing_candidate": "candidate_id",
    "candidate_label": "candidate_id",
    "unit_cell": "unit_cell_id",
    "symmetry": "symmetry_id",
    "symmetry_assignment": "symmetry_id",
    "polymer_crystal_features": "feature_set_id",
    "density_observation": "density_id",
    "morphology_observation": "morphology_id",
    "advanced_structure_extension": "extension_id",
    "structure_model": "model_id",
    "atom_site": "atom_site_id",
    "bond": "bond_id",
    "periodic_bond": "bond_id",
    "structure_solution": "solution_id",
    "phase_refinement_result": "phase_result_id",
    "refinement": "refinement_id",
    "source_reported_computation": "computation_id",
    "figure_digitization": "digitization_id",
    "canonical_entity_link": "link_id",
    "project_reference_chemical_model": "reference_model_id",
    "normalization": "normalization_id",
    "derivation": "derivation_id",
    "relationship": "relationship_id",
    "conflict_set": "conflict_id",
    "conflict_selection": "conflict_id",
    "review_event": "review_event_id",
    "validation_report": "report_id",
    "validation_assessment": "assessment_id",
}

REVIEW_TARGET_TO_ID_TYPE = {
    "document": "document_id",
    "artifact": "artifact_id",
    "claim": "claim_id",
    "evidence_span": "evidence_span_id",
    "polymer_entity": "polymer_id",
    "sample": "sample_id",
    "phase": "phase_id",
    "phase_state": "phase_state_id",
    "crystal_component": "component_id",
    "diffraction_experiment": "experiment_id",
    "supporting_observation": "observation_id",
    "dataset": "dataset_id",
    "indexing_result": "indexing_id",
    "indexing_candidate": "candidate_id",
    "unit_cell": "unit_cell_id",
    "symmetry_assignment": "symmetry_id",
    "polymer_crystal_features": "feature_set_id",
    "density_observation": "density_id",
    "morphology_observation": "morphology_id",
    "structure_model": "model_id",
    "atom_site": "atom_site_id",
    "bond": "bond_id",
    "periodic_bond": "bond_id",
    "structure_solution": "solution_id",
    "phase_refinement_result": "phase_result_id",
    "refinement": "refinement_id",
    "source_reported_computation": "computation_id",
    "figure_digitization": "digitization_id",
    "advanced_structure_extension": "extension_id",
    "canonical_entity_link": "link_id",
    "project_reference_chemical_model": "reference_model_id",
    "normalization": "normalization_id",
    "derivation": "derivation_id",
    "conflict_set": "conflict_id",
    # A conflict selection is an identified child of its conflict set and uses the
    # owning conflict_id as the review target local_id.
    "conflict_selection": "conflict_id",
    "candidate_label": "candidate_id",
    "relationship": "relationship_id",
    "validation_assessment": "assessment_id",
}

SUBTYPED_ENTITY_TYPES = {"crystal_component", "bond", "periodic_bond", "indexing_candidate", "candidate_label"}


def pointer(parts: Iterable[Any]) -> str:
    escaped = [str(part).replace("~", "~0").replace("/", "~1") for part in parts]
    return "/" + "/".join(escaped)


def walk(node: Any, path: tuple[Any, ...] = ()):
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from walk(value, path + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, path + (index,))


def primary_id_key(obj: dict[str, Any]) -> str | None:
    for key in PRIMARY_ID_PRIORITY:
        if key in obj and isinstance(obj[key], str):
            return key
    return None


def finding(rule_id: str, severity: str, path: tuple[Any, ...], message: str, message_zh: str) -> dict[str, Any]:
    rule = SEMANTIC_RULES.get(rule_id)
    if rule is None:
        raise ValueError(f"Validator emitted undefined semantic rule ID: {rule_id}")
    expected_severity = rule.get("severity")
    if severity != expected_severity:
        raise ValueError(
            f"Validator severity {severity!r} for {rule_id} does not match rule-set severity "
            f"{expected_severity!r}."
        )
    return {
        "rule_id": rule_id,
        "severity": severity,
        "json_pointer": pointer(path),
        "message": message,
        "message_zh": message_zh
    }


def schema_findings(record: dict[str, Any], schema: dict[str, Any]) -> list[dict[str, Any]]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    results = []
    for error in sorted(validator.iter_errors(record), key=lambda item: list(item.absolute_path)):
        results.append({
            "rule_id": "JSON-SCHEMA",
            "severity": "fatal",
            "json_pointer": pointer(error.absolute_path),
            "message": error.message,
            "message_zh": "记录不符合JSON Schema结构约束。"
        })
    return results


def semantic_findings(
    record: dict[str, Any], *, check_embedded_assessments: bool = True
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    definitions: dict[str, dict[str, list[tuple[str, tuple[Any, ...]]]]] = defaultdict(lambda: defaultdict(list))
    definition_objects: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    local_ids: dict[str, list[tuple[str, tuple[Any, ...]]]] = defaultdict(list)
    global_ids: dict[str, list[tuple[str, tuple[Any, ...]]]] = defaultdict(list)
    subtyped_local_ids: dict[str, set[str]] = defaultdict(set)

    for path, node in walk(record):
        if not isinstance(node, dict):
            continue
        key = primary_id_key(node)
        if key:
            definitions[key][node[key]].append((key, path + (key,)))
            definition_objects[key][node[key]].append(node)
            local_ids[node[key]].append((key, path + (key,)))
            collection_name = path[-2] if len(path) >= 2 and isinstance(path[-2], str) else None
            if key == "component_id" and collection_name == "crystal_components":
                subtyped_local_ids["crystal_component"].add(node[key])
            elif key == "bond_id" and collection_name == "bonds":
                subtyped_local_ids["bond"].add(node[key])
            elif key == "bond_id" and collection_name == "periodic_bonds":
                subtyped_local_ids["periodic_bond"].add(node[key])
            elif key == "candidate_id" and collection_name == "candidates" and "indexing_results" in path:
                subtyped_local_ids["indexing_candidate"].add(node[key])
            elif key == "candidate_id" and collection_name == "candidates" and "structure_solutions" in path:
                subtyped_local_ids["candidate_label"].add(node[key])
            elif key == "candidate_id" and collection_name == "candidate_labels":
                subtyped_local_ids["candidate_label"].add(node[key])
        global_id = node.get("global_id")
        if key and isinstance(global_id, str):
            global_ids[global_id].append((key or "unknown", path + ("global_id",)))
        revision_global_id = node.get("revision_global_id")
        if isinstance(revision_global_id, str):
            global_ids[revision_global_id].append(("record_revision", path + ("revision_global_id",)))

    for local_id, occurrences in local_ids.items():
        if len(occurrences) > 1:
            id_types = ", ".join(sorted({item[0] for item in occurrences}))
            findings.append(finding(
                "PCX-ID-001", "fatal", occurrences[1][1],
                f"Local ID {local_id!r} is reused in the document package ({id_types}).",
                f"局部ID {local_id!r} 在同一文献包中被重复使用（{id_types}）。"
            ))
    for global_id, occurrences in global_ids.items():
        if len(occurrences) > 1:
            findings.append(finding(
                "PCX-ID-003", "fatal", occurrences[1][1],
                f"Duplicate global ID {global_id!r}.",
                f"全局ID {global_id!r} 被多个对象重复使用。"
            ))

    for path, node in walk(record):
        if not isinstance(node, dict):
            continue
        own_key = primary_id_key(node)
        for key, expected_type in REFERENCE_TYPES.items():
            if key not in node or key == own_key:
                continue
            values = node[key] if isinstance(node[key], list) else [node[key]]
            for index, value in enumerate(values):
                if not isinstance(value, str):
                    continue
                target_path = path + (key,) + ((index,) if isinstance(node[key], list) else ())
                if value not in definitions.get(expected_type, {}):
                    findings.append(finding(
                        "PCX-ID-002", "fatal", target_path,
                        f"Reference {value!r} does not resolve to an object of type {expected_type}.",
                        f"引用 {value!r} 无法解析为 {expected_type} 类型的对象。"
                    ))

        if "entity_type" in node and "local_id" in node and isinstance(node.get("local_id"), str):
            local_id = node["local_id"]
            entity_type = node.get("entity_type")
            expected = ENTITY_TYPE_TO_ID_TYPE.get(entity_type)
            resolved = (
                local_id in subtyped_local_ids[entity_type]
                if entity_type in SUBTYPED_ENTITY_TYPES
                else local_id in definitions.get(expected, {})
                if expected
                else local_id in local_ids
            )
            if not resolved:
                findings.append(finding(
                    "PCX-ID-002", "fatal", path + ("local_id",),
                    f"Entity reference {local_id!r} does not resolve as {expected or node.get('entity_type')!r}.",
                    f"实体引用 {local_id!r} 无法解析为 {expected or node.get('entity_type')!r}。"
                ))
            elif expected and isinstance(node.get("global_id"), str):
                targets = definition_objects[expected][local_id]
                if not any(target.get("global_id") == node["global_id"] for target in targets):
                    findings.append(finding(
                        "PCX-ID-002", "fatal", path + ("global_id",),
                        "The entity reference global_id does not match its resolved local object.",
                        "实体引用的global_id与局部ID解析到的对象不一致。"
                    ))
        if "reference_type" in node and "local_id" in node and isinstance(node.get("local_id"), str):
            input_type_map = {
                "claim": "claim_id",
                "normalization": "normalization_id",
                "derivation": "derivation_id",
                "artifact": "artifact_id"
            }
            expected = input_type_map.get(node.get("reference_type"))
            if node.get("reference_type") == "entity":
                resolved = node["local_id"] in local_ids
            elif node.get("reference_type") == "external_registry_entity":
                resolved = True
            else:
                resolved = bool(expected and node["local_id"] in definitions.get(expected, {}))
            if not resolved:
                findings.append(finding(
                    "PCX-ID-002", "fatal", path + ("local_id",),
                    f"Input reference {node['local_id']!r} does not resolve as {expected or node.get('reference_type')}.",
                    f"输入引用 {node['local_id']!r} 无法解析为 {expected or node.get('reference_type')}。"
                ))
            elif isinstance(node.get("global_id"), str) and node.get("reference_type") != "external_registry_entity":
                if node.get("reference_type") == "entity":
                    targets = [
                        target
                        for objects_by_id in definition_objects.values()
                        for target in objects_by_id.get(node["local_id"], [])
                    ]
                else:
                    targets = definition_objects.get(expected, {}).get(node["local_id"], []) if expected else []
                if not any(target.get("global_id") == node["global_id"] for target in targets):
                    findings.append(finding(
                        "PCX-ID-002", "fatal", path + ("global_id",),
                        "The input reference global_id does not match its resolved local object.",
                        "输入引用的global_id与局部ID解析到的对象不一致。"
                    ))
        if "target_type" in node and "local_id" in node and isinstance(node.get("local_id"), str):
            target_type = node.get("target_type")
            expected = REVIEW_TARGET_TO_ID_TYPE.get(target_type)
            resolved = (
                node["local_id"] in subtyped_local_ids[target_type]
                if target_type in SUBTYPED_ENTITY_TYPES
                else node["local_id"] in definitions.get(expected, {})
                if expected
                else node["local_id"] in local_ids
            )
            if not resolved:
                findings.append(finding(
                    "PCX-ID-002", "fatal", path + ("local_id",),
                    f"Review target {node['local_id']!r} does not resolve as {expected or node.get('target_type')}.",
                    f"审核目标 {node['local_id']!r} 无法解析为 {expected or node.get('target_type')}。"
                ))

    source = record.get("source_report", {})
    evidence_ids = set(definitions.get("evidence_span_id", {}))
    evidence_by_id = {
        evidence.get("evidence_span_id"): evidence
        for evidence in source.get("evidence_spans", [])
        if isinstance(evidence, dict) and isinstance(evidence.get("evidence_span_id"), str)
    }
    artifact_by_id = {
        artifact_id: objects[0]
        for artifact_id, objects in definition_objects.get("artifact_id", {}).items()
        if objects
    }
    primary_document = record.get("primary_document", {})
    primary_document_id = primary_document.get("document_id")
    resources_by_id = {
        resource.get("resource_id"): resource
        for resource in record.get("associated_resources", [])
        if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str)
    }
    valid_source_artifact_ids: set[str] = set()
    primary_artifact = primary_document.get("source_artifact")
    if (
        isinstance(primary_artifact, dict)
        and primary_artifact.get("origin") == "source_provided"
        and primary_artifact.get("role") == "primary_document"
    ):
        valid_source_artifact_ids.add(primary_artifact.get("artifact_id"))
    for resource in resources_by_id.values():
        artifact = resource.get("artifact", {})
        expected_role = {
            "supplement_to": "supplementary_document",
            "correction_to": "correction_document",
        }.get(resource.get("relation"))
        if (
            expected_role
            and artifact.get("origin") == "source_provided"
            and artifact.get("role") == expected_role
        ):
            valid_source_artifact_ids.add(artifact.get("artifact_id"))

    for index, artifact in enumerate(source.get("artifacts", [])):
        if artifact.get("origin") != "source_provided":
            continue
        owner_id = artifact.get("source_document_or_resource_id")
        owner_is_primary = isinstance(owner_id, str) and owner_id == primary_document_id
        owner_resource = resources_by_id.get(owner_id)
        owner_is_allowed_resource = bool(
            owner_resource and owner_resource.get("relation") in {"supplement_to", "correction_to"}
        )
        if not owner_is_primary and not owner_is_allowed_resource:
            findings.append(finding(
                "PCX-SRC-001", "error", (
                    "source_report", "artifacts", index, "source_document_or_resource_id"
                ),
                "A source-provided source_report artifact must identify the primary document or an allowed supplement/correction resource that supplied it.",
                "source_report中的来源附件必须指明实际提供它的主文献document_id，或允许的补充材料/勘误resource_id。"
            ))
        else:
            valid_source_artifact_ids.add(artifact.get("artifact_id"))

    for path, node in walk(record):
        if not isinstance(node, dict) or "source_document_or_resource_id" not in node:
            continue
        owner_id = node.get("source_document_or_resource_id")
        if owner_id != primary_document_id and owner_id not in resources_by_id:
            findings.append(finding(
                "PCX-ID-002", "fatal", path + ("source_document_or_resource_id",),
                f"Artifact owner reference {owner_id!r} does not resolve to the primary document or an associated resource.",
                f"附件归属引用 {owner_id!r} 无法解析到主文献或关联资源。"
            ))
    for path, node in walk(source, ("source_report",)):
        if isinstance(node, dict) and "claim_id" in node and node.get("status") == "active":
            referenced = node.get("evidence_span_ids", [])
            if not referenced or not any(evidence_id in evidence_ids for evidence_id in referenced):
                findings.append(finding(
                    "PCX-EVD-001", "error", path + ("evidence_span_ids",),
                    f"Active claim {node['claim_id']!r} has no resolvable evidence span.",
                    f"活动主张 {node['claim_id']!r} 没有可解析的证据片段。"
                ))

    for index, evidence in enumerate(source.get("evidence_spans", [])):
        artifact_id = evidence.get("source_artifact_id")
        artifact = artifact_by_id.get(artifact_id)
        has_location = bool(
            (isinstance(evidence.get("locator"), dict) and evidence["locator"])
            or (isinstance(evidence.get("verbatim_text"), str) and evidence["verbatim_text"])
            or isinstance(evidence.get("artifact_id"), str)
        )
        if (
            artifact is None
            or artifact_id not in valid_source_artifact_ids
            or artifact.get("availability") not in {"available", "restricted"}
            or not has_location
        ):
            findings.append(finding(
                "PCX-EVD-002", "fatal", ("source_report", "evidence_spans", index, "source_artifact_id"),
                "Evidence must resolve to a source-provided artifact and include a schema-defined location alternative.",
                "证据必须解析到来源文件，并包含Schema规定的一种定位信息。"
            ))

    provenance_fields = {"basis_claim_ids", "normalization_ids", "derivation_ids"}
    expected_provenance = {
        "source_reported": "basis_claim_ids",
        "normalized": "normalization_ids",
        "derived": "derivation_ids",
        "record_structural": None,
    }
    for index, relationship in enumerate(record.get("relationships", [])):
        layer = relationship.get("relationship_layer")
        expected_field = expected_provenance.get(layer)
        populated_fields = {
            field for field in provenance_fields
            if isinstance(relationship.get(field), list) and relationship.get(field)
        }
        provenance_matches = (
            expected_field in populated_fields and populated_fields == {expected_field}
            if expected_field
            else not populated_fields
        )
        if not provenance_matches:
            findings.append(finding(
                "PCX-NORM-006", "error", (
                    "relationships", index, "relationship_layer"
                ),
                "The relationship layer does not have exactly the matching provenance field.",
                "关系层级没有且仅有与其匹配的依据字段。"
            ))

    normalization_layer = record.get("normalization_layer", {})
    canonical_links = {
        link.get("link_id"): link
        for link in normalization_layer.get("canonical_entity_links", [])
        if isinstance(link, dict) and isinstance(link.get("link_id"), str)
    }
    for index, model in enumerate(normalization_layer.get("project_reference_chemical_models", [])):
        link = canonical_links.get(model.get("canonical_entity_link_id"))
        source_ref = link.get("source_entity_ref", {}) if isinstance(link, dict) else {}
        eligible = bool(
            link
            and link.get("mapping_strength") == "exact_match"
            and link.get("review", {}).get("status") == "human_verified"
            and source_ref.get("entity_type") in {"source_polymer_entity", "polymer_entity", "polymer"}
            and source_ref.get("local_id") == model.get("source_polymer_id")
            and link.get("canonical_entity_global_id") == model.get("canonical_polymer_global_id")
            and model.get("eligibility_scope") == "unambiguous_common_homopolymer"
            and isinstance(model.get("eligibility_basis"), str)
            and model.get("eligibility_basis", "").strip()
            and model.get("project_reference_only") is True
            and model.get("not_reported_by_source") is True
        )
        if not eligible:
            findings.append(finding(
                "PCX-NORM-005", "error", (
                    "normalization_layer", "project_reference_chemical_models", index
                ),
                "The project chemical reference lacks a matching human-verified exact canonical link or required non-source eligibility metadata.",
                "项目化学参考模型缺少相匹配、经人工核验的精确规范链接，或缺少必需的非来源资格元数据。"
            ))

    coverage_targets = {
        "polymer_identity": ["polymer_entities"],
        "samples": ["samples"],
        "phases": ["phases", "phase_states"],
        "diffraction": ["diffraction_experiments", "datasets"],
        "indexing": ["indexing_results"],
        "unit_cell": ["unit_cells"],
        "symmetry": ["symmetry_assignments"],
        "polymer_chain": ["polymer_crystal_features"],
        "structure_models": ["structure_models"],
        "structure_solution": ["structure_solutions"],
        "refinement": ["refinements"],
        "source_computation": ["source_reported_computations"],
        "supporting_evidence": ["supporting_observations", "density_observations", "morphology_observations"]
    }
    for category, target_keys in coverage_targets.items():
        status = source.get("coverage", {}).get(category, {})
        availability = status.get("source_availability")
        objects = [item for target_key in target_keys for item in source.get(target_key, [])]
        has_objects = bool(objects)
        has_substantive_content = has_objects
        identity_placeholders: list[dict[str, Any]] = []
        if category == "polymer_identity":
            placeholder_keys = {"polymer_id", "global_id", "identity_missing"}
            identity_placeholders = [
                item for item in objects
                if isinstance(item, dict)
                and isinstance(item.get("identity_missing"), dict)
                and not (set(item) - placeholder_keys)
            ]
            has_substantive_content = any(item not in identity_placeholders for item in objects)

        if availability in {"not_reported", "not_applicable", "unavailable", "illegible"} and has_substantive_content:
            findings.append(finding(
                "PCX-EVD-007", "error", ("source_report", "coverage", category),
                f"Coverage says {category} is {availability}, but substantive source-report content is present.",
                f"coverage称{category}为{availability}，但原文层中存在实质性来源内容。"
            ))
        if (
            availability in {"reported", "conflicting_in_source", "ambiguous_in_source", "explicitly_unknown_by_authors"}
            and not has_objects
            and status.get("extraction_progress") in {"extracted", "reviewed_complete"}
        ):
            findings.append(finding(
                "PCX-EVD-007", "error", ("source_report", "coverage", category),
                f"Coverage says extraction of {category} is complete and the source status is {availability}, but no corresponding object was captured.",
                f"coverage称{category}已完成提取且来源状态为{availability}，但没有对应对象。"
            ))
        for placeholder in identity_placeholders:
            reason = placeholder.get("identity_missing", {}).get("reason")
            if availability in {
                "not_reported", "not_applicable", "unavailable", "illegible",
                "ambiguous_in_source", "conflicting_in_source", "explicitly_unknown_by_authors"
            } and reason != availability:
                findings.append(finding(
                    "PCX-EVD-007", "error", ("source_report", "coverage", category),
                    f"Polymer identity missing reason {reason!r} conflicts with coverage source_availability {availability!r}.",
                    f"聚合物身份缺失原因 {reason!r} 与coverage来源状态 {availability!r} 不一致。"
                ))

    for path, artifact in walk(record):
        if not isinstance(artifact, dict) or primary_id_key(artifact) != "artifact_id":
            continue
        if artifact.get("origin") == "extractor_generated" and artifact.get("role") in {
            "primary_document", "supplementary_document", "raw_diffraction_data",
            "source_table", "source_figure"
        }:
            findings.append(finding(
                "PCX-EVD-006", "error", path,
                "Extractor-generated artifacts must not be labelled as author raw/source data.",
                "提取系统生成的附件不能标成作者原始数据或原始图表。"
            ))

    digitizations = {
        item.get("digitization_id"): item
        for item in source.get("figure_digitizations", [])
        if isinstance(item, dict) and isinstance(item.get("digitization_id"), str)
    }

    def digitization_problems(obj: dict[str, Any]) -> list[str]:
        problems: list[str] = []
        task_ids = obj.get("digitization_ids", [])
        tasks = [digitizations.get(item) for item in task_ids if isinstance(item, str)]
        if not task_ids or not tasks or any(task is None for task in tasks):
            return ["linked_digitization_task_missing"]
        linked_tasks = [task for task in tasks if isinstance(task, dict)]
        task_evidence_ids = {task.get("evidence_span_id") for task in linked_tasks}
        for task in linked_tasks:
            evidence = evidence_by_id.get(task.get("evidence_span_id"))
            artifact = artifact_by_id.get(evidence.get("source_artifact_id")) if evidence else None
            if (
                not isinstance(task.get("method"), str) or not task.get("method").strip()
                or not task.get("axis_calibration")
                or task.get("review", {}).get("status") != "human_verified"
            ):
                problems.append("digitization_method_calibration_or_review")
            if (
                not evidence
                or evidence.get("review", {}).get("status") != "human_verified"
                or not artifact
                or artifact.get("origin") != "source_provided"
                or artifact.get("availability") not in {"available", "restricted"}
            ):
                problems.append("digitization_source_evidence")

        numeric_wrappers = [
            value for _, value in walk(obj)
            if isinstance(value, dict)
            and isinstance(value.get("claim"), dict)
            and _numeric_value(value) is not None
        ]
        if numeric_wrappers and any(
            not task_evidence_ids.intersection(value.get("claim", {}).get("evidence_span_ids", []))
            for value in numeric_wrappers
        ):
            problems.append("digitized_value_evidence_mismatch")

        object_artifact_ids = set(obj.get("artifact_ids", []))
        if object_artifact_ids and not any(
            object_artifact_ids.intersection(task.get("output_artifact_ids", []))
            for task in linked_tasks
        ):
            problems.append("digitization_output_artifact_mismatch")

        has_limitation_note = any(
            (isinstance(task.get("notes"), str) and task.get("notes", "").strip())
            or (
                isinstance(task.get("review", {}).get("note"), str)
                and task.get("review", {}).get("note", "").strip()
            )
            for task in linked_tasks
        )
        has_value_uncertainties = bool(numeric_wrappers) and all(
            isinstance(value.get("digitization_uncertainty"), dict)
            for value in numeric_wrappers
        )
        if not has_limitation_note and not has_value_uncertainties:
            problems.append("digitization_uncertainty_or_limitation")
        return sorted(set(problems))

    digitized_objects = [
        (("source_report", "datasets", index), dataset)
        for index, dataset in enumerate(source.get("datasets", []))
        if dataset.get("source_origin") == "digitized_from_figure"
    ] + [
        (("source_report", "structure_models", index), model)
        for index, model in enumerate(source.get("structure_models", []))
        if model.get("capture_origin") == "digitized_from_figure"
    ]
    for object_path, digitized_object in digitized_objects:
        problems = digitization_problems(digitized_object)
        if problems:
            findings.append(finding(
                "PCX-EVD-005", "review_required", object_path,
                "The linked figure-digitization provenance is incomplete or does not match this object: "
                + ", ".join(problems) + ".",
                "该对象关联的图像数字化谱系不完整或与对象不对应：" + "、".join(problems) + "。"
            ))

    for index, conflict in enumerate(record.get("conflict_sets", [])):
        selection = conflict.get("selection")
        if selection and selection.get("preferred_claim_id") not in conflict.get("claim_ids", []):
            findings.append(finding(
                "PCX-ID-005", "error", ("conflict_sets", index, "selection", "preferred_claim_id"),
                "Preferred claim is not a member of the conflict set.",
                "解释性首选主张不在该冲突集合中。"
            ))

    for index, indexing in enumerate(source.get("indexing_results", [])):
        selected = indexing.get("selected_candidate_id")
        member_ids = {candidate.get("candidate_id") for candidate in indexing.get("candidates", [])}
        if selected is not None and selected not in member_ids:
            findings.append(finding(
                "PCX-ID-005", "error", ("source_report", "indexing_results", index, "selected_candidate_id"),
                "The selected indexing candidate is not a member of this indexing result.",
                "选定的指标化候选不属于该指标化结果的候选集合。"
            ))

    for index, solution in enumerate(source.get("structure_solutions", [])):
        selected = solution.get("selected_model_id")
        member_ids = {candidate.get("model_id") for candidate in solution.get("candidates", [])}
        if selected is not None and selected not in member_ids:
            findings.append(finding(
                "PCX-ID-005", "error", ("source_report", "structure_solutions", index, "selected_model_id"),
                "The selected structure model is not a member of this solution's candidate set.",
                "选定结构模型不属于该结构解析的候选集合。"
            ))

    states_by_id = {
        item.get("phase_state_id"): item for item in source.get("phase_states", [])
        if isinstance(item, dict) and isinstance(item.get("phase_state_id"), str)
    }
    datasets_by_id = {
        item.get("dataset_id"): item for item in source.get("datasets", [])
        if isinstance(item, dict) and isinstance(item.get("dataset_id"), str)
    }
    experiments_by_id = {
        item.get("experiment_id"): item for item in source.get("diffraction_experiments", [])
        if isinstance(item, dict) and isinstance(item.get("experiment_id"), str)
    }
    cells_by_id = {
        item.get("unit_cell_id"): item for item in source.get("unit_cells", [])
        if isinstance(item, dict) and isinstance(item.get("unit_cell_id"), str)
    }
    symmetries_by_id = {
        item.get("symmetry_id"): item for item in source.get("symmetry_assignments", [])
        if isinstance(item, dict) and isinstance(item.get("symmetry_id"), str)
    }
    models_by_id = {
        item.get("model_id"): item for item in source.get("structure_models", [])
        if isinstance(item, dict) and isinstance(item.get("model_id"), str)
    }

    def phase_mismatch(path: tuple[Any, ...], message: str, message_zh: str) -> None:
        findings.append(finding("PCX-PHS-006", "error", path, message, message_zh))

    for dataset_index, dataset in enumerate(source.get("datasets", [])):
        experiment = experiments_by_id.get(dataset.get("experiment_id"))
        if not experiment:
            continue
        dataset_states = {item for item in dataset.get("phase_state_ids", []) if isinstance(item, str)}
        experiment_states = {item for item in experiment.get("phase_state_ids", []) if isinstance(item, str)}
        if dataset_states and experiment_states and not dataset_states <= experiment_states:
            phase_mismatch(
                ("source_report", "datasets", dataset_index, "phase_state_ids"),
                "The dataset names phase states that are not included in its linked diffraction experiment.",
                "数据集所列phase_state未包含在其关联衍射实验中。"
            )
        experiment_samples = {item for item in experiment.get("sample_ids", []) if isinstance(item, str)}
        for state_id in dataset_states:
            state_samples = {
                item for item in states_by_id.get(state_id, {}).get("sample_ids", []) if isinstance(item, str)
            }
            if experiment_samples and state_samples and experiment_samples.isdisjoint(state_samples):
                phase_mismatch(
                    ("source_report", "datasets", dataset_index, "phase_state_ids"),
                    "The dataset phase-state sample context is incompatible with its linked experiment samples.",
                    "数据集phase_state的样品上下文与关联实验的样品不相容。"
                )

    for model_index, model in enumerate(source.get("structure_models", [])):
        model_state = model.get("phase_state_id")
        linked_cell = cells_by_id.get(model.get("unit_cell_id"))
        linked_symmetry = symmetries_by_id.get(model.get("symmetry_id"))
        if linked_cell and linked_cell.get("phase_state_id") != model_state:
            phase_mismatch(
                ("source_report", "structure_models", model_index, "unit_cell_id"),
                "The structure model and its linked unit cell belong to different phase states.",
                "结构模型与其关联晶胞属于不同phase_state。"
            )
        if linked_symmetry and linked_symmetry.get("phase_state_id") != model_state:
            phase_mismatch(
                ("source_report", "structure_models", model_index, "symmetry_id"),
                "The structure model and its linked symmetry assignment belong to different phase states.",
                "结构模型与其关联对称性指认属于不同phase_state。"
            )

    for indexing_index, indexing in enumerate(source.get("indexing_results", [])):
        target_state = indexing.get("phase_state_id")
        for dataset_id in indexing.get("dataset_ids", []):
            dataset_states = set(datasets_by_id.get(dataset_id, {}).get("phase_state_ids", []))
            if dataset_states and target_state not in dataset_states:
                phase_mismatch(
                    ("source_report", "indexing_results", indexing_index, "dataset_ids"),
                    "An indexing input dataset does not include the indexing result's phase state.",
                    "指标化输入数据集不包含该指标化结果的phase_state。"
                )
        for candidate_index, candidate in enumerate(indexing.get("candidates", [])):
            linked_cell = cells_by_id.get(candidate.get("unit_cell_id"))
            linked_symmetry = symmetries_by_id.get(candidate.get("symmetry_id"))
            if linked_cell and linked_cell.get("phase_state_id") != target_state:
                phase_mismatch(
                    ("source_report", "indexing_results", indexing_index, "candidates", candidate_index, "unit_cell_id"),
                    "An indexing candidate cell belongs to a different phase state.",
                    "指标化候选晶胞属于不同phase_state。"
                )
            if linked_symmetry and linked_symmetry.get("phase_state_id") != target_state:
                phase_mismatch(
                    ("source_report", "indexing_results", indexing_index, "candidates", candidate_index, "symmetry_id"),
                    "An indexing candidate symmetry assignment belongs to a different phase state.",
                    "指标化候选对称性指认属于不同phase_state。"
                )

    for solution_index, solution in enumerate(source.get("structure_solutions", [])):
        target_state = solution.get("phase_state_id")
        for dataset_id in solution.get("input_dataset_ids", []):
            dataset_states = set(datasets_by_id.get(dataset_id, {}).get("phase_state_ids", []))
            if dataset_states and target_state not in dataset_states:
                phase_mismatch(
                    ("source_report", "structure_solutions", solution_index, "input_dataset_ids"),
                    "A structure-solution input dataset does not include the solution's phase state.",
                    "结构解析输入数据集不包含该解析过程的phase_state。"
                )
        solution_model_ids = set(solution.get("input_model_ids", []))
        solution_model_ids.update(
            candidate.get("model_id") for candidate in solution.get("candidates", [])
            if isinstance(candidate.get("model_id"), str)
        )
        if isinstance(solution.get("selected_model_id"), str):
            solution_model_ids.add(solution["selected_model_id"])
        for model_id in solution_model_ids:
            model = models_by_id.get(model_id)
            if model and model.get("phase_state_id") != target_state:
                phase_mismatch(
                    ("source_report", "structure_solutions", solution_index),
                    "A model linked to the structure solution belongs to a different phase state.",
                    "结构解析所关联的模型属于不同phase_state。"
                )

    for refinement_index, refinement in enumerate(source.get("refinements", [])):
        refinement_states = {
            item for item in refinement.get("phase_state_ids", []) if isinstance(item, str)
        }
        primary_state = refinement.get("primary_phase_state_id")
        if isinstance(primary_state, str) and primary_state not in refinement_states:
            phase_mismatch(
                ("source_report", "refinements", refinement_index, "primary_phase_state_id"),
                "The primary refinement phase state is not enumerated in phase_state_ids.",
                "精修主phase_state未列入phase_state_ids。"
            )
        for dataset_id in refinement.get("input_dataset_ids", []):
            dataset_states = set(datasets_by_id.get(dataset_id, {}).get("phase_state_ids", []))
            if dataset_states and not dataset_states <= refinement_states:
                phase_mismatch(
                    ("source_report", "refinements", refinement_index, "input_dataset_ids"),
                    "A refinement input dataset contains a phase state omitted from the refinement.",
                    "精修输入数据集包含了精修phase_state_ids未列出的物相状态。"
                )
        refinement_model_ids = set(refinement.get("input_model_ids", [])) | set(refinement.get("output_model_ids", []))
        for model_id in refinement_model_ids:
            model = models_by_id.get(model_id)
            if model and model.get("phase_state_id") not in refinement_states:
                phase_mismatch(
                    ("source_report", "refinements", refinement_index),
                    "A refinement input or output model belongs to a phase state omitted from the refinement.",
                    "精修输入或输出模型属于精修phase_state_ids未列出的物相状态。"
                )
        for result_index, phase_result in enumerate(refinement.get("phase_specific_results", [])):
            result_state = phase_result.get("phase_state_id")
            if result_state not in refinement_states:
                phase_mismatch(
                    ("source_report", "refinements", refinement_index, "phase_specific_results", result_index, "phase_state_id"),
                    "A phase-specific result names a phase state omitted from the parent refinement.",
                    "逐相精修结果所列phase_state未包含在父精修phase_state_ids中。"
                )
            for model_id in phase_result.get("output_model_ids", []):
                model = models_by_id.get(model_id)
                if model and model.get("phase_state_id") != result_state:
                    phase_mismatch(
                        ("source_report", "refinements", refinement_index, "phase_specific_results", result_index, "output_model_ids"),
                        "A phase-specific output model belongs to a different phase state than that result.",
                        "逐相精修输出模型与该逐相结果属于不同phase_state。"
                    )

    for index, cell in enumerate(source.get("unit_cells", [])):
        for key in ("length_a", "length_b", "length_c"):
            value = cell.get(key, {}).get("value")
            if isinstance(value, (int, float)) and value <= 0:
                findings.append(finding(
                    "PCX-CELL-001", "review_required", ("source_report", "unit_cells", index, key),
                    "The source-reported cell length is non-positive; preserve it but review the source and extraction.",
                    "原文所报晶胞长度非正；应保留原值，同时复核原文和提取过程。"
                ))
        for key in ("angle_alpha", "angle_beta", "angle_gamma"):
            value = cell.get(key, {}).get("value")
            if isinstance(value, (int, float)) and not 0 < value < 180:
                findings.append(finding(
                    "PCX-CELL-001", "review_required", ("source_report", "unit_cells", index, key),
                    "The source-reported cell angle is outside (0, 180) degrees; preserve it but review it.",
                    "原文所报晶胞角不在0至180度之间；应保留并复核。"
                ))
        reconstruction_fields = _reconstruction_fields(cell)
        if (
            cell.get("reported_completeness")
            in {"all_six_explicitly_reported", "metric_reconstructable_from_reported_symmetry"}
            and reconstruction_fields is None
        ):
            findings.append(finding(
                "PCX-CELL-003", "error", ("source_report", "unit_cells", index, "reported_completeness"),
                "The reported completeness label is not supported by enough independent cell parameters.",
                "reported_completeness声明了完整或可重建晶胞，但现有独立参数不足以支持该标签。"
            ))
        elif reconstruction_fields is not None and not _positive_definite_metric(cell):
            findings.append(finding(
                "PCX-CELL-002", "error", ("source_report", "unit_cells", index),
                "The reconstructible three-dimensional cell does not define a positive-definite metric tensor.",
                "该三维晶胞参数可输入计算，但得到的度量张量不正定。"
            ))

    for model_index, model in enumerate(source.get("structure_models", [])):
        labels: dict[str, int] = {}
        site_ids: set[str] = set()
        for site_index, site in enumerate(model.get("atom_sites", [])):
            label = site.get("label")
            if isinstance(site.get("atom_site_id"), str):
                site_ids.add(site["atom_site_id"])
            if label in labels:
                findings.append(finding(
                    "PCX-MOD-003", "error", ("source_report", "structure_models", model_index, "atom_sites", site_index, "label"),
                    f"Duplicate atom label {label!r} in one structure model.",
                    f"同一结构模型中原子标签 {label!r} 重复。"
                ))
            elif isinstance(label, str):
                labels[label] = site_index
        endpoint_keys = set(labels) | site_ids
        model_bond_ids: set[str] = set()
        for bond_index, bond in enumerate(model.get("bonds", [])):
            bond_id = bond.get("bond_id")
            duplicate_bond_id = isinstance(bond_id, str) and bond_id in model_bond_ids
            if isinstance(bond_id, str):
                model_bond_ids.add(bond_id)
            endpoints_resolve = bond.get("atom_1") in endpoint_keys and bond.get("atom_2") in endpoint_keys
            if duplicate_bond_id or not endpoints_resolve or "cell_translation" in bond:
                findings.append(finding(
                    "PCX-MOD-011", "error", (
                        "source_report", "structure_models", model_index, "bonds", bond_index
                    ),
                    "An ordinary bond must have a unique bond_id, resolve both endpoints within the same model, and contain no boundary translation.",
                    "普通键必须具有唯一bond_id，两个端点都要解析到同一模型，且不得携带跨边界平移。"
                ))
        for bond_index, bond in enumerate(model.get("periodic_bonds", [])):
            bond_id = bond.get("bond_id")
            duplicate_bond_id = isinstance(bond_id, str) and bond_id in model_bond_ids
            if isinstance(bond_id, str):
                model_bond_ids.add(bond_id)
            translation = bond.get("cell_translation")
            endpoints_resolve = bond.get("atom_1") in endpoint_keys and bond.get("atom_2") in endpoint_keys
            translation_valid = (
                isinstance(translation, list)
                and len(translation) == 3
                and all(isinstance(item, int) and not isinstance(item, bool) for item in translation)
            )
            if duplicate_bond_id or not endpoints_resolve or not translation_valid:
                findings.append(finding(
                    "PCX-MOD-009", "error", (
                        "source_report", "structure_models", model_index, "periodic_bonds", bond_index
                    ),
                    "A periodic bond must have a unique bond_id, reference two sites in the same model, and carry an integer three-vector lattice translation.",
                    "周期键必须具有唯一bond_id，引用同一模型中的两个位点，并携带整数三元晶格平移。"
                ))
        representation_ids = set(definitions.get("representation_id", {}))
        for reference_index, representation_id in enumerate(model.get("source_chemical_representation_ids", [])):
            if representation_id not in representation_ids:
                findings.append(finding(
                    "PCX-MOD-012", "error", (
                        "source_report", "structure_models", model_index,
                        "source_chemical_representation_ids", reference_index
                    ),
                    "The linked source chemical representation does not resolve within this literature record.",
                    "关联的来源化学表示无法在本文献记录中解析。"
                ))

    for path, value in walk(record):
        if not (
            isinstance(value, dict)
            and isinstance(value.get("claim"), dict)
            and isinstance(value.get("value"), (int, float))
            and not isinstance(value.get("value"), bool)
            and value.get("scale") in {"fraction", "percent", "other"}
            and isinstance(value.get("reported_text"), str)
        ):
            continue
        number = float(value["value"])
        scale = value["scale"]
        outside_common_range = (
            (scale == "fraction" and not 0 <= number <= 1)
            or (scale == "percent" and not 0 <= number <= 100)
        )
        if outside_common_range:
            findings.append(finding(
                "PCX-NUM-001", "review_required", path + ("value",),
                f"The source-reported {scale} value {number:g} lies outside its common range; preserve it and review the source or extraction.",
                f"来源报告的{scale}值 {number:g} 超出常见范围；应保留原值并复核原文或提取。"
            ))

    for path, value in walk(record):
        if not (
            isinstance(value, dict)
            and isinstance(value.get("claim"), dict)
            and isinstance(value.get("lower_value"), (int, float))
            and not isinstance(value.get("lower_value"), bool)
            and isinstance(value.get("upper_value"), (int, float))
            and not isinstance(value.get("upper_value"), bool)
            and isinstance(value.get("reported_text"), str)
        ):
            continue
        lower = float(value["lower_value"])
        upper = float(value["upper_value"])
        if lower > upper:
            findings.append(finding(
                "PCX-NUM-002", "review_required", path,
                f"The source-reported range has lower bound {lower:g} above upper bound {upper:g}; preserve the order and review it.",
                f"来源报告范围的下界 {lower:g} 大于上界 {upper:g}；应保留原顺序并复核。"
            ))

    for path, uncertainty in walk(record):
        if not (
            path and path[-1] == "scientific_uncertainty"
            and isinstance(uncertainty, dict)
            and isinstance(uncertainty.get("lower_bound"), (int, float))
            and not isinstance(uncertainty.get("lower_bound"), bool)
            and isinstance(uncertainty.get("upper_bound"), (int, float))
            and not isinstance(uncertainty.get("upper_bound"), bool)
        ):
            continue
        lower = float(uncertainty["lower_bound"])
        upper = float(uncertainty["upper_bound"])
        if lower > upper:
            findings.append(finding(
                "PCX-UNC-005", "review_required", path,
                f"The source-reported scientific uncertainty interval has lower bound {lower:g} above upper bound {upper:g}; preserve it and review it.",
                f"来源报告的科学不确定度区间下界 {lower:g} 大于上界 {upper:g}；应保留并复核。"
            ))

    for dataset_index, dataset in enumerate(source.get("datasets", [])):
        for refl_index, reflection in enumerate(dataset.get("reflections", [])):
            h = reflection.get("index_h", {}).get("value")
            k = reflection.get("index_k", {}).get("value")
            l = reflection.get("index_l", {}).get("value")
            if h == k == l == 0:
                findings.append(finding(
                    "PCX-RFL-001", "error", ("source_report", "datasets", dataset_index, "reflections", refl_index),
                    "(0,0,0) must not be treated as an ordinary Bragg reflection.",
                    "(0,0,0) 不能作为普通Bragg反射。"
                ))

    if check_embedded_assessments:
        findings.extend(_embedded_assessment_findings(record))
    return findings


def _numeric_value(value: Any) -> float | None:
    if not isinstance(value, dict):
        return None
    number = value.get("value")
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        return None
    return float(number)


class _RecordContext:
    """Indexes the parts needed for conservative, provenance-aware readiness checks."""

    def __init__(self, record: dict[str, Any]):
        self.record = record
        self.source = record.get("source_report", {})
        self.normalization = record.get("normalization_layer", {})
        self.claims: dict[str, dict[str, Any]] = {}
        self.evidence = {
            item.get("evidence_span_id"): item
            for item in self.source.get("evidence_spans", [])
            if isinstance(item, dict) and isinstance(item.get("evidence_span_id"), str)
        }
        self.artifacts: dict[str, dict[str, Any]] = {}
        for _, node in walk(record):
            if not isinstance(node, dict):
                continue
            if isinstance(node.get("claim_id"), str):
                self.claims[node["claim_id"]] = node
            if isinstance(node.get("artifact_id"), str) and primary_id_key(node) == "artifact_id":
                self.artifacts[node["artifact_id"]] = node
        self.valid_source_artifact_ids: set[str] = set()
        primary = record.get("primary_document", {})
        primary_artifact = primary.get("source_artifact", {})
        if (
            primary_artifact.get("origin") == "source_provided"
            and primary_artifact.get("role") == "primary_document"
        ):
            self.valid_source_artifact_ids.add(primary_artifact.get("artifact_id"))
        resources = {
            resource.get("resource_id"): resource
            for resource in record.get("associated_resources", [])
            if isinstance(resource, dict)
        }
        for resource in resources.values():
            artifact = resource.get("artifact", {})
            expected_role = {
                "supplement_to": "supplementary_document",
                "correction_to": "correction_document",
            }.get(resource.get("relation"))
            if (
                expected_role
                and artifact.get("origin") == "source_provided"
                and artifact.get("role") == expected_role
            ):
                self.valid_source_artifact_ids.add(artifact.get("artifact_id"))
        for artifact in self.source.get("artifacts", []):
            owner_id = artifact.get("source_document_or_resource_id")
            if (
                artifact.get("origin") == "source_provided"
                and (
                    owner_id == primary.get("document_id")
                    or (
                        owner_id in resources
                        and resources[owner_id].get("relation") in {"supplement_to", "correction_to"}
                    )
                )
            ):
                self.valid_source_artifact_ids.add(artifact.get("artifact_id"))
        self.states = {item.get("phase_state_id"): item for item in self.source.get("phase_states", [])}
        self.phases = {item.get("phase_id"): item for item in self.source.get("phases", [])}
        self.polymers = {item.get("polymer_id"): item for item in self.source.get("polymer_entities", [])}
        self.cells = {item.get("unit_cell_id"): item for item in self.source.get("unit_cells", [])}
        self.symmetries = {item.get("symmetry_id"): item for item in self.source.get("symmetry_assignments", [])}
        self.datasets = {item.get("dataset_id"): item for item in self.source.get("datasets", [])}
        self.experiments = {item.get("experiment_id"): item for item in self.source.get("diffraction_experiments", [])}
        self.models = {item.get("model_id"): item for item in self.source.get("structure_models", [])}

    def evidence_is_usable_source(self, evidence_id: str) -> bool:
        evidence = self.evidence.get(evidence_id)
        if not evidence:
            return False
        artifact = self.artifacts.get(evidence.get("source_artifact_id"))
        return bool(
            artifact
            and evidence.get("source_artifact_id") in self.valid_source_artifact_ids
            and artifact.get("availability") in {"available", "restricted"}
            and evidence.get("review", {}).get("status") == "human_verified"
            and isinstance(evidence.get("locator"), dict)
            and evidence["locator"]
        )

    def claim_is_human_verified(self, claim_id: str) -> bool:
        claim = self.claims.get(claim_id)
        if not claim or claim.get("status") != "active":
            return False
        if claim.get("review", {}).get("status") != "human_verified":
            return False
        evidence_ids = claim.get("evidence_span_ids", [])
        return bool(evidence_ids) and all(self.evidence_is_usable_source(item) for item in evidence_ids)

    def basis_is_human_verified(self, claim_ids: Any) -> bool:
        return bool(claim_ids) and all(
            isinstance(claim_id, str) and self.claim_is_human_verified(claim_id)
            for claim_id in claim_ids
        )

    def value_is_human_verified(self, value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        claim_id = value.get("claim", {}).get("claim_id")
        if not isinstance(claim_id, str) or not self.claim_is_human_verified(claim_id):
            return False
        if "digitization_uncertainty" not in value:
            return True
        evidence_ids = value.get("claim", {}).get("evidence_span_ids", [])
        return any(
            item.get("evidence_span_id") in evidence_ids
            and item.get("review", {}).get("status") == "human_verified"
            for item in self.source.get("figure_digitizations", [])
        )

    def claims_in(self, node: Any) -> set[str]:
        return {
            value["claim_id"]
            for _, value in walk(node)
            if isinstance(value, dict) and isinstance(value.get("claim_id"), str)
        }

    def has_unresolved_conflict(self, claim_ids: set[str]) -> bool:
        return any(
            conflict.get("status") == "unresolved"
            and bool(claim_ids.intersection(conflict.get("claim_ids", [])))
            for conflict in self.record.get("conflict_sets", [])
        )

    def dataset_has_human_review(self, dataset_id: str) -> bool:
        return any(
            event.get("decision") == "verified"
            and any(
                target.get("target_type") == "dataset" and target.get("local_id") == dataset_id
                for target in event.get("targets", [])
            )
            for event in self.record.get("review_events", [])
        )


CELL_LENGTH_FIELDS = ("length_a", "length_b", "length_c")
CELL_ANGLE_FIELDS = ("angle_alpha", "angle_beta", "angle_gamma")


def _normalised_crystal_system(cell: dict[str, Any]) -> str | None:
    value = cell.get("crystal_system", {}).get("value")
    if not isinstance(value, str):
        return None
    return value.lower().replace("-", "").replace("_", "").replace(" ", "")


def _reconstructed_metric(cell: dict[str, Any]) -> tuple[float, float, float, float, float, float] | None:
    lengths = [_numeric_value(cell.get(field)) for field in CELL_LENGTH_FIELDS]
    angles = [_numeric_value(cell.get(field)) for field in CELL_ANGLE_FIELDS]
    if all(value is not None for value in lengths + angles):
        return tuple(lengths + angles)  # type: ignore[return-value]

    system = _normalised_crystal_system(cell)
    a, b, c = lengths
    if system == "monoclinic" and all(value is not None for value in lengths):
        setting = str(cell.get("reported_setting", {}).get("value", "")).lower()
        preferred = 0 if "axis a" in setting or "unique a" in setting else 2 if "axis c" in setting or "unique c" in setting else 1
        independent = angles[preferred]
        if independent is None:
            independent = next((value for value in angles if value is not None and abs(value - 90.0) > 1e-8), None)
        if independent is None:
            independent = next((value for value in angles if value is not None), None)
        if independent is None:
            return None
        result_angles = [90.0, 90.0, 90.0]
        result_angles[preferred] = independent
        return float(a), float(b), float(c), *result_angles
    if system == "orthorhombic" and all(value is not None for value in lengths):
        return float(a), float(b), float(c), 90.0, 90.0, 90.0
    if system in {"tetragonal", "hexagonal"}:
        basal = a if a is not None else b
        if basal is None or c is None:
            return None
        gamma = 120.0 if system == "hexagonal" else 90.0
        return float(basal), float(basal), float(c), 90.0, 90.0, gamma
    if system == "cubic":
        edge = next((value for value in lengths if value is not None), None)
        if edge is None:
            return None
        return float(edge), float(edge), float(edge), 90.0, 90.0, 90.0
    if system in {"trigonal", "rhombohedral"}:
        setting = str(cell.get("reported_setting", {}).get("value", "")).lower()
        if "rhombo" in setting:
            edge = next((value for value in lengths if value is not None), None)
            angle = next((value for value in angles if value is not None), None)
            if edge is None or angle is None:
                return None
            return float(edge), float(edge), float(edge), float(angle), float(angle), float(angle)
        if "hex" in setting:
            basal = a if a is not None else b
            if basal is None or c is None:
                return None
            return float(basal), float(basal), float(c), 90.0, 90.0, 120.0
    return None


def _positive_definite_metric(cell: dict[str, Any]) -> bool:
    metric = _reconstructed_metric(cell)
    if metric is None:
        return False
    a, b, c, alpha, beta, gamma = metric
    if min(a, b, c) <= 0 or not all(0 < angle < 180 for angle in (alpha, beta, gamma)):
        return False
    ca, cb, cg = (math.cos(math.radians(angle)) for angle in (alpha, beta, gamma))
    angular_determinant = 1 + 2 * ca * cb * cg - ca * ca - cb * cb - cg * cg
    return angular_determinant > 1e-12


def _reconstruction_fields(cell: dict[str, Any]) -> list[str] | None:
    """Return the source fields sufficient to reconstruct the 3-D metric, or None."""
    completeness = cell.get("reported_completeness")
    if completeness == "all_six_explicitly_reported":
        fields = list(CELL_LENGTH_FIELDS + CELL_ANGLE_FIELDS)
    elif completeness == "metric_reconstructable_from_reported_symmetry":
        system = _normalised_crystal_system(cell)
        if system == "triclinic":
            fields = list(CELL_LENGTH_FIELDS + CELL_ANGLE_FIELDS) + ["crystal_system"]
        elif system == "monoclinic":
            available_angles = [field for field in CELL_ANGLE_FIELDS if _numeric_value(cell.get(field)) is not None]
            if not available_angles:
                return None
            fields = list(CELL_LENGTH_FIELDS) + [available_angles[0], "crystal_system"]
        elif system == "orthorhombic":
            fields = list(CELL_LENGTH_FIELDS) + ["crystal_system"]
        elif system in {"tetragonal", "hexagonal"}:
            basal = "length_a" if _numeric_value(cell.get("length_a")) is not None else "length_b"
            fields = [basal, "length_c", "crystal_system"]
        elif system == "cubic":
            length = next((field for field in CELL_LENGTH_FIELDS if _numeric_value(cell.get(field)) is not None), None)
            if length is None:
                return None
            fields = [length, "crystal_system"]
        elif system in {"trigonal", "rhombohedral"}:
            setting = str(cell.get("reported_setting", {}).get("value", "")).lower()
            if "rhombo" in setting:
                length = next((field for field in CELL_LENGTH_FIELDS if _numeric_value(cell.get(field)) is not None), None)
                angle = next((field for field in CELL_ANGLE_FIELDS if _numeric_value(cell.get(field)) is not None), None)
                if not length or not angle:
                    return None
                fields = [length, angle, "crystal_system", "reported_setting"]
            elif "hex" in setting:
                basal = "length_a" if _numeric_value(cell.get("length_a")) is not None else "length_b"
                fields = [basal, "length_c", "crystal_system", "reported_setting"]
            else:
                return None
        else:
            return None
    else:
        return None

    for field in fields:
        if field in {"crystal_system", "reported_setting"}:
            if not isinstance(cell.get(field, {}).get("value"), str):
                return None
            continue
        number = _numeric_value(cell.get(field))
        if number is None:
            return None
        if field in CELL_LENGTH_FIELDS and number <= 0:
            return None
        if field in CELL_ANGLE_FIELDS and not 0 < number < 180:
            return None
    return fields


def _cell_path_checks(
    context: _RecordContext,
    cell: dict[str, Any],
    expected_state_id: str | None = None,
    require_accepted_disposition: bool = True,
) -> tuple[list[str], list[str], set[str]]:
    missing: list[str] = []
    review_required: list[str] = []
    claim_ids = context.claims_in(cell) | {
        item for item in cell.get("status_basis_claim_ids", []) if isinstance(item, str)
    }
    if require_accepted_disposition and cell.get("author_disposition") not in {"accepted", "preferred"}:
        missing.append("accepted_or_preferred_cell_disposition")
    state_id = cell.get("phase_state_id")
    if state_id not in context.states or (expected_state_id is not None and state_id != expected_state_id):
        missing.append("cell_phase_state_alignment")
    fields = _reconstruction_fields(cell)
    if not fields:
        missing.append("reconstructible_three_dimensional_cell")
    elif not _positive_definite_metric(cell):
        missing.append("positive_definite_cell_metric")
    else:
        for field in fields:
            if not context.value_is_human_verified(cell.get(field)):
                review_required.append(f"unit_cell.{field}")
    if not context.basis_is_human_verified(cell.get("status_basis_claim_ids")):
        review_required.append("unit_cell.status_basis_claim_ids")
    if context.has_unresolved_conflict(claim_ids):
        missing.append("unresolved_cell_conflict")
    return missing, review_required, claim_ids


def _indexing_path_checks(
    context: _RecordContext,
    indexing: dict[str, Any],
) -> tuple[list[str], list[str], set[str]]:
    missing: list[str] = []
    review_required: list[str] = []
    claim_ids = context.claims_in(indexing) | {
        item for item in indexing.get("status_basis_claim_ids", []) if isinstance(item, str)
    }
    if indexing.get("status") != "accepted_solution":
        missing.append("accepted_indexing_status")
    state_id = indexing.get("phase_state_id")
    if state_id not in context.states:
        missing.append("indexing_phase_state")
    selected_id = indexing.get("selected_candidate_id")
    members = [candidate for candidate in indexing.get("candidates", []) if candidate.get("candidate_id") == selected_id]
    if len(members) != 1:
        missing.append("selected_candidate_membership")
        return missing, review_required, claim_ids
    candidate = members[0]
    claim_ids.update(context.claims_in(candidate))
    claim_ids.update(
        item for item in candidate.get("status_basis_claim_ids", []) if isinstance(item, str)
    )
    if candidate.get("author_disposition") not in {"accepted", "preferred"}:
        missing.append("selected_candidate_author_disposition")
    if not context.basis_is_human_verified(indexing.get("status_basis_claim_ids")):
        review_required.append("indexing_result.status_basis_claim_ids")
    if not context.basis_is_human_verified(candidate.get("status_basis_claim_ids")):
        review_required.append("indexing_candidate.status_basis_claim_ids")
    cell = context.cells.get(candidate.get("unit_cell_id"))
    if not cell:
        missing.append("selected_candidate_unit_cell")
    else:
        # In this path the selected candidate's disposition establishes author
        # acceptance.  The linked lattice still needs a reconstructible metric,
        # state alignment, evidence, review and conflict checks, but need not
        # independently duplicate that disposition on the unit-cell object.
        cell_missing, cell_review, cell_claims = _cell_path_checks(
            context, cell, state_id, require_accepted_disposition=False
        )
        missing.extend(cell_missing)
        review_required.extend(cell_review)
        claim_ids.update(cell_claims)
    if context.has_unresolved_conflict(claim_ids):
        missing.append("unresolved_indexing_conflict")
    return missing, review_required, claim_ids


def minimum_scope_c(record: dict[str, Any]) -> dict[str, Any]:
    context = _RecordContext(record)
    passed_paths: list[dict[str, str]] = []
    conditional_reasons: list[str] = []
    potential_content = False

    for cell in context.source.get("unit_cells", []):
        disposition = cell.get("author_disposition")
        if disposition in {"accepted", "preferred"}:
            potential_content = True
            missing, review_required, _ = _cell_path_checks(context, cell)
            if not missing and not review_required:
                passed_paths.append({"path_id": "accepted_reconstructible_unit_cell", "local_id": cell["unit_cell_id"]})
            else:
                conditional_reasons.extend(missing + review_required)
        elif disposition in {"candidate", "unresolved", "not_stated"}:
            potential_content = True
            conditional_reasons.append("candidate_or_unresolved_cell_only")

    for indexing in context.source.get("indexing_results", []):
        if indexing.get("status") == "accepted_solution":
            potential_content = True
            missing, review_required, _ = _indexing_path_checks(context, indexing)
            if not missing and not review_required:
                passed_paths.append({"path_id": "explicit_successful_indexing", "local_id": indexing["indexing_id"]})
            else:
                conditional_reasons.extend(missing + review_required)
        elif indexing.get("status") in {"candidates_only", "ambiguous"}:
            potential_content = True
            conditional_reasons.append("candidate_indexing_only")

    if passed_paths:
        status = "met"
        reasons: list[str] = []
    elif potential_content:
        status = "conditionally_met"
        reasons = sorted(set(conditional_reasons)) or ["qualifying_path_requires_review"]
    else:
        status = "not_met"
        reasons = ["No accepted reconstructible source cell or explicitly successful indexing path is present."]
    blocking_rule_ids = sorted({
        item["rule_id"]
        for item in semantic_findings(record, check_embedded_assessments=False)
        if "minimum_scope_c" in SEMANTIC_RULES[item["rule_id"]].get("blocks_dimensions", [])
    })
    if blocking_rule_ids and status == "met":
        status = "conditionally_met"
        reasons = [f"blocking_semantic_rule:{rule_id}" for rule_id in blocking_rule_ids]
    return {
        "profile_id": "urn:polycryst:profile:release:minimum-scope-c:1.0.0",
        "profile_version": "1.0.0",
        "status": status,
        "qualifying_paths": passed_paths,
        "reasons": reasons,
        "blocking_rule_ids": blocking_rule_ids,
    }


MACHINE_CHEMISTRY_TYPES = {
    "connection_table", "graph", "SMILES", "SMILES_with_connection_atoms",
    "PSMILES", "BigSMILES", "MOL2", "molfile"
}


def _phase_polymer_ids(context: _RecordContext, state_id: str) -> list[str]:
    state = context.states.get(state_id, {})
    phase = context.phases.get(state.get("phase_id"), {})
    return [item for item in phase.get("polymer_ids", []) if isinstance(item, str)]


def _source_identity(
    context: _RecordContext, polymer_ids: list[str]
) -> tuple[bool, bool, set[str]]:
    if not polymer_ids:
        return False, False, set()
    claims: set[str] = set()
    reviewed = True
    for polymer_id in polymer_ids:
        polymer = context.polymers.get(polymer_id, {})
        values = [
            value
            for key in ("reported_names", "reported_abbreviations")
            for value in polymer.get(key, [])
            if isinstance(value, dict) and isinstance(value.get("value"), str) and value.get("value").strip()
        ]
        if not values or isinstance(polymer.get("identity_missing"), dict):
            return False, False, claims
        claims.update(context.claims_in(values))
        if not any(context.value_is_human_verified(value) for value in values):
            reviewed = False
    return True, reviewed, claims


def _source_chemistry(
    context: _RecordContext, polymer_ids: list[str]
) -> tuple[bool, bool, set[str]]:
    if not polymer_ids:
        return False, False, set()
    all_structural = True
    all_reviewed = True
    claims: set[str] = set()
    for polymer_id in polymer_ids:
        polymer = context.polymers.get(polymer_id)
        if not polymer:
            all_structural = False
            all_reviewed = False
            continue
        candidates = [
            item for item in polymer.get("source_chemical_representations", [])
            if item.get("representation_type") in MACHINE_CHEMISTRY_TYPES
            and isinstance(item.get("value"), str)
            and len(item.get("connection_atom_labels", [])) >= 2
        ]
        if not candidates:
            all_structural = False
            all_reviewed = False
            continue
        reviewed = [
            item for item in candidates
            if context.claim_is_human_verified(item.get("claim", {}).get("claim_id", ""))
        ]
        chosen = reviewed[0] if reviewed else candidates[0]
        claims.update(context.claims_in(chosen))
        if not reviewed:
            all_reviewed = False
    return all_structural, all_reviewed, claims


def _project_chemistry(
    context: _RecordContext, polymer_ids: list[str]
) -> tuple[bool, bool, set[str]]:
    if not polymer_ids:
        return False, False, set()
    all_structural = True
    all_reviewed = True
    claims: set[str] = set()
    models = context.normalization.get("project_reference_chemical_models", [])
    links = context.normalization.get("canonical_entity_links", [])
    for polymer_id in polymer_ids:
        matching_links = [
            link for link in links
            if link.get("source_entity_ref", {}).get("local_id") == polymer_id
            and link.get("mapping_strength") == "exact_match"
        ]
        pairs = [
            (link, model) for link in matching_links for model in models
            if model.get("source_polymer_id") == polymer_id
            and model.get("canonical_entity_link_id") == link.get("link_id")
            and model.get("canonical_polymer_global_id") == link.get("canonical_entity_global_id")
            and model.get("eligibility_scope") == "unambiguous_common_homopolymer"
            and isinstance(model.get("eligibility_basis"), str)
            and model.get("eligibility_basis", "").strip()
            and model.get("project_reference_only") is True
            and model.get("not_reported_by_source") is True
            and model.get("representation_type") in MACHINE_CHEMISTRY_TYPES
            and isinstance(model.get("representation"), str)
            and len(model.get("connection_atom_labels", [])) >= 2
        ]
        if not pairs:
            all_structural = False
            all_reviewed = False
            continue
        reviewed_pairs = [
            pair for pair in pairs
            if pair[0].get("review", {}).get("status") == "human_verified"
            and pair[1].get("review", {}).get("status") == "human_verified"
            and context.basis_is_human_verified(pair[0].get("input_claim_ids"))
        ]
        link, _ = reviewed_pairs[0] if reviewed_pairs else pairs[0]
        claims.update(link.get("input_claim_ids", []))
        if not reviewed_pairs:
            all_reviewed = False
    return all_structural, all_reviewed, claims


def _first_value_for_state(
    context: _RecordContext,
    state_id: str,
    field: str,
) -> tuple[dict[str, Any] | None, bool, set[str], bool]:
    values = [
        feature.get(field) for feature in context.source.get("polymer_crystal_features", [])
        if feature.get("phase_state_id") == state_id and isinstance(feature.get(field), dict)
    ]
    if not values:
        return None, False, set(), False
    reviewed = [value for value in values if context.value_is_human_verified(value)]
    chosen = reviewed[0] if reviewed else values[0]
    return chosen, bool(reviewed), context.claims_in(chosen), len(values) > 1


def _explicit_setting(
    context: _RecordContext,
    cell: dict[str, Any],
    symmetry: dict[str, Any],
) -> tuple[bool, bool, set[str]]:
    candidates = []
    if isinstance(cell.get("reported_setting"), dict):
        candidates.append(cell["reported_setting"])
    space_group = symmetry.get("accepted_space_group")
    if not space_group:
        candidate_groups = symmetry.get("candidate_space_groups", [])
        space_group = candidate_groups[0] if candidate_groups else {}
    if isinstance(space_group.get("setting"), dict):
        candidates.append(space_group["setting"])
    if not candidates:
        return False, False, set()
    reviewed = [value for value in candidates if context.value_is_human_verified(value)]
    chosen = reviewed[0] if reviewed else candidates[0]
    return True, bool(reviewed), context.claims_in(chosen)


def _normalised_setting(
    context: _RecordContext,
    cell: dict[str, Any],
    symmetry: dict[str, Any],
) -> bool:
    required_ids = {cell.get("unit_cell_id"), symmetry.get("symmetry_id")}
    for event in context.normalization.get("normalization_events", []):
        input_ids = {item.get("local_id") for item in event.get("inputs", [])}
        relevant_outputs = [
            output for output in event.get("outputs", [])
            if output.get("subject_ref", {}).get("local_id") in required_ids
            and any(
                token in str(output.get("predicate", "")).lower()
                for token in ("setting", "basis", "coordinate")
            )
        ]
        if (
            event.get("operation_class") == "setting_standardization"
            and required_ids.issubset(input_ids)
            and bool(relevant_outputs)
            and event.get("review", {}).get("status") == "human_verified"
            and event.get("transformation", {}).get("reversibility") in {"reversible", "reversible_with_metadata"}
        ):
            return True
    return False


def _symmetry_for_state(
    context: _RecordContext, state_id: str
) -> tuple[dict[str, Any] | None, bool, bool, set[str]]:
    assignments = [
        item for item in context.source.get("symmetry_assignments", [])
        if item.get("phase_state_id") == state_id
        and item.get("assignment_status") in {"accepted_by_source", "candidate_only", "ambiguous_in_source"}
    ]
    viable: list[tuple[tuple[int, int], dict[str, Any], bool, bool, set[str]]] = []
    for assignment in assignments:
        groups = (
            [assignment.get("accepted_space_group")]
            if assignment.get("assignment_status") == "accepted_by_source"
            else assignment.get("candidate_space_groups", [])
        )
        groups = [group for group in groups if isinstance(group, dict) and any(
            key in group for key in ("name_hm", "name_hall", "it_number", "symmetry_operations_xyz")
        )]
        if not groups:
            continue
        identifier_values = [
            groups[0].get(key) for key in ("name_hm", "name_hall", "it_number")
            if isinstance(groups[0].get(key), dict)
        ]
        reviewed = (
            context.basis_is_human_verified(assignment.get("status_basis_claim_ids"))
            and bool(identifier_values)
            and any(context.value_is_human_verified(value) for value in identifier_values)
        )
        is_branch = assignment.get("assignment_status") != "accepted_by_source"
        claims = context.claims_in(assignment) | {
            item for item in assignment.get("status_basis_claim_ids", []) if isinstance(item, str)
        }
        # Prefer a fully reviewed accepted assignment.  A stale unreviewed item
        # earlier in the array must not hide a later qualifying path.
        score = (int(is_branch), int(not reviewed))
        viable.append((score, assignment, reviewed, is_branch, claims))
    if viable:
        _, assignment, reviewed, is_branch, claims = min(viable, key=lambda item: item[0])
        if sum(
            item[1].get("assignment_status") == "accepted_by_source" for item in viable
        ) > 1:
            is_branch = True
        return assignment, reviewed, is_branch, claims
    return None, False, False, set()


def _quantitative_dataset(context: _RecordContext, dataset: dict[str, Any]) -> bool:
    if dataset.get("availability") == "inline":
        if dataset.get("profile_points"):
            return any(
                _numeric_value(point.get("position")) is not None
                and _numeric_value(point.get("observed")) is not None
                for point in dataset["profile_points"]
            )
        if dataset.get("reflections"):
            return any(any(
                _numeric_value(reflection.get(field)) is not None
                for field in (
                    "d_spacing", "two_theta", "q_value", "intensity_measured",
                    "f_measured", "f_squared_measured"
                )
            ) for reflection in dataset["reflections"])
        return False
    if dataset.get("availability") == "artifact":
        artifacts = [context.artifacts.get(item) for item in dataset.get("artifact_ids", [])]
        return bool(artifacts) and all(
            artifact
            and artifact.get("availability") == "available"
            and artifact.get("role") in {
                "raw_diffraction_data", "processed_diffraction_data", "reflection_table",
                "profile_data", "extracted_csv", "extracted_json"
            }
            for artifact in artifacts
        )
    return False


def _inline_dataset_reviewed(context: _RecordContext, dataset: dict[str, Any]) -> bool:
    values: list[dict[str, Any]] = []
    for point in dataset.get("profile_points", []):
        values.extend(value for value in (point.get("position"), point.get("observed")) if isinstance(value, dict))
    for reflection in dataset.get("reflections", []):
        values.extend(
            value for key, value in reflection.items()
            if key != "datum_id" and isinstance(value, dict) and "claim" in value
        )
    return bool(values) and all(context.value_is_human_verified(value) for value in values)


def _linked_digitization_reviewed(context: _RecordContext, obj: dict[str, Any]) -> bool:
    task_ids = obj.get("digitization_ids", [])
    task_by_id = {
        item.get("digitization_id"): item
        for item in context.source.get("figure_digitizations", [])
        if isinstance(item, dict) and isinstance(item.get("digitization_id"), str)
    }
    tasks = [task_by_id.get(item) for item in task_ids]
    if not task_ids or any(not isinstance(task, dict) for task in tasks):
        return False
    linked_tasks = [task for task in tasks if isinstance(task, dict)]
    evidence_ids = {task.get("evidence_span_id") for task in linked_tasks}
    if any(
        task.get("review", {}).get("status") != "human_verified"
        or not context.evidence_is_usable_source(task.get("evidence_span_id", ""))
        for task in linked_tasks
    ):
        return False
    values = [
        value for _, value in walk(obj)
        if isinstance(value, dict)
        and isinstance(value.get("claim"), dict)
        and _numeric_value(value) is not None
    ]
    if values and any(
        not evidence_ids.intersection(value.get("claim", {}).get("evidence_span_ids", []))
        for value in values
    ):
        return False
    artifact_ids = set(obj.get("artifact_ids", []))
    if artifact_ids and not any(
        artifact_ids.intersection(task.get("output_artifact_ids", [])) for task in linked_tasks
    ):
        return False
    has_limitation = any(
        (isinstance(task.get("notes"), str) and task.get("notes", "").strip())
        or (
            isinstance(task.get("review", {}).get("note"), str)
            and task.get("review", {}).get("note", "").strip()
        )
        for task in linked_tasks
    )
    return bool(has_limitation or (values and all(
        isinstance(value.get("digitization_uncertainty"), dict) for value in values
    )))


def _dataset_context_review(
    context: _RecordContext,
    dataset: dict[str, Any],
    state_id: str,
) -> tuple[bool, bool]:
    experiment = context.experiments.get(dataset.get("experiment_id"))
    if not experiment or state_id not in dataset.get("phase_state_ids", []) or state_id not in experiment.get("phase_state_ids", []):
        return False, False
    axis = dataset.get("position_axis")
    reflections = dataset.get("reflections", [])
    has_hkl = any(
        all(_numeric_value(reflection.get(field)) is not None for field in ("index_h", "index_k", "index_l"))
        for reflection in reflections
    )
    has_explicit_coordinate = axis in {
        "two_theta", "q", "d_spacing", "time_of_flight", "reciprocal_coordinate", "other"
    } or has_hkl or any(
        any(_numeric_value(reflection.get(field)) is not None for field in ("two_theta", "q_value", "d_spacing"))
        for reflection in reflections
    )
    if not has_explicit_coordinate:
        return False, False

    method = experiment.get("geometry") or experiment.get("measurement_method")
    if not isinstance(method, dict):
        return False, False
    context_values: list[dict[str, Any]] = [method]
    needs_radiation = axis == "two_theta" or any(
        _numeric_value(reflection.get("two_theta")) is not None for reflection in reflections
    )
    if needs_radiation:
        radiation = experiment.get("wavelength") or experiment.get("energy")
        if not isinstance(radiation, dict):
            return False, False
        context_values.append(radiation)
    reviewed = all(context.value_is_human_verified(value) for value in context_values)
    return True, reviewed


def _dataset_for_state(
    context: _RecordContext, state_id: str
) -> tuple[dict[str, Any] | None, bool, bool, set[str]]:
    allowed_types = {
        "peak_list", "reflection_table", "structure_factor_table", "indexed_reflections",
        "one_dimensional_profile", "two_dimensional_pattern"
    }
    candidates = [
        dataset for dataset in context.source.get("datasets", [])
        if dataset.get("dataset_type") in allowed_types
        and state_id in dataset.get("phase_state_ids", [])
        and _quantitative_dataset(context, dataset)
    ]
    viable: list[tuple[tuple[int, int], dict[str, Any], bool, bool, set[str]]] = []
    for dataset in candidates:
        context_ok, context_reviewed = _dataset_context_review(context, dataset, state_id)
        if not context_ok:
            continue
        data_reviewed = (
            _inline_dataset_reviewed(context, dataset)
            if dataset.get("availability") == "inline"
            else context.dataset_has_human_review(dataset.get("dataset_id", ""))
        )
        digitized = dataset.get("source_origin") == "digitized_from_figure"
        if digitized:
            data_reviewed = data_reviewed and _linked_digitization_reviewed(context, dataset)
        reviewed = context_reviewed and data_reviewed
        score = (int(not reviewed), int(digitized))
        viable.append((score, dataset, reviewed, digitized, context.claims_in(dataset)))
    if viable:
        _, dataset, reviewed, digitized, claims = min(viable, key=lambda item: item[0])
        return dataset, reviewed, digitized, claims
    return None, False, False, set()


def _assessment(
    assessment_type: str,
    status: str,
    basis: str,
    state_id: str | None,
    missing: list[str],
    review_required: list[str],
    conflicts: list[str],
    blocking_rule_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "assessment_type": assessment_type,
        "phase_state_id": state_id,
        "status": status,
        "basis": basis,
        "missing_items": sorted(set(missing)),
        "review_required_items": sorted(set(review_required)),
        "conflicting_items": sorted(set(conflicts)),
        "blocking_rule_ids": sorted(set(blocking_rule_ids or [])),
    }


def csp_readiness(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Assess each CSP profile independently for each exact source phase_state."""
    context = _RecordContext(record)
    state_ids = [item for item in context.states if isinstance(item, str)] or [None]
    assessments: list[dict[str, Any]] = []

    for state_id in state_ids:
        if state_id is None:
            missing = ["target_phase_state"]
            for assessment_type in (
                "csp_source_input_complete", "csp_energy_search_ready", "csp_diffraction_guided_ready"
            ):
                assessments.append(_assessment(
                    assessment_type, "not_ready", "source_report_only", None, missing, [], []
                ))
            continue

        missing: list[str] = []
        reviews: list[str] = []
        mandatory_claims: set[str] = set()
        polymer_ids = _phase_polymer_ids(context, state_id)
        source_identity, identity_reviewed, identity_claims = _source_identity(context, polymer_ids)
        if not source_identity:
            missing.append("source_polymer_identity")
        elif not identity_reviewed:
            reviews.append("source_polymer_identity")
        mandatory_claims.update(identity_claims)

        accepted_cells = [
            cell for cell in context.source.get("unit_cells", [])
            if cell.get("phase_state_id") == state_id
            and cell.get("author_disposition") in {"accepted", "preferred"}
        ]
        cell = None
        cell_branch = False
        if not accepted_cells:
            missing.append("accepted_reconstructible_cell")
        else:
            structurally_qualifying_cells = []
            for candidate in accepted_cells:
                cell_missing, cell_reviews, cell_claims = _cell_path_checks(context, candidate, state_id)
                if not cell_missing:
                    structurally_qualifying_cells.append((candidate, cell_reviews, cell_claims))
            preferred_cells = [
                item for item in structurally_qualifying_cells
                if item[0].get("author_disposition") == "preferred"
            ]
            selection_pool = preferred_cells if len(preferred_cells) == 1 else structurally_qualifying_cells
            cell_branch = len(structurally_qualifying_cells) > 1 and len(preferred_cells) != 1
            if selection_pool:
                cell, cell_reviews, cell_claims = min(selection_pool, key=lambda item: int(bool(item[1])))
                mandatory_claims.update(cell_claims)
                if cell_reviews:
                    reviews.extend(cell_reviews)
            else:
                missing.append("accepted_reconstructible_cell")

        symmetry, symmetry_reviewed, symmetry_is_branch, symmetry_claims = _symmetry_for_state(context, state_id)
        if not symmetry:
            missing.append("source_symmetry")
        else:
            mandatory_claims.update(symmetry_claims)
            if not symmetry_reviewed:
                reviews.append("source_symmetry")

        source_chem, source_chem_reviewed, source_chem_claims = _source_chemistry(context, polymer_ids)
        project_chem, project_chem_reviewed, project_chem_claims = _project_chemistry(context, polymer_ids)
        if not source_chem:
            missing.append("source_machine_readable_repeat_unit_and_periodic_connections")
        elif not source_chem_reviewed:
            reviews.append("source_chemical_model")
        mandatory_claims.update(source_chem_claims)

        axis, axis_reviewed, axis_claims, axis_branch = _first_value_for_state(context, state_id, "chain_axis")
        if axis is None:
            axis, axis_reviewed, axis_claims, axis_branch = _first_value_for_state(
                context, state_id, "chain_axis_vector"
            )
        if axis is None:
            missing.append("chain_axis")
        elif not axis_reviewed:
            reviews.append("chain_axis")
        mandatory_claims.update(axis_claims)

        repeat, repeat_reviewed, repeat_claims, repeat_branch = _first_value_for_state(
            context, state_id, "fiber_repeat"
        )
        repeat_count, repeat_count_reviewed, repeat_count_claims, repeat_count_branch = _first_value_for_state(
            context, state_id, "repeat_units_per_fiber_repeat"
        )
        if (
            repeat is None
            or repeat_count is None
            or (_numeric_value(repeat) or 0) <= 0
            or (_numeric_value(repeat_count) or 0) <= 0
        ):
            missing.append("chain_periodicity")
        elif not repeat_reviewed or not repeat_count_reviewed:
            reviews.append("chain_periodicity")
        mandatory_claims.update(repeat_claims | repeat_count_claims)

        chains, chains_reviewed, chains_claims, chains_branch = _first_value_for_state(
            context, state_id, "chains_per_unit_cell"
        )
        z_value = cell.get("z_value") if cell else None
        if (_numeric_value(chains) or 0) <= 0 and (_numeric_value(z_value) or 0) <= 0:
            missing.append("chains_per_cell_or_z")
        else:
            content_value = chains if (_numeric_value(chains) or 0) > 0 else z_value
            content_reviewed = chains_reviewed if content_value is chains else context.value_is_human_verified(z_value)
            mandatory_claims.update(chains_claims if content_value is chains else context.claims_in(z_value))
            if not content_reviewed:
                reviews.append("chains_per_cell_or_z")

        source_setting = False
        source_setting_reviewed = False
        normalized_setting = False
        if cell and symmetry:
            source_setting, source_setting_reviewed, setting_claims = _explicit_setting(context, cell, symmetry)
            mandatory_claims.update(setting_claims)
            normalized_setting = _normalised_setting(context, cell, symmetry)
        if not source_setting:
            missing.append("explicit_setting_alignment")
        elif not source_setting_reviewed:
            reviews.append("setting_alignment")

        conflicts = ["unresolved_mandatory_input_conflict"] if context.has_unresolved_conflict(mandatory_claims) else []
        finite_input_branch = any((
            cell_branch, symmetry_is_branch, axis_branch, repeat_branch,
            repeat_count_branch, chains_branch
        ))
        source_status = (
            "not_ready" if missing or conflicts
            else "conditionally_ready" if reviews or finite_input_branch
            else "ready"
        )
        assessments.append(_assessment(
            "csp_source_input_complete", source_status, "source_report_only", state_id,
            missing, reviews, conflicts
        ))

        energy_missing = [item for item in missing if item != "source_machine_readable_repeat_unit_and_periodic_connections"]
        energy_reviews = list(reviews)
        energy_claims = set(mandatory_claims)
        project_used = False
        if not source_chem:
            if project_chem:
                project_used = True
                energy_claims.update(project_chem_claims)
                if not project_chem_reviewed:
                    energy_reviews.append("project_reference_chemical_model_and_mapping")
            else:
                energy_missing.append("machine_readable_repeat_unit_and_periodic_connections")
        if not source_setting and normalized_setting:
            energy_missing = [item for item in energy_missing if item != "explicit_setting_alignment"]
        energy_conflicts = ["unresolved_mandatory_input_conflict"] if context.has_unresolved_conflict(energy_claims) else []
        if energy_missing or energy_conflicts:
            energy_status = "not_ready"
        elif energy_reviews or finite_input_branch or project_used:
            energy_status = "conditionally_ready"
        else:
            energy_status = "ready"
        if project_used:
            energy_basis = "project_reference_used"
        elif normalized_setting and not source_setting:
            energy_basis = "source_plus_normalized"
        else:
            energy_basis = "source_report_only"
        assessments.append(_assessment(
            "csp_energy_search_ready", energy_status, energy_basis, state_id,
            energy_missing, energy_reviews, energy_conflicts
        ))

        diffraction_missing = list(energy_missing)
        diffraction_reviews = list(energy_reviews)
        dataset, dataset_reviewed, digitized, dataset_claims = _dataset_for_state(context, state_id)
        if not dataset:
            diffraction_missing.append("compatible_quantitative_diffraction_dataset_with_context")
        elif not dataset_reviewed:
            diffraction_reviews.append("target_diffraction_dataset")
        diffraction_claims = energy_claims | dataset_claims
        diffraction_conflicts = (
            ["unresolved_mandatory_or_dataset_conflict"]
            if context.has_unresolved_conflict(diffraction_claims)
            else list(energy_conflicts)
        )
        if energy_status == "not_ready" or diffraction_missing or diffraction_conflicts:
            diffraction_status = "not_ready"
        elif energy_status == "conditionally_ready" or diffraction_reviews or digitized:
            diffraction_status = "conditionally_ready"
        else:
            diffraction_status = "ready"
        assessments.append(_assessment(
            "csp_diffraction_guided_ready", diffraction_status, energy_basis, state_id,
            diffraction_missing, diffraction_reviews, diffraction_conflicts
        ))

    semantic = semantic_findings(record, check_embedded_assessments=False)
    for assessment in assessments:
        assessment_type = assessment["assessment_type"]
        blockers = [
            item for item in semantic
            if assessment_type in SEMANTIC_RULES[item["rule_id"]].get("blocks_dimensions", [])
        ]
        assessment["blocking_rule_ids"] = sorted({item["rule_id"] for item in blockers})
        if any(item["severity"] in {"fatal", "error"} for item in blockers):
            assessment["status"] = "not_ready"
        elif blockers and assessment["status"] == "ready":
            assessment["status"] = "conditionally_ready"
        if blockers:
            assessment["review_required_items"] = sorted(set(
                assessment["review_required_items"]
                + [f"semantic_rule:{item['rule_id']}" for item in blockers]
            ))
    return assessments


def _coverage_item_state(source: dict[str, Any], category: str) -> str:
    coverage = source.get("coverage", {}).get(category, {})
    progress = coverage.get("extraction_progress")
    availability = coverage.get("source_availability")
    if progress in {"not_started", "partially_extracted"}:
        return "not_yet_extracted"
    return {
        "not_reported": "source_not_reported",
        "unavailable": "source_unavailable",
        "illegible": "illegible",
        "ambiguous_in_source": "ambiguous_in_source",
        "conflicting_in_source": "conflicting_in_source",
        "not_applicable": "not_applicable",
    }.get(availability, "source_not_reported")


def refinement_reproducibility(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Conservatively assess each source-reported refinement as its own target."""
    context = _RecordContext(record)
    refinements = context.source.get("refinements", [])
    profile_id = "urn:polycryst:profile:refinement-reproducibility:1.0.0"
    if not refinements:
        progress = context.source.get("coverage", {}).get("refinement", {}).get("extraction_progress")
        status = "not_evaluated" if progress in {"not_started", "partially_extracted"} else "not_applicable"
        return [{
            "assessment_type": "refinement_reproducibility",
            "profile_id": profile_id,
            "profile_version": "1.0.0",
            "refinement_id": None,
            "phase_state_ids": [],
            "status": status,
            "basis": "source_report_only",
            "check_items": [],
            "available_items": [],
            "missing_items": [],
            "review_required_items": [],
            "conflicting_items": [],
            "blocking_rule_ids": [],
        }]

    semantic = semantic_findings(record, check_embedded_assessments=False)
    assessments: list[dict[str, Any]] = []
    for refinement in refinements:
        refinement_id = refinement.get("refinement_id")
        states = [item for item in refinement.get("phase_state_ids", []) if isinstance(item, str)]
        check_items: list[dict[str, str]] = []
        available: list[str] = []
        missing: list[str] = []
        reviews: list[str] = []
        conflicts: list[str] = []
        critical_missing: set[str] = set()

        def add_item(
            code: str,
            present: bool,
            *,
            critical: bool = False,
            reviewed: bool = True,
            category: str = "refinement",
            detail: str = "",
        ) -> None:
            if present and reviewed:
                state = "available"
                available.append(code)
            elif present:
                state = "review_required"
                reviews.append(code)
                if critical:
                    critical_missing.add(code)
            else:
                state = _coverage_item_state(context.source, category)
                missing.append(f"{code}:{state}")
                if critical and state != "not_applicable":
                    critical_missing.add(code)
            check_items.append({"code": code, "state": state, "detail": detail})

        if refinement.get("status") == "method_only":
            assessments.append({
                "assessment_type": "refinement_reproducibility",
                "profile_id": profile_id,
                "profile_version": "1.0.0",
                "refinement_id": refinement_id,
                "phase_state_ids": states,
                "status": "not_applicable",
                "basis": "source_report_only",
                "check_items": [{
                    "code": "refinement_outcome", "state": "not_applicable",
                    "detail": "The source records a method only, not a refinement outcome."
                }],
                "available_items": [], "missing_items": [], "review_required_items": [],
                "conflicting_items": [], "blocking_rule_ids": [],
            })
            continue

        states_resolve = bool(states) and all(item in context.states for item in states)
        add_item("sample_and_phase_state", states_resolve, critical=True, category="phases")

        identity_ok = True
        identity_reviewed = True
        target_claims = context.claims_in(refinement) | {
            item for item in refinement.get("status_basis_claim_ids", []) if isinstance(item, str)
        }
        for state_id in states:
            polymer_ids = _phase_polymer_ids(context, state_id)
            present, reviewed, claims = _source_identity(context, polymer_ids)
            identity_ok = identity_ok and present
            identity_reviewed = identity_reviewed and reviewed
            target_claims.update(claims)
        add_item(
            "polymer_identity", bool(states) and identity_ok,
            critical=True, reviewed=identity_reviewed, category="polymer_identity"
        )

        content_ok = True
        for state_id in states:
            state = context.states.get(state_id, {})
            content_ok = content_ok and bool(
                state.get("crystal_components")
                or state.get("reported_crystal_formula")
                or any(
                    cell.get("phase_state_id") == state_id and _numeric_value(cell.get("z_value")) is not None
                    for cell in context.source.get("unit_cells", [])
                )
                or any(
                    feature.get("phase_state_id") == state_id
                    and _numeric_value(feature.get("chains_per_unit_cell")) is not None
                    for feature in context.source.get("polymer_crystal_features", [])
                )
            )
        add_item("composition_and_crystal_content", bool(states) and content_ok, category="phases")

        datasets = [context.datasets.get(item) for item in refinement.get("input_dataset_ids", [])]
        datasets_ok = bool(datasets) and all(
            isinstance(dataset, dict)
            and _quantitative_dataset(context, dataset)
            and bool(set(states).intersection(dataset.get("phase_state_ids", [])))
            for dataset in datasets
        )
        add_item("input_dataset", datasets_ok, critical=True, category="diffraction")

        linked_datasets = [item for item in datasets if isinstance(item, dict)]
        linked_experiments = [context.experiments.get(item.get("experiment_id")) for item in linked_datasets]
        experiment_ok = bool(linked_experiments) and all(
            isinstance(experiment, dict)
            and experiment.get("probe")
            and bool(set(states).intersection(experiment.get("phase_state_ids", [])))
            and isinstance(experiment.get("geometry") or experiment.get("measurement_method"), dict)
            for experiment in linked_experiments
        )
        experiment_values = [
            experiment.get("geometry") or experiment.get("measurement_method")
            for experiment in linked_experiments if isinstance(experiment, dict)
        ]
        experiment_reviewed = experiment_ok and all(
            context.value_is_human_verified(value) for value in experiment_values
        )
        for experiment in linked_experiments:
            if isinstance(experiment, dict):
                target_claims.update(context.claims_in(experiment))
        add_item(
            "experiment_identity", experiment_ok,
            critical=True, reviewed=experiment_reviewed, category="diffraction"
        )

        radiation_required = any(
            dataset.get("position_axis") == "two_theta"
            or any(_numeric_value(reflection.get("two_theta")) is not None for reflection in dataset.get("reflections", []))
            for dataset in linked_datasets
        )
        if radiation_required:
            radiation_values = [
                experiment.get("wavelength") or experiment.get("energy")
                for experiment in linked_experiments if isinstance(experiment, dict)
            ]
            radiation_ok = bool(radiation_values) and len(radiation_values) == len(linked_experiments) and all(
                isinstance(value, dict) for value in radiation_values
            )
            radiation_reviewed = radiation_ok and all(
                context.value_is_human_verified(value) for value in radiation_values
            )
            add_item(
                "radiation_context", radiation_ok,
                critical=True, reviewed=radiation_reviewed, category="diffraction"
            )
        else:
            check_items.append({
                "code": "radiation_context", "state": "not_applicable",
                "detail": "The linked observations do not require wavelength/energy to interpret their recorded coordinate basis."
            })
        reduction_ok = bool(datasets) and all(
            isinstance(dataset, dict)
            and (dataset.get("data_reduction_description") or dataset.get("excluded_regions"))
            for dataset in datasets
        )
        add_item("data_reduction_and_exclusions", reduction_ok, category="diffraction")

        cells_ok = True
        cells_reviewed = True
        symmetries_ok = True
        symmetries_reviewed = True
        for state_id in states:
            cell_results = []
            for cell in context.source.get("unit_cells", []):
                if cell.get("phase_state_id") != state_id or cell.get("author_disposition") not in {"accepted", "preferred"}:
                    continue
                path_missing, path_review, claims = _cell_path_checks(context, cell, state_id)
                cell_results.append((not path_missing, not path_review, claims))
            cells_ok = cells_ok and any(result[0] for result in cell_results)
            cells_reviewed = cells_reviewed and any(result[0] and result[1] for result in cell_results)
            for _, _, claims in cell_results:
                target_claims.update(claims)
            symmetry, reviewed, _, claims = _symmetry_for_state(context, state_id)
            symmetries_ok = symmetries_ok and symmetry is not None
            symmetries_reviewed = symmetries_reviewed and reviewed
            target_claims.update(claims)
        add_item("unit_cell", bool(states) and cells_ok, critical=True, reviewed=cells_reviewed, category="unit_cell")
        add_item("symmetry", bool(states) and symmetries_ok, critical=True, reviewed=symmetries_reviewed, category="symmetry")

        refinement_type = refinement.get("refinement_type")
        atomic_model_required = refinement_type not in {"pawley", "le_bail", "whole_pattern"}
        output_ids = set(refinement.get("output_model_ids", []))
        for phase_result in refinement.get("phase_specific_results", []):
            output_ids.update(phase_result.get("output_model_ids", []))
        models = [context.models[model_id] for model_id in output_ids if model_id in context.models]
        models_ok = bool(output_ids) and len(models) == len(output_ids) and all(
            model.get("phase_state_id") in states for model in models
        )
        model_reviewed = all(
            context.basis_is_human_verified(model.get("status_basis_claim_ids"))
            for model in models
        ) if models else False
        for model in models:
            target_claims.update(context.claims_in(model))
            target_claims.update(model.get("status_basis_claim_ids", []))
        if atomic_model_required:
            add_item(
                "output_model", models_ok,
                critical=True, reviewed=model_reviewed, category="structure_models"
            )
            coordinates_ok = models_ok and all(
                bool(model.get("atom_sites") or model.get("artifact_ids"))
                and model.get("coordinate_type") != "unknown"
                and model.get("coordinate_scope") != "unknown"
                for model in models
            )
            add_item(
                "atomic_coordinates", coordinates_ok,
                critical=True, reviewed=model_reviewed, category="structure_models"
            )
            occupancy_ok = bool(models) and all(
                model.get("atom_sites")
                and all("occupancy" in site for site in model.get("atom_sites", []))
                for model in models
            )
            add_item("occupancy_and_disorder", occupancy_ok, category="structure_models")
            adp_ok = bool(models) and all(
                model.get("atom_sites")
                and all("adp" in site for site in model.get("atom_sites", []))
                for model in models
            )
            add_item("atomic_displacement", adp_ok, category="structure_models")
            periodic_ok = bool(models) and all(
                model.get("bonds") and model.get("periodic_bonds")
                and model.get("source_chemical_representation_ids")
                for model in models
            )
            add_item("polymer_periodic_connectivity", periodic_ok, category="structure_models")
        else:
            for code in (
                "output_model", "atomic_coordinates", "occupancy_and_disorder", "atomic_displacement",
                "polymer_periodic_connectivity"
            ):
                check_items.append({
                    "code": code, "state": "not_applicable",
                    "detail": "The declared profile-only refinement type does not require an atomic structure model."
                })

        aligned = bool(states) and bool(linked_datasets)
        aligned = aligned and all(
            bool(set(dataset.get("phase_state_ids", [])).intersection(states))
            for dataset in linked_datasets
        )
        if models:
            aligned = aligned and all(
                model.get("phase_state_id") in states
                and (not model.get("unit_cell_id") or model.get("unit_cell_id") in context.cells)
                and (not model.get("symmetry_id") or model.get("symmetry_id") in context.symmetries)
                for model in models
            )
        add_item("dataset_cell_model_alignment", aligned, critical=True, category="diffraction")

        method_ok = isinstance(refinement.get("reported_method"), dict)
        method_reviewed = method_ok and context.value_is_human_verified(refinement.get("reported_method"))
        status_reviewed = context.basis_is_human_verified(refinement.get("status_basis_claim_ids"))
        objective_ok = method_ok and (
            isinstance(refinement.get("target_function"), dict)
            or refinement_type not in {"coordinate_refinement", "energy_minimization", "combined", "other"}
        )
        add_item(
            "method_and_objective", objective_ok,
            critical=True, reviewed=method_reviewed and status_reviewed, category="refinement"
        )
        software = refinement.get("software", [])
        software_ok = bool(software) and all(item.get("name") and item.get("version") for item in software)
        add_item("software", software_ok, category="refinement")
        add_item(
            "parameters_and_sequence",
            bool(refinement.get("refined_parameters") or refinement.get("refinement_sequence")),
            category="refinement"
        )
        add_item(
            "restraints_constraints_and_hydrogen",
            bool(refinement.get("restraints_and_constraints") or refinement.get("hydrogen_treatment")),
            category="refinement"
        )
        add_item(
            "weighting_and_counts",
            bool(refinement.get("weighting_scheme"))
            and bool(refinement.get("observation_count"))
            and bool(refinement.get("refined_parameter_count")),
            category="refinement"
        )

        powder_profile_applicable = refinement_type in {
            "rietveld", "whole_pattern", "pawley", "le_bail", "fiber_least_squares", "combined", "other"
        }
        if powder_profile_applicable:
            add_item(
                "powder_fiber_profile_models",
                bool(refinement.get("profile_function") and refinement.get("background_model")),
                category="refinement"
            )
        else:
            check_items.append({
                "code": "powder_fiber_profile_models", "state": "not_applicable",
                "detail": "This refinement is not a powder/fiber-profile or combined method."
            })
        if len(states) > 1:
            represented_states = {
                result.get("phase_state_id") for result in refinement.get("phase_specific_results", [])
            }
            add_item("multiphase_allocation", set(states) <= represented_states, critical=True, category="refinement")
        else:
            check_items.append({
                "code": "multiphase_allocation", "state": "not_applicable",
                "detail": "Only one phase state is linked to this refinement."
            })
        if refinement_type == "single_crystal_least_squares":
            add_item(
                "single_crystal_observation_basis",
                bool(refinement.get("structure_factor_basis") and refinement.get("weighting_scheme")),
                category="refinement"
            )
        else:
            check_items.append({
                "code": "single_crystal_observation_basis", "state": "not_applicable",
                "detail": "This is not a single-crystal least-squares refinement."
            })
        coordinate_objective_applicable = refinement_type in {
            "coordinate_refinement", "energy_minimization", "combined", "other"
        }
        if coordinate_objective_applicable:
            add_item(
                "coordinate_or_energy_objective",
                bool(refinement.get("target_function") and refinement.get("convergence_or_failure_description")),
                category="refinement"
            )
        else:
            check_items.append({
                "code": "coordinate_or_energy_objective", "state": "not_applicable",
                "detail": "This refinement does not use a coordinate/energy or combined objective."
            })

        fit_values = [
            value for _, value in walk(refinement.get("fit_statistics", {}))
            if isinstance(value, dict) and _numeric_value(value) is not None
        ]
        fit_reviewed = bool(fit_values) and all(context.value_is_human_verified(value) for value in fit_values)
        add_item("fit_statistics", bool(fit_values), critical=True, reviewed=fit_reviewed, category="refinement")
        comparison_ok = any(
            any(point.get("calculated") for point in dataset.get("profile_points", []))
            or any(
                reflection.get("intensity_calculated")
                or reflection.get("f_calculated")
                or reflection.get("f_squared_calculated")
                for reflection in dataset.get("reflections", [])
            )
            for dataset in [item for item in datasets if isinstance(item, dict)]
        )
        add_item("observed_calculated_comparison", comparison_ok, category="diffraction")

        chemical_rule_ids = {"PCX-MOD-007", "PCX-MOD-008", "PCX-MOD-010", "PCX-MOD-011", "PCX-MOD-012"}
        chemical_findings = [item for item in semantic if item["rule_id"] in chemical_rule_ids]
        chemical_present = (not atomic_model_required) or bool(models)
        chemical_reviewed = not any(
            item["severity"] in {"fatal", "error", "review_required"} for item in chemical_findings
        )
        add_item(
            "chemical_geometric_validation", chemical_present,
            critical=atomic_model_required, reviewed=chemical_reviewed, category="structure_models"
        )

        uncertainty_nodes = list(models) + linked_datasets + [refinement]
        uncertainty_present = any(
            path and path[-1] == "scientific_uncertainty"
            for node in uncertainty_nodes for path, _ in walk(node)
        )
        add_item("uncertainties", uncertainty_present, category="refinement")

        field_evidence_present = bool(target_claims)
        field_evidence_reviewed = field_evidence_present and all(
            context.claim_is_human_verified(claim_id) for claim_id in target_claims
        )
        add_item(
            "field_evidence", field_evidence_present,
            critical=True, reviewed=field_evidence_reviewed, category="refinement"
        )

        machine_data_present = bool(linked_datasets) and all(
            dataset.get("availability") == "inline"
            or bool(dataset.get("artifact_ids"))
            for dataset in linked_datasets
        )
        if atomic_model_required:
            machine_data_present = machine_data_present and bool(models) and all(
                model.get("atom_sites") or model.get("artifact_ids") for model in models
            )
        add_item(
            "machine_readable_or_transcribed_data", machine_data_present,
            critical=True, category="diffraction"
        )

        digitized_targets = [
            item for item in linked_datasets + models
            if item.get("source_origin") == "digitized_from_figure"
            or item.get("capture_origin") == "digitized_from_figure"
        ]
        if digitized_targets:
            digitization_reviewed = all(
                _linked_digitization_reviewed(context, item) for item in digitized_targets
            )
            add_item(
                "digitization_review", True,
                critical=True, reviewed=digitization_reviewed, category="diffraction"
            )
        else:
            check_items.append({
                "code": "digitization_review", "state": "not_applicable",
                "detail": "No linked refinement input or output was captured by figure digitization."
            })

        has_unresolved_conflict = context.has_unresolved_conflict(target_claims)
        if has_unresolved_conflict:
            conflicts.append("unresolved_reconstruction_critical_claim_conflict")
            critical_missing.add("unresolved_conflict")
        add_item(
            "conflicts_and_risk_review", True,
            critical=True, reviewed=not has_unresolved_conflict, category="refinement"
        )
        restricted_claims = [
            claim_id for claim_id in target_claims
            if any(
                context.artifacts.get(context.evidence.get(evidence_id, {}).get("source_artifact_id"), {}).get("availability") == "restricted"
                for evidence_id in context.claims.get(claim_id, {}).get("evidence_span_ids", [])
            )
        ]
        if restricted_claims:
            reviews.append("restricted_source_artifact_access")

        # The profile's own item rule_ids are authoritative.  blocks_dimensions is
        # cross-profile metadata and is intentionally not used as the only filter.
        blockers = [item for item in semantic if item["rule_id"] in REFINEMENT_PROFILE_RULE_IDS]
        blocking_rule_ids = sorted({item["rule_id"] for item in blockers})
        if any(item["severity"] in {"fatal", "error"} for item in blockers):
            critical_missing.add("blocking_semantic_rule")
        elif blockers:
            reviews.extend(f"semantic_rule:{item['rule_id']}" for item in blockers)

        check_by_code: dict[str, dict[str, str]] = {}
        for item in check_items:
            check_by_code.setdefault(item["code"], item)
        for code in REFINEMENT_PROFILE_ITEM_CODES:
            if code not in check_by_code:
                fallback = {
                    "code": code,
                    "state": "review_required",
                    "detail": "The automated validator cannot determine this profile item conservatively; human review is required.",
                }
                check_by_code[code] = fallback
                reviews.append(code)
        check_items = [check_by_code[code] for code in REFINEMENT_PROFILE_ITEM_CODES]

        pending_categories = {
            category for category in (
                "polymer_identity", "samples", "phases", "diffraction", "unit_cell",
                "symmetry", "structure_models", "refinement"
            )
            if context.source.get("coverage", {}).get(category, {}).get("extraction_progress")
            in {"not_started", "partially_extracted"}
        }
        if critical_missing:
            status = "not_evaluated" if pending_categories else "not_ready"
        elif refinement.get("status") in {"reported_partial", "ambiguous_in_source"} or missing or reviews or conflicts:
            status = "conditionally_ready"
        elif refinement.get("status") == "reported_failure":
            status = "not_ready"
        else:
            status = "ready"
        assessments.append({
            "assessment_type": "refinement_reproducibility",
            "profile_id": profile_id,
            "profile_version": "1.0.0",
            "refinement_id": refinement_id,
            "phase_state_ids": states,
            "status": status,
            "basis": "source_report_only",
            "check_items": check_items,
            "available_items": sorted(set(available)),
            "missing_items": sorted(set(missing)),
            "review_required_items": sorted(set(reviews)),
            "conflicting_items": sorted(set(conflicts)),
            "blocking_rule_ids": blocking_rule_ids,
        })
    return assessments


def _profile_rule_ids(profile: dict[str, Any]) -> set[str]:
    """Collect every semantic rule explicitly cited by one installed profile."""
    return {
        rule_id
        for _, node in walk(profile)
        if isinstance(node, dict)
        for rule_id in node.get("rule_ids", [])
        if isinstance(rule_id, str)
    }


def _source_fidelity_status(record: dict[str, Any], profile: dict[str, Any]) -> str:
    """Conservatively recompute source-fidelity status without inspecting embedded assessments."""
    profile_rule_ids = _profile_rule_ids(profile) - {"PCX-VAL-001"}
    relevant = [
        item for item in semantic_findings(record, check_embedded_assessments=False)
        if item["rule_id"] in profile_rule_ids
    ]
    if any(item["severity"] in {"fatal", "error"} for item in relevant):
        return "not_ready"

    conflicts = record.get("conflict_sets", [])
    if conflicts:
        acknowledged = all(
            conflict.get("status") == "selection_available"
            and conflict.get("selection", {}).get("selection_status") == "human_confirmed"
            and conflict.get("selection", {}).get("review", {}).get("status") == "human_verified"
            for conflict in conflicts
        )
        if acknowledged and not relevant:
            return "conditionally_ready"
        return "not_ready"

    # The source-fidelity profile permits conditional use only for human-acknowledged
    # source conflicts. Other open warning/review findings therefore remain not ready.
    if relevant:
        return "not_ready"
    return "ready"


def _embedded_assessment_findings(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare stable embedded assessment fields with current installed profiles/results."""
    embedded = record.get("validation_report", {}).get("assessments", [])
    if not embedded:
        return []

    results: list[dict[str, Any]] = []
    minimum_result: dict[str, Any] | None = None
    csp_results: list[dict[str, Any]] | None = None
    refinement_results: list[dict[str, Any]] | None = None
    source_fidelity_status: str | None = None

    for index, assessment in enumerate(embedded):
        problems: list[str] = []
        profile = INSTALLED_PROFILES.get(assessment.get("profile_id"))
        if not profile:
            problems.append("profile_id_does_not_resolve")
        else:
            if assessment.get("profile_version") != profile.get("profile_version"):
                problems.append("profile_version_mismatch")
            if assessment.get("assessment_type") != profile.get("assessment_type"):
                problems.append("assessment_type_mismatch")
            required_fields = profile.get("assessment_output", {}).get("required_fields", [])
            missing_fields = [field for field in required_fields if field not in assessment]
            if missing_fields:
                problems.append("missing_profile_output_fields:" + ",".join(sorted(missing_fields)))

        current: dict[str, Any] | None = None
        assessment_type = assessment.get("assessment_type")
        target_refs = assessment.get("target_refs", [])
        if assessment_type == "source_fidelity" and profile is not None:
            if source_fidelity_status is None:
                source_fidelity_status = _source_fidelity_status(record, profile)
            current = {"status": source_fidelity_status}
        elif assessment_type == "minimum_scope_c":
            if minimum_result is None:
                minimum_result = minimum_scope_c(record)
            current = minimum_result
        elif assessment_type in {
            "csp_source_input_complete", "csp_energy_search_ready", "csp_diffraction_guided_ready"
        }:
            if csp_results is None:
                csp_results = csp_readiness(record)
            state_targets = {
                target.get("local_id") for target in target_refs
                if target.get("entity_type") == "phase_state" and isinstance(target.get("local_id"), str)
            }
            candidates = [
                item for item in csp_results
                if item.get("assessment_type") == assessment_type
                and (not state_targets or item.get("phase_state_id") in state_targets)
            ]
            if len(candidates) == 1:
                current = candidates[0]
        elif assessment_type == "refinement_reproducibility":
            if refinement_results is None:
                refinement_results = refinement_reproducibility(record)
            refinement_targets = {
                target.get("local_id") for target in target_refs
                if target.get("entity_type") == "refinement" and isinstance(target.get("local_id"), str)
            }
            candidates = [
                item for item in refinement_results
                if not refinement_targets or item.get("refinement_id") in refinement_targets
            ]
            if len(candidates) == 1:
                current = candidates[0]

        if current is not None and assessment.get("status") != current.get("status"):
            problems.append(
                f"status_mismatch:embedded={assessment.get('status')},current={current.get('status')}"
            )
        if problems:
            results.append(finding(
                "PCX-VAL-001", "error", ("validation_report", "assessments", index),
                "Embedded assessment does not match its installed profile/current derived result: "
                + "; ".join(problems) + ".",
                "内嵌评价与已安装配置或当前派生结果不一致：" + "；".join(problems) + "。"
            ))
    return results


def validate(record_path: Path, schema: dict[str, Any]) -> dict[str, Any]:
    record = json.loads(record_path.read_text(encoding="utf-8"))
    structural = schema_findings(record, schema)
    semantic = [] if structural else semantic_findings(record)
    return {
        "record_path": str(record_path),
        "schema_valid": not structural,
        "schema_findings": structural,
        "semantic_findings": semantic,
        "minimum_scope_c": minimum_scope_c(record) if not structural else {"status": "not_evaluated"},
        "csp_readiness": csp_readiness(record) if not structural else [],
        "refinement_reproducibility": refinement_reproducibility(record) if not structural else []
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", nargs="+", type=Path)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    args = parser.parse_args()

    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    reports = [validate(path, schema) for path in args.records]
    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    else:
        for report in reports:
            findings = report["schema_findings"] + report["semantic_findings"]
            print(f"{report['record_path']}: {'PASS' if not findings else 'ISSUES'}")
            for item in findings:
                print(f"  {item['severity']} {item['rule_id']} {item['json_pointer']}: {item['message']}")
            print(f"  minimum_scope_c={report['minimum_scope_c']['status']}")
            for item in report["csp_readiness"]:
                print(f"  {item['assessment_type']}={item['status']}")
            for item in report["refinement_reproducibility"]:
                target = item.get("refinement_id") or "record"
                print(f"  refinement_reproducibility[{target}]={item['status']}")

    blocking = any(
        item["severity"] in {"fatal", "error"}
        for report in reports
        for item in report["schema_findings"] + report["semantic_findings"]
    )
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
