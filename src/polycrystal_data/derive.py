"""把 Tashiro 文献提取记录转换为正式派生记录。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .converters.polycryst_v1 import convert_polycryst_v1_record
from .models import (
    Assumption,
    AtomSite,
    Availability,
    CellContents,
    CellParameters,
    ConnectionPort,
    CoordinateQuality,
    CoordinateScope,
    CoordinateSet,
    CrystalRepresentation,
    DataRole,
    DataUsageItem,
    DerivationEvent,
    DerivedRecord,
    DiffractionDataset,
    Experiment,
    GeometryParameter,
    NormalizedData,
    PolymerDefinition,
    PolymerPeriodicity,
    ProcessingRecord,
    RawSourceBundle,
    Reflection,
    RepeatAtom,
    RepeatBond,
    RepeatUnitGraph,
    RepresentationKind,
    SourceReference,
    SpaceGroup,
    WorkflowMode,
    empty_results,
)
from .provenance import snapshot_file
from .validation import recommend_route, run_three_level_validation


def _source(path: str, location: str, claim_ids: list[str] | None = None, confidence: float | None = None) -> SourceReference:
    return SourceReference(
        source_type="upstream_standard_json",
        source_location=f"{path}#{location}",
        claim_ids=claim_ids or [],
        confidence=confidence,
    )


def _legacy_source(path: str, location: str) -> SourceReference:
    return SourceReference(
        source_type="legacy_project_json",
        source_location=f"{path}#{location}",
        confidence=1.0,
    )


def _scope(value: str) -> CoordinateScope:
    return {
        "asymmetric_unit": CoordinateScope.ASYMMETRIC_UNIT,
        "unit_cell": CoordinateScope.FULL_CELL,
        "full_cell": CoordinateScope.FULL_CELL,
        "partial": CoordinateScope.PARTIAL,
        "none": CoordinateScope.NONE,
    }.get(value, CoordinateScope.UNKNOWN)


def _claim_number(item: Any) -> float | None:
    if not isinstance(item, dict):
        return None
    value = item.get("value")
    return float(value) if value is not None else None


def _normalized_adp(atom: dict[str, Any]) -> dict[str, Any] | None:
    adp = atom.get("adp")
    if not isinstance(adp, dict):
        return None
    parameterization = adp.get("parameterization")
    if parameterization == "Uiso":
        return {
            "parameterization": "Uiso",
            "unit": "angstrom^2",
            "uiso": _claim_number(adp.get("isotropic")),
        }
    if parameterization == "Uij":
        return {
            "parameterization": "Uij",
            "unit": "angstrom^2",
            "u11": _claim_number(adp.get("anisotropic_11")),
            "u22": _claim_number(adp.get("anisotropic_22")),
            "u33": _claim_number(adp.get("anisotropic_33")),
            "u12": _claim_number(adp.get("anisotropic_12")),
            "u13": _claim_number(adp.get("anisotropic_13")),
            "u23": _claim_number(adp.get("anisotropic_23")),
            "off_diagonal_status": "not_reported" if adp.get("component_completeness") == "partial" else "reported_or_complete",
        }
    return {"parameterization": parameterization or "unknown", "source_payload": adp}


def _geometry_from_source(raw: dict[str, Any], source_path: str) -> list[GeometryParameter]:
    refinements = raw.get("source_report", {}).get("refinements", [])
    if not refinements:
        return []
    refinement = refinements[0]
    base = "/source_report/refinements/0"
    result: list[GeometryParameter] = []

    for index, item in enumerate(refinement.get("restraints_and_constraints", [])):
        target = item.get("target")
        target_value = item.get("target_value", {})
        value = target_value.get("value")
        if value is None or target not in {"bond_length", "bond_angle", "adp"}:
            continue
        result.append(
            GeometryParameter(
                parameter_id=item.get("item_id", f"constraint_{index}"),
                kind=target,
                atom_or_parameter_refs=item.get("atom_or_parameter_refs", []),
                value=float(value),
                unit=target_value.get("unit", "unknown"),
                refinement_role="fixed",
                data_role=DataRole.REPORTED_CONSTRAINT,
                source=_source(source_path, f"{base}/restraints_and_constraints/{index}"),
            )
        )

    fields = refinement.get("refined_parameters", {}).get("parsed_fields", {})
    for name, item in fields.get("bond_lengths_angstrom", {}).items():
        if item.get("fixed"):
            continue
        result.append(
            GeometryParameter(
                parameter_id=f"refined_bond_{name}",
                kind="bond_length",
                atom_or_parameter_refs=[name],
                value=float(item["value"]),
                unit="angstrom",
                uncertainty=item.get("uncertainty"),
                refinement_role="refined_final",
                data_role=DataRole.REFINED_MODEL_PARAMETER,
                source=_source(source_path, f"{base}/refined_parameters/parsed_fields/bond_lengths_angstrom/{name}"),
            )
        )
    for name, item in fields.get("bond_angles_degree", {}).items():
        if item.get("fixed"):
            continue
        result.append(
            GeometryParameter(
                parameter_id=f"refined_angle_{name}",
                kind="bond_angle",
                atom_or_parameter_refs=[name],
                value=float(item["value"]),
                unit="degree",
                uncertainty=item.get("uncertainty"),
                refinement_role="refined_final",
                data_role=DataRole.REFINED_MODEL_PARAMETER,
                source=_source(source_path, f"{base}/refined_parameters/parsed_fields/bond_angles_degree/{name}"),
            )
        )
    if fields.get("chain_setting_angle_degree") is not None:
        result.append(
            GeometryParameter(
                parameter_id="refined_chain_setting_angle",
                kind="setting_angle",
                atom_or_parameter_refs=["chain_plane", "b_axis"],
                value=float(fields["chain_setting_angle_degree"]),
                unit="degree",
                refinement_role="refined_final",
                data_role=DataRole.REFINED_MODEL_PARAMETER,
                source=_source(source_path, f"{base}/refined_parameters/parsed_fields/chain_setting_angle_degree"),
            )
        )
    return result


def build_tashiro_derived_record(
    source_json: str | Path,
    polymer_definition_json: str | Path,
    output_directory: str | Path,
) -> DerivedRecord:
    """建立记录并冻结两个输入；函数不会修改或覆盖输入文件。"""

    source_path = Path(source_json).resolve(strict=True)
    polymer_path = Path(polymer_definition_json).resolve(strict=True)
    output_dir = Path(output_directory).resolve()
    raw_dir = output_dir / "raw"

    source_artifact = snapshot_file(
        source_path,
        raw_dir,
        artifact_id="raw_tashiro_literature_record",
        role="primary_upstream_json",
    )
    polymer_artifact = snapshot_file(
        polymer_path,
        raw_dir,
        artifact_id="raw_polyethylene_definition",
        role="supplementary_polymer_definition",
    )

    raw = json.loads(source_path.read_text(encoding="utf-8"))
    legacy_polymer = json.loads(polymer_path.read_text(encoding="utf-8"))
    associated_artifacts = []
    source_artifact_info = raw.get("primary_document", {}).get("source_artifact", {})
    relative_artifact = source_artifact_info.get("relative_path")
    if relative_artifact:
        resolved_artifact = (source_path.parent / relative_artifact).resolve()
        if resolved_artifact.exists():
            artifact = snapshot_file(
                resolved_artifact,
                raw_dir,
                artifact_id=source_artifact_info.get("artifact_id", "raw_primary_document"),
                role=source_artifact_info.get("role", "primary_document"),
            )
            expected_hash = source_artifact_info.get("sha256")
            if expected_hash and artifact.sha256.upper() != expected_hash.upper():
                raise ValueError("上游 JSON 登记的原文附件哈希与实际文件不一致，拒绝继续。")
            associated_artifacts.append(artifact)
    case = convert_polycryst_v1_record(source_path)
    source_case = case["representations"]["source"]
    case_cell = source_case["cell"]
    case_symmetry = source_case["symmetry"]
    raw_models = raw.get("source_report", {}).get("structure_models", [])
    raw_model = next(
        (item for item in raw_models if item.get("model_id") == case["selection"]["structure_model_id"]),
        raw_models[0] if raw_models else {},
    )
    raw_atoms_by_id = {item.get("atom_site_id"): item for item in raw_model.get("atom_sites", [])}

    cell = CellParameters(
        a_angstrom=case_cell["a_angstrom"],
        b_angstrom=case_cell["b_angstrom"],
        c_angstrom=case_cell["c_angstrom"],
        alpha_deg=case_cell["alpha_deg"],
        beta_deg=case_cell["beta_deg"],
        gamma_deg=case_cell["gamma_deg"],
        crystal_system=case_cell.get("crystal_system"),
    )
    sg = SpaceGroup(
        number=case_symmetry.get("it_number") or 62,
        hm_symbol=case_symmetry.get("hm_symbol"),
        hall_symbol=case_symmetry.get("hall_symbol"),
        setting=case_symmetry.get("setting") or "source Pnam setting; origin pending verification",
        origin_choice=case_symmetry.get("origin_choice"),
        operations=[],
        operation_source="missing",
        systematic_absences=[
            "0kl: k+l=2n",
            "h0l: h=2n",
            "h00: h=2n",
            "0k0: k=2n",
            "00l: l=2n",
        ],
        sources=[_source(str(source_path), "/source_report/symmetry_assignments/0")],
    )
    atoms = [
        AtomSite(
            atom_site_id=item["atom_site_id"],
            label=item["label"],
            element=item["element"],
            fractional_xyz=tuple(item["fractional_xyz"]),
            occupancy=item.get("occupancy"),
            adp=_normalized_adp(raw_atoms_by_id.get(item["atom_site_id"], {})),
            source=_source(str(source_path), item["source_refs"][0]["json_pointer"]),
        )
        for item in source_case["atoms"]
    ]
    coordinates = CoordinateSet(
        scope=_scope(source_case["coordinate_scope"]),
        quality=CoordinateQuality.REPORTED,
        atoms=atoms,
        missing_information="unknown_occupancy" if any(atom.occupancy is None for atom in atoms) else "none",
    )

    polymer = PolymerDefinition(
        polymer_id=legacy_polymer["polymer_id"],
        name=legacy_polymer["polymer_name"],
        repeat_unit_graph=RepeatUnitGraph(
            graph_id="pe_C2H4_explicit_v1",
            formula="C2H4",
            atoms=[
                RepeatAtom(atom_id="C1", element="C"),
                RepeatAtom(atom_id="C2", element="C"),
                RepeatAtom(atom_id="H11", element="H"),
                RepeatAtom(atom_id="H12", element="H"),
                RepeatAtom(atom_id="H21", element="H"),
                RepeatAtom(atom_id="H22", element="H"),
            ],
            bonds=[
                RepeatBond(atom1_id="C1", atom2_id="C2", order=1),
                RepeatBond(atom1_id="C1", atom2_id="H11", order=1),
                RepeatBond(atom1_id="C1", atom2_id="H12", order=1),
                RepeatBond(atom1_id="C2", atom2_id="H21", order=1),
                RepeatBond(atom1_id="C2", atom2_id="H22", order=1),
            ],
            connection_ports=[
                ConnectionPort(label="head", atom_id="C1", connects_to_port="tail", bond_order=1),
                ConnectionPort(label="tail", atom_id="C2", connects_to_port="head", bond_order=1),
            ],
            net_charge=0,
            source=_legacy_source(str(polymer_path), "/repeat_unit"),
        ),
        sequence_rule="homopolymer",
        regioregularity="head_to_tail",
        tacticity="not_applicable",
        target_conformation="all_trans_planar_zigzag",
        key_torsions_deg=[180.0],
        periodicity=PolymerPeriodicity(
            source_chain_axis="c",
            translation_angstrom=2.545,
            constitutional_repeats_per_translation=1,
            source=_legacy_source(str(polymer_path), "/chain_conformation"),
        ),
        net_charge_per_translation=0,
    )

    diffraction: list[DiffractionDataset] = []
    for dataset in case["diffraction_inputs"]:
        kind = dataset["kind"]
        if kind == "two_dimensional_source_only":
            kind = "two_dimensional_image"
        reflections = [
            Reflection(
                reflection_id=item["datum_id"],
                h=item["h"],
                k=item["k"],
                l=item["l"],
                d_angstrom=item.get("d_angstrom"),
                f_observed=item.get("f_observed"),
                i_observed=item.get("i_observed"),
                f_calculated_reported=item.get("reported_f_calculated"),
                overlap_group=item.get("overlap_group"),
            )
            for item in dataset.get("reflections", [])
        ]
        diffraction.append(
            DiffractionDataset(
                dataset_id=dataset["source_dataset_id"],
                kind=kind,
                role=DataRole.EXPERIMENTAL_OBSERVATION,
                wavelength_angstrom=dataset.get("wavelength_angstrom"),
                radiation=dataset.get("radiation"),
                reflections=reflections,
                profile_points=[(item["position"], item["intensity"]) for item in dataset.get("profile_points", [])],
                peaks=dataset.get("peaks", []),
                preferred_orientation_corrected=None,
                source=_source(str(source_path), dataset["source_refs"][0]["json_pointer"]),
            )
        )

    source_representation = CrystalRepresentation(
        representation_id="tashiro_source_pnam_asu",
        kind=RepresentationKind.SOURCE,
        availability=Availability.AVAILABLE,
        cell=cell,
        space_group=sg,
        coordinates=coordinates,
        chain_axis="c",
        note="保留原文 Pnam setting；三个 90° 角由正交晶系约束补全。",
    )
    standard_representation = CrystalRepresentation(
        representation_id="tashiro_standard_pending",
        kind=RepresentationKind.STANDARD,
        availability=Availability.PENDING,
        note="必须由后续 Gemmi/spglib 阶段生成，不能只把 Pnam 改名为 Pnma。",
    )
    working_representation = CrystalRepresentation(
        representation_id="tashiro_working_c_pending",
        kind=RepresentationKind.WORKING,
        availability=Availability.PENDING,
        chain_axis="c",
        note="本例原链轴已为 c，但仍需在空间群操作核验后登记恒等或非恒等可逆变换。",
    )

    normalized = NormalizedData(
        polymer=polymer,
        experiment=Experiment(
            experiment_id="experiment_pe_fiber_xray",
            sample_form="ultradrawn fiber bundle",
            measurement_geometry="fiber diffraction; rotation about draw axis",
            datasets=diffraction,
        ),
        cell_contents=CellContents(
            z_value=4,
            z_reference_formula="CH2",
            chains_per_cell=2,
            z_reference_units_per_chain_period=2,
            constitutional_repeats_per_chain_period=1,
            status="assumed",
            sources=[_source(str(source_path), "/derivation_layer/derivation_events")],
        ),
        geometry_parameters=_geometry_from_source(raw, str(source_path)),
        source_representation=source_representation,
        standard_crystallographic_representation=standard_representation,
        polymer_working_representation=working_representation,
    )

    processing = ProcessingRecord(
        derivations=[
            DerivationEvent(
                derivation_id="derive_orthorhombic_angles",
                event_type="cell_metric_completion",
                input_paths=["normalized.source_representation.cell.crystal_system"],
                output_paths=[
                    "normalized.source_representation.cell.alpha_deg",
                    "normalized.source_representation.cell.beta_deg",
                    "normalized.source_representation.cell.gamma_deg",
                ],
                rule_id="CRYSTAL_SYSTEM_ORTHORHOMBIC_ANGLES_V1",
                method="正交晶系严格规定 alpha=beta=gamma=90°。",
                automatically_applied=True,
            ),
            DerivationEvent(
                derivation_id="migrate_pe_repeat_graph",
                event_type="legacy_polymer_definition_migration",
                input_paths=[str(polymer_path) + "#/repeat_unit"],
                output_paths=["normalized.polymer.repeat_unit_graph"],
                rule_id="MAPPED_SMILES_PE_TO_EXPLICIT_GRAPH_V1",
                method="将已确认的 [*:1]CC[*:2] 与 C2H4 显式化为原子、键和连接端口。",
                automatically_applied=True,
            ),
        ],
        assumptions=[
            Assumption(
                assumption_id="full_occupancy_pending_confirmation",
                parameter="reported ASU atom occupancies",
                value=1.0,
                reason="原始记录未逐原子报告占有率；不确认就不能建立确定原子模型。",
                source="program_assumption",
                used_as="future_structure_preparation_only",
                allowed_to_vary=False,
                status="proposed",
            ),
            Assumption(
                assumption_id="candidate_cell_contents_pending_symmetry_check",
                parameter="Z/chains_per_cell",
                value={"Z(CH2)": 4, "chains_per_cell": 2},
                reason="来自来源记录的候选推导，须经 Pnam 展开和周期连接核验。",
                source="upstream_derivation_layer",
                used_as="validation_target",
                allowed_to_vary=True,
                status="proposed",
            ),
        ],
        data_usage_manifest=[
            DataUsageItem(field="cell", role=DataRole.EXPERIMENTAL_OBSERVATION, used=True, usage="S0/S1 experimental cell", constraint_type="hard", source_location="source_report.unit_cells[0]"),
            DataUsageItem(field="reported atomic coordinates", role=DataRole.REFINED_MODEL_PARAMETER, used=True, usage="S0 reported structure", constraint_type="none", source_location="source_report.structure_models[0]"),
            DataUsageItem(field="Fobs", role=DataRole.EXPERIMENTAL_OBSERVATION, used=True, usage="diffraction validation", constraint_type="none", source_location="source_report.datasets[0]"),
            DataUsageItem(field="reported Fcalc", role=DataRole.MODEL_DERIVED_QUANTITY, used=True, usage="implementation validation only", constraint_type="none", source_location="source_report.datasets[0]", reason="不是第二套独立实验观测。"),
        ],
    )

    record = DerivedRecord(
        record_id="tashiro_1997_orthorhombic_pe_derived_v1",
        task_id="tashiro_1997_pe_literature_reconstruction",
        workflow_mode=WorkflowMode.LITERATURE_ASSISTED,
        raw_source=RawSourceBundle(
            primary_json=source_artifact,
            supplementary_inputs=[polymer_artifact],
            associated_files=associated_artifacts,
            import_note="原始文件仅复制为按哈希命名的只读快照；规范化和补全全部写入本派生记录。",
        ),
        normalized=normalized,
        processing=processing,
        results=empty_results(source_is_reported=True),
    )
    report = run_three_level_validation(record)
    record.processing.validation = report
    record.processing.route_decision = recommend_route(record, report)
    return record
