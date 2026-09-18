"""标准 JSON 的 Pydantic 数据模型。

模型只负责回答“数据长什么样、基本类型是否合法”。需要结合多个字段判断的
晶体学和工作流规则放在 :mod:`polycrystal_data.validation` 中，以便所有问题都
能形成统一的三级验证报告，而不是在第一次异常处中断。
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from math import cos, pi, sqrt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


DATA_MODEL_VERSION = "polycrystal-derived-json/1.0.0"
PARSER_VERSION = "polycrystal-data/0.1.0"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class StrictModel(BaseModel):
    """禁止未声明字段，避免拼错字段后被静默忽略。"""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class WorkflowMode(str, Enum):
    LITERATURE_ASSISTED = "literature_assisted_reconstruction"
    UNKNOWN_STRUCTURE = "unknown_structure_solution"
    BLIND_BENCHMARK = "blind_benchmark"


class Severity(str, Enum):
    FATAL = "fatal"
    WARNING = "warning"
    AUTO_COMPLETION = "auto_completion"


class CoordinateScope(str, Enum):
    FULL_CELL = "full_cell"
    ASYMMETRIC_UNIT = "asymmetric_unit"
    PARTIAL = "partial"
    NONE = "none"
    UNKNOWN = "unknown"


class CoordinateQuality(str, Enum):
    REPORTED = "reported"
    APPROXIMATE = "approximate"
    DERIVED = "derived"
    UNKNOWN = "unknown"


class RepresentationKind(str, Enum):
    SOURCE = "source_representation"
    STANDARD = "standard_crystallographic_representation"
    WORKING = "polymer_working_representation"


class Availability(str, Enum):
    AVAILABLE = "available"
    PENDING = "pending"
    NOT_APPLICABLE = "not_applicable"
    FAILED = "failed"


class DataRole(str, Enum):
    EXPERIMENTAL_OBSERVATION = "experimental_observation"
    REPORTED_CONSTRAINT = "reported_constraint"
    REFINED_MODEL_PARAMETER = "refined_model_parameter"
    MODEL_DERIVED_QUANTITY = "model_derived_quantity"
    PROGRAM_ASSUMPTION = "program_assumption"
    DATABASE_COMPLETION = "database_completion"


class StageName(str, Enum):
    S0_REPORTED = "S0_reported"
    S0_GENERATED = "S0_generated"
    S0_AVERAGE = "S0_average"
    S1_FIXED_CELL = "S1_fixed_experimental_cell"
    S2A_TRANSVERSE = "S2a_transverse_relax"
    S2B_FULL = "S2b_full_symmetry_relax"


class SourceReference(StrictModel):
    source_type: str
    source_location: str | None = None
    source_excerpt: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class FileArtifact(StrictModel):
    artifact_id: str
    role: str
    original_path: str
    snapshot_path: str | None = None
    sha256: str = Field(pattern=r"^[A-Fa-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    media_type: str | None = None
    read_only_snapshot: bool = True


class RawSourceBundle(StrictModel):
    primary_json: FileArtifact
    supplementary_inputs: list[FileArtifact] = Field(default_factory=list)
    associated_files: list[FileArtifact] = Field(default_factory=list)
    import_note: str


class ProvenancedValue(StrictModel):
    value: Any
    unit: str | None = None
    uncertainty: float | None = Field(default=None, ge=0)
    role: DataRole
    used_as: str
    sources: list[SourceReference] = Field(default_factory=list)


class CellParameters(StrictModel):
    a_angstrom: float = Field(gt=0)
    b_angstrom: float = Field(gt=0)
    c_angstrom: float = Field(gt=0)
    alpha_deg: float = Field(gt=0, lt=180)
    beta_deg: float = Field(gt=0, lt=180)
    gamma_deg: float = Field(gt=0, lt=180)
    crystal_system: str | None = None
    volume_angstrom3: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def calculate_and_check_volume(self) -> "CellParameters":
        ar, br, gr = (self.alpha_deg * pi / 180, self.beta_deg * pi / 180, self.gamma_deg * pi / 180)
        metric = 1 + 2 * cos(ar) * cos(br) * cos(gr) - cos(ar) ** 2 - cos(br) ** 2 - cos(gr) ** 2
        if metric <= 0:
            raise ValueError("晶胞角度不能形成正体积晶胞")
        calculated = self.a_angstrom * self.b_angstrom * self.c_angstrom * sqrt(metric)
        if self.volume_angstrom3 is None:
            object.__setattr__(self, "volume_angstrom3", calculated)
        return self


class SymmetryOperation(StrictModel):
    operation_id: str
    xyz: str
    rotation: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]] | None = None
    translation: tuple[float, float, float] | None = None


class SpaceGroup(StrictModel):
    number: int | None = Field(default=None, ge=1, le=230)
    hm_symbol: str | None = None
    hall_symbol: str | None = None
    setting: str | None = None
    origin_choice: str | None = None
    operations: list[SymmetryOperation] = Field(default_factory=list)
    operation_source: Literal[
        "provided_unvalidated",
        "provided_and_validated",
        "database_completed",
        "missing",
    ] = "missing"
    systematic_absences: list[str] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)


class RepeatAtom(StrictModel):
    atom_id: str
    element: str = Field(pattern=r"^[A-Z][a-z]?$")
    formal_charge: int = 0
    aromatic: bool = False


class RepeatBond(StrictModel):
    atom1_id: str
    atom2_id: str
    order: float = Field(gt=0, le=3)
    aromatic: bool = False


class ConnectionPort(StrictModel):
    label: Literal["head", "tail", "other"]
    atom_id: str
    connects_to_port: str
    bond_order: float = Field(gt=0, le=3)


class RepeatUnitGraph(StrictModel):
    graph_id: str
    formula: str
    atoms: list[RepeatAtom] = Field(min_length=1)
    bonds: list[RepeatBond] = Field(default_factory=list)
    connection_ports: list[ConnectionPort] = Field(min_length=2)
    net_charge: int = 0
    source: SourceReference

    @model_validator(mode="after")
    def references_existing_atoms(self) -> "RepeatUnitGraph":
        ids = [a.atom_id for a in self.atoms]
        if len(ids) != len(set(ids)):
            raise ValueError("重复单元中的 atom_id 必须唯一")
        known = set(ids)
        missing = {
            atom_id
            for bond in self.bonds
            for atom_id in (bond.atom1_id, bond.atom2_id)
            if atom_id not in known
        }
        missing.update(port.atom_id for port in self.connection_ports if port.atom_id not in known)
        if missing:
            raise ValueError(f"键或连接端口引用了不存在的原子: {sorted(missing)}")
        return self


class PolymerPeriodicity(StrictModel):
    source_chain_axis: str
    canonical_chain_axis: Literal["c"] = "c"
    translation_angstrom: float = Field(gt=0)
    constitutional_repeats_per_translation: float = Field(gt=0)
    screw_rotation_deg: float = 0.0
    source: SourceReference


class PolymerDefinition(StrictModel):
    polymer_id: str
    name: str
    repeat_unit_graph: RepeatUnitGraph
    sequence_rule: str
    regioregularity: str
    tacticity: str
    target_conformation: str | None = None
    key_torsions_deg: list[float] = Field(default_factory=list)
    periodicity: PolymerPeriodicity
    net_charge_per_translation: int = 0


class AtomSite(StrictModel):
    atom_site_id: str
    label: str
    element: str = Field(pattern=r"^[A-Z][a-z]?$")
    fractional_xyz: tuple[float, float, float]
    occupancy: float | None = Field(default=None, gt=0, le=1)
    adp: dict[str, Any] | None = None
    source: SourceReference


class CoordinateSet(StrictModel):
    scope: CoordinateScope
    quality: CoordinateQuality
    coordinate_system: Literal["fractional", "cartesian"] = "fractional"
    atoms: list[AtomSite] = Field(default_factory=list)
    missing_information: Literal[
        "none",
        "missing_H_only",
        "missing_heavy_atoms",
        "noisy_coordinates",
        "unknown_occupancy",
        "unknown",
    ] = "unknown"


class BasisTransform(StrictModel):
    transform_id: str
    parent_representation_id: str
    basis_matrix: tuple[
        tuple[int, int, int],
        tuple[int, int, int],
        tuple[int, int, int],
    ]
    origin_shift_fractional: tuple[float, float, float]
    inverse_basis_matrix: tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        tuple[float, float, float],
    ] | None = None
    transformed_fields: list[str]
    method: str
    software_version: str | None = None


class CrystalRepresentation(StrictModel):
    representation_id: str
    kind: RepresentationKind
    availability: Availability
    cell: CellParameters | None = None
    space_group: SpaceGroup | None = None
    coordinates: CoordinateSet | None = None
    chain_axis: str | None = None
    parent_transform: BasisTransform | None = None
    note: str | None = None


class CellContents(StrictModel):
    z_value: float | None = Field(default=None, gt=0)
    z_reference_formula: str | None = None
    chains_per_cell: int | None = Field(default=None, gt=0)
    z_reference_units_per_chain_period: float | None = Field(default=None, gt=0)
    constitutional_repeats_per_chain_period: float | None = Field(default=None, gt=0)
    status: Literal["reported", "derived", "assumed", "unknown"] = "unknown"
    sources: list[SourceReference] = Field(default_factory=list)


class Reflection(StrictModel):
    reflection_id: str
    h: int
    k: int
    l: int
    d_angstrom: float | None = Field(default=None, gt=0)
    f_observed: float | None = Field(default=None, ge=0)
    i_observed: float | None = Field(default=None, ge=0)
    f_calculated_reported: float | None = Field(default=None, ge=0)
    overlap_group: str | None = None


class DiffractionDataset(StrictModel):
    dataset_id: str
    kind: Literal["hkl_fobs", "hkl_iobs", "full_profile", "peak_list", "two_dimensional_image"]
    role: DataRole
    wavelength_angstrom: float | None = Field(default=None, gt=0)
    radiation: str | None = None
    data_file_artifact_id: str | None = None
    reflections: list[Reflection] = Field(default_factory=list)
    hkl_representation_id: str | None = None
    reflection_sets_by_representation: dict[str, list[Reflection]] = Field(default_factory=dict)
    profile_points: list[tuple[float, float]] = Field(default_factory=list)
    peaks: list[dict[str, Any]] = Field(default_factory=list)
    preferred_orientation_corrected: bool | None = None
    source: SourceReference


class Experiment(StrictModel):
    experiment_id: str
    sample_form: str | None = None
    measurement_geometry: str | None = None
    temperature_K: float | None = Field(default=None, gt=0)
    pressure_GPa: float | None = Field(default=None, ge=0)
    datasets: list[DiffractionDataset] = Field(default_factory=list)


class GeometryParameter(StrictModel):
    parameter_id: str
    kind: Literal["bond_length", "bond_angle", "torsion", "setting_angle", "adp"]
    atom_or_parameter_refs: list[str] = Field(default_factory=list)
    value: float
    unit: str
    uncertainty: float | None = Field(default=None, ge=0)
    refinement_role: Literal["fixed", "restrained", "initial_guess", "refined_final"]
    data_role: DataRole
    source: SourceReference


class NormalizedData(StrictModel):
    polymer: PolymerDefinition | None = None
    experiment: Experiment | None = None
    cell_contents: CellContents = Field(default_factory=CellContents)
    geometry_parameters: list[GeometryParameter] = Field(default_factory=list)
    source_representation: CrystalRepresentation
    standard_crystallographic_representation: CrystalRepresentation
    polymer_working_representation: CrystalRepresentation


class ValidationIssue(StrictModel):
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]+$")
    severity: Severity
    message_zh: str
    field_path: str | None = None
    evidence: list[str] = Field(default_factory=list)
    blocks_progress: bool = False
    suggested_action_zh: str | None = None
    completion_rule: str | None = None
    status: Literal["open", "applied", "acknowledged", "resolved"] = "open"


class ValidationReport(StrictModel):
    validator_version: str = PARSER_VERSION
    checked_at: datetime = Field(default_factory=utc_now)
    issues: list[ValidationIssue] = Field(default_factory=list)
    fatal_count: int = 0
    warning_count: int = 0
    auto_completion_count: int = 0
    can_continue: bool = True

    def refresh_summary(self) -> None:
        self.fatal_count = sum(i.severity == Severity.FATAL for i in self.issues)
        self.warning_count = sum(i.severity == Severity.WARNING for i in self.issues)
        self.auto_completion_count = sum(i.severity == Severity.AUTO_COMPLETION for i in self.issues)
        self.can_continue = not any(i.blocks_progress or i.severity == Severity.FATAL for i in self.issues)


class DerivationEvent(StrictModel):
    derivation_id: str
    event_type: str
    timestamp: datetime = Field(default_factory=utc_now)
    input_paths: list[str]
    output_paths: list[str]
    rule_id: str
    method: str
    software: str = PARSER_VERSION
    database_version: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    automatically_applied: bool
    human_confirmed: bool = False


class Assumption(StrictModel):
    assumption_id: str
    parameter: str
    value: Any
    reason: str
    source: str
    used_as: str
    allowed_to_vary: bool
    alternatives_sampled: list[Any] = Field(default_factory=list)
    status: Literal["proposed", "accepted", "rejected"] = "proposed"
    accepted_by: Literal["human", "program_branch"] | None = None
    acceptance_note: str | None = None


class DataUsageItem(StrictModel):
    field: str
    role: DataRole
    used: bool
    usage: str
    constraint_type: Literal["hard", "soft", "none"]
    source_location: str | None = None
    reason: str | None = None


class PeriodicBond(StrictModel):
    bond_id: str
    atom1_id: str
    atom2_id: str
    cell_translation: tuple[int, int, int]
    order: float = Field(gt=0, le=3)
    distance_angstrom: float = Field(gt=0)
    bond_type: Literal["intra_cell", "periodic"]
    origin: Literal["geometry_inferred", "topology_mapped", "reported"]


class CrystallographyPreparation(StrictModel):
    status: Literal["complete", "needs_review", "failed"]
    automatic_steps_complete: bool
    software_versions: dict[str, str]
    tolerances: dict[str, float]
    source_asu_atom_count: int = Field(ge=0)
    expanded_atom_count: int = Field(ge=0)
    duplicate_positions_removed: int = Field(ge=0)
    element_counts: dict[str, int]
    empirical_formula: str
    constitutional_repeats_per_cell: float | None = Field(default=None, gt=0)
    chains_per_cell: float | None = Field(default=None, gt=0)
    full_cell_bonds: list[PeriodicBond] = Field(default_factory=list)
    bond_validation_status: Literal["pass", "warning", "fail"]
    spglib_detected_number: int | None = Field(default=None, ge=1, le=230)
    spglib_detected_symbol: str | None = None
    forbidden_observed_reflection_ids: list[str] = Field(default_factory=list)
    reported_absence_mismatches: list[str] = Field(default_factory=list)
    checks: dict[str, Literal["pass", "warning", "fail", "not_run"]]
    messages_zh: list[str] = Field(default_factory=list)


class PseudopotentialRecord(StrictModel):
    """一次 DFT 计算实际使用的赝势文件身份。"""

    element: str = Field(pattern=r"^[A-Z][a-z]?$")
    filename: str
    installed_path: str
    sha256: str = Field(pattern=r"^[A-Fa-f0-9]{64}$")
    upf_format_version: str | None = None
    pseudopotential_type: str
    exchange_correlation: str
    generator: str | None = None
    generation_date: str | None = None
    suggested_ecutwfc_Ry: float | None = Field(default=None, gt=0)
    suggested_ecutrho_Ry: float | None = Field(default=None, gt=0)
    integrity_status: Literal["verified", "missing", "hash_mismatch"]


class DFTConvergencePoint(StrictModel):
    parameters: dict[str, float | int | str]
    total_energy_Ry: float
    d3_energy_Ry: float | None = None


class DFTConvergenceStudy(StrictModel):
    study_id: str
    variable: Literal["plane_wave_cutoff", "k_point_grid"]
    source_artifact: FileArtifact
    points: list[DFTConvergencePoint] = Field(min_length=2)
    selected_parameters: dict[str, float | int | str]
    selection_reason_zh: str


class DFTSettings(StrictModel):
    engine: Literal["Quantum ESPRESSO pw.x"] = "Quantum ESPRESSO pw.x"
    engine_version: str
    exchange_correlation: str
    dispersion_correction: str
    dispersion_version: int | None = None
    ecutwfc_Ry: float = Field(gt=0)
    ecutrho_Ry: float = Field(gt=0)
    k_grid: tuple[int, int, int]
    k_offset: tuple[int, int, int] = (0, 0, 0)
    occupations: str
    electronic_conv_thr_Ry: float = Field(gt=0)
    electron_maxstep: int = Field(gt=0)
    mixing_beta: float = Field(gt=0, le=1)
    ionic_dynamics: str
    energy_conv_thr_Ry: float = Field(gt=0)
    force_conv_thr_Ry_per_bohr: float = Field(gt=0)
    symmetry_handling: str

    @field_validator("k_grid")
    @classmethod
    def positive_k_grid(cls, value: tuple[int, int, int]) -> tuple[int, int, int]:
        if any(item <= 0 for item in value):
            raise ValueError("k 点网格的三个整数都必须大于零")
        return value

    @field_validator("k_offset")
    @classmethod
    def binary_k_offset(cls, value: tuple[int, int, int]) -> tuple[int, int, int]:
        if any(item not in (0, 1) for item in value):
            raise ValueError("Quantum ESPRESSO 自动 k 点偏移只能是 0 或 1")
        return value


class DFTCalibration(StrictModel):
    calibration_id: str
    status: Literal["passed", "needs_review", "failed"]
    representative_system: str
    settings: DFTSettings
    pseudopotentials: list[PseudopotentialRecord] = Field(min_length=1)
    convergence_studies: list[DFTConvergenceStudy] = Field(default_factory=list)
    compatibility_checks: dict[str, Literal["pass", "warning", "fail", "not_run"]]
    notes_zh: list[str] = Field(default_factory=list)


class DFTCellControl(StrictModel):
    cell_dynamics: str
    cell_dofree: str
    target_pressure_kbar: float
    pressure_conv_thr_kbar: float = Field(gt=0)
    fixed_axis: str | None = None
    fixed_axis_length_angstrom: float | None = Field(default=None, gt=0)
    permitted_changes_zh: str
    documentation_url: str | None = None


class DFTCalculationManifest(StrictModel):
    calculation_id: str
    stage: StageName
    status: Literal["input_ready", "precheck_running", "precheck_passed", "running", "complete", "failed"]
    parent_record_id: str
    settings: DFTSettings
    pseudopotential_sha256_by_element: dict[str, str]
    fixed_cell: bool
    calculation_kind: Literal["scf", "relax", "vc-relax"] = "relax"
    cell_control: DFTCellControl | None = None
    movable_atom_count: int = Field(ge=0)
    input_artifact: FileArtifact
    precheck_input_artifact: FileArtifact | None = None
    run_command: str
    working_directory: str
    created_from_paths: list[str]
    notes_zh: list[str] = Field(default_factory=list)


class RouteDecision(StrictModel):
    status: Literal[
        "validated_full_structure",
        "expanded_from_asymmetric_unit",
        "hydrogen_completion_required",
        "heavy_atom_reconstruction_required",
        "local_refinement_ready",
        "constrained_search_required",
        "global_search_required",
        "needs_human_review",
        "invalid_input",
        "out_of_v1_scope",
    ]
    recommended_route: str
    reasons_zh: list[str]


class ProcessingRecord(StrictModel):
    parser_version: str = PARSER_VERSION
    validation: ValidationReport = Field(default_factory=ValidationReport)
    derivations: list[DerivationEvent] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    data_usage_manifest: list[DataUsageItem] = Field(default_factory=list)
    route_decision: RouteDecision | None = None
    crystallography: CrystallographyPreparation | None = None
    dft_calibration: DFTCalibration | None = None


class StructureStageResult(StrictModel):
    stage: StageName
    status: Literal["not_started", "ready", "running", "complete", "failed", "not_applicable"] = "not_started"
    parent_stage: StageName | None = None
    structure_artifact: FileArtifact | None = None
    output_artifacts: list[FileArtifact] = Field(default_factory=list)
    energy: ProvenancedValue | None = None
    maximum_force_eV_per_angstrom: float | None = Field(default=None, ge=0)
    maximum_stress_GPa: float | None = Field(default=None, ge=0)
    diffraction_metrics: dict[str, float | str | None] = Field(default_factory=dict)
    structure_validation: dict[str, Any] = Field(default_factory=dict)
    cell: CellParameters | None = None
    dft_calculation: DFTCalculationManifest | None = None
    notes: list[str] = Field(default_factory=list)


class ResultsFramework(StrictModel):
    s0: StructureStageResult
    s1: StructureStageResult
    s2a: StructureStageResult
    s2b: StructureStageResult


def empty_results(source_is_reported: bool = True) -> ResultsFramework:
    s0_stage = StageName.S0_REPORTED if source_is_reported else StageName.S0_GENERATED
    return ResultsFramework(
        s0=StructureStageResult(stage=s0_stage),
        s1=StructureStageResult(stage=StageName.S1_FIXED_CELL, parent_stage=s0_stage),
        s2a=StructureStageResult(stage=StageName.S2A_TRANSVERSE, parent_stage=StageName.S1_FIXED_CELL),
        s2b=StructureStageResult(stage=StageName.S2B_FULL, parent_stage=StageName.S2A_TRANSVERSE),
    )


class DerivedRecord(StrictModel):
    data_model_version: str = DATA_MODEL_VERSION
    record_id: str
    parent_record_id: str | None = None
    task_id: str
    created_at: datetime = Field(default_factory=utc_now)
    workflow_mode: WorkflowMode = WorkflowMode.LITERATURE_ASSISTED
    raw_source: RawSourceBundle
    normalized: NormalizedData
    processing: ProcessingRecord = Field(default_factory=ProcessingRecord)
    results: ResultsFramework = Field(default_factory=empty_results)
