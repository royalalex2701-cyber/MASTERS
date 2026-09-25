#!/usr/bin/env python3
"""Assess a PolyCryst v1 record against the missing-information profile.

The evaluator is deliberately conservative.  It checks whether information is
present in the record, recommends permitted recovery methods, and enforces
output labels.  It never copies a derived or external value into source_report
and it does not launch third-party programs automatically.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


PROFILE_DEFAULT = (
    Path(__file__).resolve().parents[1]
    / "rules"
    / "missing_information_recovery_profile_v1.json"
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def path_tokens(expression: str) -> list[tuple[str, bool]]:
    tokens: list[tuple[str, bool]] = []
    for part in expression.strip("/").replace("/", ".").split("."):
        if not part:
            continue
        wildcard = part.endswith("[]") or part.endswith("[*]")
        name = part[:-2] if part.endswith("[]") else part[:-3] if part.endswith("[*]") else part
        tokens.append((name, wildcard))
    return tokens


def resolve_path(root: Any, expression: str) -> list[Any]:
    current = [root]
    for name, wildcard in path_tokens(expression):
        following: list[Any] = []
        for value in current:
            if not isinstance(value, dict) or name not in value:
                continue
            child = value[name]
            if wildcard:
                if isinstance(child, list):
                    following.extend(child)
            else:
                following.append(child)
        current = following
    return current


def is_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (int, float, bool)):
        return True
    if isinstance(value, list):
        return any(is_present(item) for item in value)
    if isinstance(value, dict):
        if value.get("status") == "missing":
            return False
        if "value" in value:
            return is_present(value["value"])
        meaningful = [
            item
            for key, item in value.items()
            if key not in {"claim", "reported_text", "review", "notes", "note"}
        ]
        return any(is_present(item) for item in meaningful)
    return False


def expression_present(record: dict[str, Any], expression: str) -> bool:
    return any(is_present(value) for value in resolve_path(record, expression))


def rule_is_present(record: dict[str, Any], rule: dict[str, Any]) -> tuple[bool, dict[str, bool]]:
    results = {path: expression_present(record, path) for path in rule["v1_paths"]}
    mode = rule.get("detection", "any_path_present")
    if mode == "all_paths_present":
        return all(results.values()), results
    if mode == "any_path_present":
        return any(results.values()), results
    raise ValueError(f"Unsupported detection mode {mode!r} in {rule['item_id']}")


def any_reflection_data(record: dict[str, Any]) -> bool:
    paths = [
        "source_report.datasets[].reflections[].intensity_measured",
        "source_report.datasets[].reflections[].f_measured",
        "source_report.datasets[].reflections[].f_squared_measured",
        "source_report.datasets[].profile_points[]",
    ]
    return any(expression_present(record, path) for path in paths)


def complete_reduced_data(record: dict[str, Any]) -> bool:
    observations = any_reflection_data(record)
    uncertainty_paths = [
        "source_report.datasets[].reflections[].intensity_measured.scientific_uncertainty",
        "source_report.datasets[].reflections[].f_measured.scientific_uncertainty",
        "source_report.datasets[].reflections[].f_squared_measured.scientific_uncertainty",
    ]
    uncertainty = any(expression_present(record, path) for path in uncertainty_paths)
    semantics = expression_present(record, "source_report.datasets[].intensity_semantics")
    completeness = expression_present(record, "source_report.datasets[].completeness")
    return observations and uncertainty and semantics and completeness


def determine_input_grade(record: dict[str, Any]) -> str:
    grade = "I0"
    cell = all(
        expression_present(record, path)
        for path in (
            "source_report.unit_cells[].length_a",
            "source_report.unit_cells[].length_b",
            "source_report.unit_cells[].length_c",
        )
    )
    symmetry = expression_present(
        record, "source_report.symmetry_assignments[].accepted_space_group"
    ) or expression_present(
        record, "source_report.symmetry_assignments[].candidate_space_groups[]"
    )
    coordinates = expression_present(
        record, "source_report.structure_models[].atom_sites[].coordinates"
    )
    chemical = expression_present(
        record, "source_report.polymer_entities[].source_chemical_representations[]"
    ) or expression_present(
        record, "normalization_layer.project_reference_chemical_models[]"
    )
    convention = expression_present(
        record, "source_report.structure_models[].coordinate_type"
    ) and expression_present(
        record, "source_report.structure_models[].coordinate_scope"
    )

    if cell and symmetry:
        grade = "I1"
    if cell and symmetry and coordinates:
        grade = "I2"
    if cell and symmetry and coordinates and chemical and convention:
        grade = "I3"
    if grade == "I3" and any_reflection_data(record):
        grade = "I4a"
    if grade in {"I3", "I4a"} and complete_reduced_data(record):
        grade = "I4b"
    if grade == "I4b":
        complete_metadata = all(
            expression_present(record, path)
            for path in (
                "source_report.diffraction_experiments[].conditions",
                "source_report.diffraction_experiments[].detector",
                "source_report.diffraction_experiments[].calibration",
                "source_report.diffraction_experiments[].data_processing",
                "source_report.refinements[].fit_statistics",
            )
        )
        if complete_metadata:
            grade = "I5"
    return grade


def max_release_profile(grade: str) -> str:
    if grade == "I5":
        return "publication_grade_cif_subject_to_all_validation_gates"
    if grade in {"I4a", "I4b"}:
        return "experimentally_cross_checked_candidate"
    if grade == "I3":
        return "candidate_cif"
    if grade == "I2":
        return "candidate_structure_only"
    if grade == "I1":
        return "indexed_lattice_or_candidate_symmetry"
    return "bibliographic_and_identity_only"


def assess(record: dict[str, Any], profile: dict[str, Any], include_present: bool) -> dict[str, Any]:
    findings = []
    for rule in profile["missing_information_rules"]:
        present, path_results = rule_is_present(record, rule)
        if present and not include_present:
            continue
        findings.append(
            {
                "item_id": rule["item_id"],
                "category": rule["category"],
                "name_zh": rule["name_zh"],
                "status": "available_in_record" if present else "missing_or_incomplete",
                "path_presence": path_results,
                "cif_targets": rule.get("cif_targets", []),
                "primary_tools": rule.get("primary_tools", []),
                "alternative_tools": rule.get("alternative_tools", []),
                "method_zh": rule.get("method_zh"),
                "allowed_outputs": rule.get("allowed_outputs", []),
                "validation_gate": rule.get("validation_gate"),
                "forbidden_claims": rule.get("forbidden_claims", []),
            }
        )

    grade = determine_input_grade(record)
    record_id = record.get("record_metadata", {}).get("record_id", "unknown_record")
    return {
        "assessment_profile_id": profile["profile_id"],
        "assessment_profile_version": profile["profile_version"],
        "scope_constraints": profile["scope_constraints"],
        "record_id": record_id,
        "input_grade": grade,
        "maximum_allowed_release": max_release_profile(grade),
        "source_report_mutation_allowed": False,
        "missing_or_incomplete_count": sum(
            item["status"] == "missing_or_incomplete" for item in findings
        ),
        "available_count": sum(item["status"] == "available_in_record" for item in findings),
        "findings": findings,
    }


def validate_profile(profile: dict[str, Any]) -> None:
    required = {
        "profile_id",
        "profile_version",
        "compatible_record_schema",
        "scope_constraints",
        "policy",
        "input_grades",
        "output_statuses",
        "tool_catalog",
        "validation_gates",
        "missing_information_rules",
        "release_profiles",
    }
    missing = sorted(required - profile.keys())
    if missing:
        raise ValueError(f"Profile is missing keys: {', '.join(missing)}")
    ids = [rule["item_id"] for rule in profile["missing_information_rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate item_id in missing-information profile")
    tool_ids = set(profile["tool_catalog"])
    gate_ids = {gate["gate_id"] for gate in profile["validation_gates"]}
    for rule in profile["missing_information_rules"]:
        for tool in rule.get("primary_tools", []) + rule.get("alternative_tools", []):
            if tool not in tool_ids:
                raise ValueError(f"Unknown tool {tool!r} in {rule['item_id']}")
        if rule.get("validation_gate") not in gate_ids:
            raise ValueError(f"Unknown validation gate in {rule['item_id']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Assess missing information in a PolyCryst v1 record."
    )
    parser.add_argument("record", type=Path, help="PolyCryst v1 record JSON")
    parser.add_argument("--profile", type=Path, default=PROFILE_DEFAULT)
    parser.add_argument("--output", type=Path, help="Optional output JSON path")
    parser.add_argument(
        "--include-present", action="store_true", help="Include fields already present"
    )
    args = parser.parse_args()

    profile = load_json(args.profile)
    validate_profile(profile)
    record = load_json(args.record)
    result = assess(record, profile, args.include_present)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        # Windows consoles often default to GBK, while crystallographic labels
        # legitimately contain characters such as Å and superscripts.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(rendered, end="")


if __name__ == "__main__":
    main()
