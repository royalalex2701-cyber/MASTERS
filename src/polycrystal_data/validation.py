"""跨字段的三级验证。

Pydantic 负责类型和局部范围；这里负责“这些字段放在一起是否科学一致”。每条
问题都有稳定代码，GUI、测试和以后版本都可以据此定位，而不依赖中文句子。
"""

from __future__ import annotations

from math import isclose

from .models import (
    Availability,
    CoordinateScope,
    DerivedRecord,
    RouteDecision,
    Severity,
    ValidationIssue,
    ValidationReport,
)


KNOWN_SPACE_GROUP_NUMBERS = {
    "P1": 1,
    "P-1": 2,
    "Pnam": 62,
    "Pnma": 62,
}


def _issue(
    code: str,
    severity: Severity,
    message: str,
    field_path: str | None = None,
    *,
    blocks: bool = False,
    evidence: list[str] | None = None,
    action: str | None = None,
    rule: str | None = None,
    status: str = "open",
) -> ValidationIssue:
    return ValidationIssue(
        code=code,
        severity=severity,
        message_zh=message,
        field_path=field_path,
        blocks_progress=blocks,
        evidence=evidence or [],
        suggested_action_zh=action,
        completion_rule=rule,
        status=status,
    )


def run_three_level_validation(record: DerivedRecord) -> ValidationReport:
    """返回完整报告，不因第一条错误提前停止。"""

    issues: list[ValidationIssue] = []
    normalized = record.normalized
    source = normalized.source_representation

    if normalized.polymer is None:
        issues.append(
            _issue(
                "CHEM_REPEAT_GRAPH_MISSING",
                Severity.FATAL,
                "缺少显式重复单元原子—键图，程序不能只凭聚合物名称猜测周期连接。",
                "normalized.polymer",
                blocks=True,
                action="由上游或经确认的聚合物定义文件提供原子、键、连接端口和总电荷。",
            )
        )

    if source.cell is None:
        issues.append(
            _issue(
                "CELL_MISSING",
                Severity.FATAL,
                "缺少晶胞，当前第一版不能建立三维周期结构。",
                "normalized.source_representation.cell",
                blocks=True,
            )
        )
    else:
        cell = source.cell
        crystal_system = (cell.crystal_system or "").lower()
        if crystal_system == "orthorhombic":
            angles = (cell.alpha_deg, cell.beta_deg, cell.gamma_deg)
            if not all(isclose(x, 90.0, abs_tol=1e-8) for x in angles):
                issues.append(
                    _issue(
                        "CELL_ORTHORHOMBIC_ANGLE_CONFLICT",
                        Severity.FATAL,
                        "输入声明为正交晶系，但三个晶胞角并非全部为 90°。",
                        "normalized.source_representation.cell",
                        blocks=True,
                        evidence=[f"alpha,beta,gamma={angles}"],
                    )
                )

    sg = source.space_group
    if sg is None or (sg.number is None and not sg.hm_symbol):
        issues.append(
            _issue(
                "SYMMETRY_IDENTITY_MISSING",
                Severity.WARNING,
                "空间群未知；只有明确的未知结构任务才可进入 P1 分支，不能静默降为 P1。",
                "normalized.source_representation.space_group",
                action="确认原文空间群；若确实未知，显式建立 P1 搜索任务。",
            )
        )
    elif sg is not None:
        expected = KNOWN_SPACE_GROUP_NUMBERS.get(sg.hm_symbol or "")
        if expected is not None and sg.number is not None and expected != sg.number:
            issues.append(
                _issue(
                    "SYMMETRY_NAME_NUMBER_CONFLICT",
                    Severity.FATAL,
                    "空间群符号与编号冲突，禁止自动选择其中一个。",
                    "normalized.source_representation.space_group",
                    blocks=True,
                    evidence=[f"{sg.hm_symbol} 对应编号 {expected}，输入编号为 {sg.number}"],
                )
            )
        if not sg.operations:
            issues.append(
                _issue(
                    "SYMMETRY_OPERATIONS_DATABASE_COMPLETION_REQUIRED",
                    Severity.AUTO_COMPLETION,
                    "已有空间群标识，但缺少显式对称操作；可由固定版本的 Gemmi 数据库补全后再验证。",
                    "normalized.source_representation.space_group.operations",
                    action="运行晶体学核心阶段的 Gemmi 补全，并用 spglib 从完整结构交叉复核。",
                    rule="AUTO_COMPLETE_SPACE_GROUP_OPERATIONS_WITH_VERSIONED_GEMMI",
                )
            )

    coords = source.coordinates
    if coords is None:
        issues.append(
            _issue(
                "COORDINATE_BLOCK_MISSING",
                Severity.WARNING,
                "没有坐标块，将进入建链和候选搜索路线。",
                "normalized.source_representation.coordinates",
            )
        )
    else:
        if coords.scope in {CoordinateScope.FULL_CELL, CoordinateScope.ASYMMETRIC_UNIT, CoordinateScope.PARTIAL} and not coords.atoms:
            issues.append(
                _issue(
                    "COORDINATE_SCOPE_WITHOUT_ATOMS",
                    Severity.FATAL,
                    "坐标范围声明为有坐标，但原子列表为空。",
                    "normalized.source_representation.coordinates.atoms",
                    blocks=True,
                )
            )
        unknown_occupancy = [atom.atom_site_id for atom in coords.atoms if atom.occupancy is None]
        occupancy_assumption_accepted = any(
            item.assumption_id == "full_occupancy_pending_confirmation" and item.status == "accepted"
            for item in record.processing.assumptions
        )
        if unknown_occupancy:
            issues.append(
                _issue(
                    "ATOM_OCCUPANCY_UNKNOWN",
                    Severity.WARNING,
                    (
                        "来源逐原子占有率仍保持未报告；正式建模分支已显式登记满占位假设，未覆盖来源空值。"
                        if occupancy_assumption_accepted
                        else "部分原子占有率未报告。程序保留空值，不会自动把它们改成 1.0。"
                    ),
                    "normalized.source_representation.coordinates.atoms",
                    evidence=unknown_occupancy,
                    action=(
                        None
                        if occupancy_assumption_accepted
                        else "核查原文/CIF；若采用满占位假设，应由人工确认并写入假设清单。"
                    ),
                    status="acknowledged" if occupancy_assumption_accepted else "open",
                )
            )
        fractional = [atom.atom_site_id for atom in coords.atoms if atom.occupancy is not None and atom.occupancy < 1.0]
        if fractional:
            issues.append(
                _issue(
                    "FRACTIONAL_OCCUPANCY_REQUIRES_ORDERING_BRANCH",
                    Severity.WARNING,
                    "存在分数占位。平均结构可以做 S0 衍射，但不能直接送入常规 DFT 或 LAMMPS。",
                    "normalized.source_representation.coordinates.atoms",
                    evidence=fractional,
                )
            )
        working_coordinates = normalized.polymer_working_representation.coordinates
        asu_already_expanded = (
            normalized.polymer_working_representation.availability == Availability.AVAILABLE
            and working_coordinates is not None
            and working_coordinates.scope == CoordinateScope.FULL_CELL
        )
        if coords.scope == CoordinateScope.ASYMMETRIC_UNIT and not asu_already_expanded:
            issues.append(
                _issue(
                    "ASU_EXPANSION_REQUIRED",
                    Severity.AUTO_COMPLETION,
                    "当前坐标是不对称单元；必须在对称操作核验后展开完整晶胞并做周期去重。",
                    "normalized.source_representation.coordinates.scope",
                    rule="EXPAND_ASU_WITH_VALIDATED_OPERATIONS",
                )
            )

    experiment = normalized.experiment
    if experiment is not None:
        if experiment.temperature_K is None:
            issues.append(
                _issue(
                    "EXPERIMENT_TEMPERATURE_MISSING",
                    Severity.WARNING,
                    "衍射测量温度未报告；允许继续，但最终报告必须注明。",
                    "normalized.experiment.temperature_K",
                )
            )
        if experiment.pressure_GPa is None:
            issues.append(
                _issue(
                    "EXPERIMENT_PRESSURE_MISSING",
                    Severity.WARNING,
                    "衍射测量压力未报告；允许继续，但最终报告必须注明。",
                    "normalized.experiment.pressure_GPa",
                )
            )
        for index, dataset in enumerate(experiment.datasets):
            path = f"normalized.experiment.datasets.{index}"
            if dataset.kind in {"full_profile", "peak_list"}:
                has_2theta = bool(dataset.profile_points) or any("two_theta" in peak for peak in dataset.peaks)
                has_d = any("d_angstrom" in peak for peak in dataset.peaks)
                if has_2theta and not has_d and dataset.wavelength_angstrom is None:
                    issues.append(
                        _issue(
                            "DIFFRACTION_WAVELENGTH_REQUIRED_FOR_2THETA",
                            Severity.FATAL,
                            "只有 2θ 而没有波长，无法比较峰位。",
                            f"{path}.wavelength_angstrom",
                            blocks=True,
                        )
                    )
            if dataset.kind in {"hkl_fobs", "hkl_iobs"} and not dataset.reflections:
                issues.append(
                    _issue(
                        "REFLECTION_TABLE_EMPTY",
                        Severity.FATAL,
                        "反射表类型已声明，但没有反射行。",
                        f"{path}.reflections",
                        blocks=True,
                    )
                )
            if experiment.sample_form and "fiber" in experiment.sample_form.lower() and dataset.preferred_orientation_corrected is not True:
                issues.append(
                    _issue(
                        "FIBER_INTENSITY_ORIENTATION_CAUTION",
                        Severity.WARNING,
                        "纤维样品的数据可能受取向影响；对可评分强度，强度差异不能单独否定结构。",
                        path,
                    )
                )

    if normalized.standard_crystallographic_representation.availability == Availability.PENDING:
        issues.append(
            _issue(
                "STANDARD_REPRESENTATION_PENDING",
                Severity.AUTO_COMPLETION,
                "国际标准空间群 setting 表示尚未生成。",
                "normalized.standard_crystallographic_representation",
                rule="STANDARDIZE_CELL_COORDINATES_SYMMETRY_AND_HKL_TOGETHER",
            )
        )
    if normalized.polymer_working_representation.availability == Availability.PENDING:
        issues.append(
            _issue(
                "WORKING_REPRESENTATION_PENDING",
                Severity.AUTO_COMPLETION,
                "链轴统一沿 c 的程序工作表示尚未生成。",
                "normalized.polymer_working_representation",
                rule="TRANSFORM_CELL_COORDINATES_SYMMETRY_AND_HKL_TO_CHAIN_AXIS_C",
            )
        )

    if record.results.s1.status in {"ready", "running", "complete"}:
        calibration = record.processing.dft_calibration
        calculation = record.results.s1.dft_calculation
        if calibration is None or calibration.status != "passed":
            issues.append(
                _issue(
                    "DFT_CALIBRATION_NOT_PASSED",
                    Severity.FATAL,
                    "S1 已进入准备或执行阶段，但 DFT 精度校准尚未登记为通过。",
                    "processing.dft_calibration",
                    blocks=True,
                )
            )
        if calculation is None:
            issues.append(
                _issue(
                    "S1_DFT_MANIFEST_MISSING",
                    Severity.FATAL,
                    "S1 缺少计算清单，无法追溯实际参数和输入文件。",
                    "results.s1.dft_calculation",
                    blocks=True,
                )
            )
        if calibration is not None:
            bad_pseudos = [
                item.element for item in calibration.pseudopotentials
                if item.integrity_status != "verified"
            ]
            if bad_pseudos:
                issues.append(
                    _issue(
                        "PSEUDOPOTENTIAL_INTEGRITY_FAILED",
                        Severity.FATAL,
                        "存在未通过完整性检查的赝势，禁止开始正式 DFT。",
                        "processing.dft_calibration.pseudopotentials",
                        blocks=True,
                        evidence=bad_pseudos,
                    )
                )
            below_minimum = [
                item.element for item in calibration.pseudopotentials
                if (
                    item.suggested_ecutwfc_Ry is not None
                    and calibration.settings.ecutwfc_Ry < item.suggested_ecutwfc_Ry
                ) or (
                    item.suggested_ecutrho_Ry is not None
                    and calibration.settings.ecutrho_Ry < item.suggested_ecutrho_Ry
                )
            ]
            if below_minimum:
                issues.append(
                    _issue(
                        "DFT_CUTOFF_BELOW_PSEUDOPOTENTIAL_MINIMUM",
                        Severity.FATAL,
                        "截断能低于赝势文件建议的最低值。",
                        "processing.dft_calibration.settings",
                        blocks=True,
                        evidence=below_minimum,
                    )
                )

    if record.results.s1.status == "complete":
        s0_r1 = record.results.s0.diffraction_metrics.get("R1_overlap_intensity_grouped")
        s1_r1 = record.results.s1.diffraction_metrics.get("R1_overlap_intensity_grouped")
        if isinstance(s0_r1, (int, float)) and isinstance(s1_r1, (int, float)) and s1_r1 > s0_r1:
            issues.append(
                _issue(
                    "DIFFRACTION_MATCH_WORSENED_AFTER_S1",
                    Severity.WARNING,
                    "S1 的能量优化已收敛，但同口径衍射 R1 比 S0 略高；按规范保留结构并报告差异，不自动否定或删除。",
                    "results.s1.diffraction_metrics.R1_overlap_intensity_grouped",
                    evidence=[f"S0={s0_r1:.10f}", f"S1={s1_r1:.10f}", f"delta={s1_r1 - s0_r1:+.10f}"],
                    action="进入 S2a 后再次计算同一组反射，并结合能量、应力、几何与衍射共同判断。",
                    status="acknowledged",
                )
            )

    if record.results.s2a.status in {"ready", "running", "complete"}:
        calculation = record.results.s2a.dft_calculation
        if calculation is None or calculation.stage.value != "S2a_transverse_relax":
            issues.append(
                _issue(
                    "S2A_DFT_MANIFEST_MISSING",
                    Severity.FATAL,
                    "S2a 缺少正式计算清单。",
                    "results.s2a.dft_calculation",
                    blocks=True,
                )
            )
        elif calculation.cell_control is None or calculation.cell_control.cell_dofree != "xy":
            issues.append(
                _issue(
                    "S2A_CELL_CONSTRAINT_INVALID",
                    Severity.FATAL,
                    "S2a 必须明确使用只放松横向 a、b 的晶胞约束。",
                    "results.s2a.dft_calculation.cell_control",
                    blocks=True,
                )
            )

    if record.results.s2a.status == "complete":
        s1_cell = record.results.s1.cell
        s2a_cell = record.results.s2a.cell
        if s1_cell is None or s2a_cell is None or not isclose(s1_cell.c_angstrom, s2a_cell.c_angstrom, abs_tol=1e-7):
            issues.append(
                _issue(
                    "S2A_FIXED_C_VIOLATION",
                    Severity.FATAL,
                    "S2a 完成结构的链轴 c 与 S1 不一致。",
                    "results.s2a.cell.c_angstrom",
                    blocks=True,
                )
            )
        s1_r1 = record.results.s1.diffraction_metrics.get("R1_overlap_intensity_grouped")
        s2a_r1 = record.results.s2a.diffraction_metrics.get("R1_overlap_intensity_grouped")
        if isinstance(s1_r1, (int, float)) and isinstance(s2a_r1, (int, float)) and s2a_r1 > s1_r1:
            issues.append(
                _issue(
                    "DIFFRACTION_MATCH_WORSENED_AFTER_S2A",
                    Severity.WARNING,
                    "S2a 的横向晶胞放松已收敛，但衍射 R1 比 S1 更高；保留结构并在 S2b 后继续比较。",
                    "results.s2a.diffraction_metrics.R1_overlap_intensity_grouped",
                    evidence=[f"S1={s1_r1:.10f}", f"S2a={s2a_r1:.10f}", f"delta={s2a_r1 - s1_r1:+.10f}"],
                    status="acknowledged",
                )
            )

    report = ValidationReport(issues=issues)
    report.refresh_summary()
    return report


def recommend_route(record: DerivedRecord, report: ValidationReport) -> RouteDecision:
    if not report.can_continue:
        return RouteDecision(
            status="invalid_input",
            recommended_route="停止自动流程，先修复所有致命错误。",
            reasons_zh=[i.message_zh for i in report.issues if i.severity == Severity.FATAL],
        )

    coords = record.normalized.source_representation.coordinates
    sg = record.normalized.source_representation.space_group
    pending_symmetry = sg is not None and not sg.operations
    unknown_occupancy = bool(coords and any(atom.occupancy is None for atom in coords.atoms))
    working = record.normalized.polymer_working_representation
    full_cell_ready = (
        working.availability == Availability.AVAILABLE
        and working.coordinates is not None
        and working.coordinates.scope == CoordinateScope.FULL_CELL
    )
    proposed_assumptions = [item.assumption_id for item in record.processing.assumptions if item.status == "proposed"]

    if record.results.s2a.status == "complete":
        return RouteDecision(
            status="local_refinement_ready",
            recommended_route="正式 S2a 已完成；从 S2a 结构建立 S2b，在正交/Pnma 对称约束下共同放松 a、b、c。",
            reasons_zh=["S2a 已固定链轴 c 完成横向晶胞放松，并保留独立结构和阶段后衍射结果。"],
        )

    if record.results.s1.status == "complete":
        return RouteDecision(
            status="local_refinement_ready",
            recommended_route="正式 S1 已完成；从 S1 结构建立 S2a，固定链轴 c 并放松横向晶胞自由度。",
            reasons_zh=["S1 BFGS 已收敛，S0/S1 均独立保存，DFT 校准和赝势指纹齐全。"],
        )

    if coords is None or coords.scope == CoordinateScope.NONE:
        return RouteDecision(
            status="global_search_required",
            recommended_route="建立周期链后进行受约束候选生成和全局搜索。",
            reasons_zh=["输入没有原子坐标。"],
        )
    if coords.scope == CoordinateScope.ASYMMETRIC_UNIT:
        if pending_symmetry or unknown_occupancy or proposed_assumptions:
            return RouteDecision(
                status="needs_human_review",
                recommended_route=(
                    "ASU 自动展开和双重空间群检查已经完成；请确认占有率与仍处于 proposed 状态的假设，再冻结正式 S0。"
                    if full_cell_ready and not pending_symmetry
                    else "先补全并验证空间群操作、核查占有率，再展开 ASU 建立 S0。"
                ),
                reasons_zh=[
                    *( ["来源坐标是不对称单元；完整晶胞派生表示已建立。"] if full_cell_ready else ["坐标是不对称单元，尚未展开完整晶胞。"] ),
                    *( ["显式空间群操作尚未补全和双重验证。"] if pending_symmetry else [] ),
                    *( ["存在未报告的原子占有率。"] if unknown_occupancy else [] ),
                    *( [f"仍有待人工确认的假设：{', '.join(proposed_assumptions)}。"] if proposed_assumptions else [] ),
                ],
            )
        return RouteDecision(
            status="expanded_from_asymmetric_unit",
            recommended_route="展开 ASU、周期去重并核对化学计量后建立 S0。",
            reasons_zh=["输入提供了可用的不对称单元坐标。"],
        )
    if coords.scope == CoordinateScope.PARTIAL:
        if coords.missing_information == "missing_H_only":
            return RouteDecision(
                status="hydrogen_completion_required",
                recommended_route="按周期价态补氢，先固定重原子优化氢，再逐步释放。",
                reasons_zh=["重原子完整而氢缺失。"],
            )
        if coords.missing_information == "missing_heavy_atoms":
            return RouteDecision(
                status="heavy_atom_reconstruction_required",
                recommended_route="使用重复单元图进行受约束重建并保留多个合理候选。",
                reasons_zh=["存在缺失重原子，不能用普通补氢规则修复。"],
            )
        return RouteDecision(
            status="constrained_search_required",
            recommended_route="先分类坐标缺陷，再进行局部构象采样或受约束搜索。",
            reasons_zh=["坐标被标记为部分或不准确。"],
        )
    return RouteDecision(
        status="local_refinement_ready",
        recommended_route="建立并验证 S0，然后按 S1、S2a、S2b 顺序处理。",
        reasons_zh=["存在完整晶胞坐标。"],
    )
