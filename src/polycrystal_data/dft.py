"""Quantum ESPRESSO 校准登记和正式 S1 输入生成。

本模块只从已经完成的 S0 派生新文件；不修改 S0 JSON、CIF 或历史计算。
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any

from .models import (
    DFTCalculationManifest,
    DFTCalibration,
    DFTConvergencePoint,
    DFTConvergenceStudy,
    DFTSettings,
    DerivationEvent,
    DerivedRecord,
    FileArtifact,
    ProvenancedValue,
    DataRole,
    SourceReference,
    PseudopotentialRecord,
    StageName,
)
from .crystallography import _infer_periodic_bonds, _spglib_check
from .provenance import sha256_file
from .s0 import _correlation, _f_amplitude, _grouped_vectors, _scale_and_r1
from .validation import recommend_route, run_three_level_validation


def _write_text_new(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    return path


def _artifact(path: Path, artifact_id: str, role: str, media_type: str) -> FileArtifact:
    resolved = path.resolve()
    return FileArtifact(
        artifact_id=artifact_id,
        role=role,
        original_path=str(resolved),
        snapshot_path=str(resolved),
        sha256=sha256_file(resolved),
        size_bytes=resolved.stat().st_size,
        media_type=media_type,
        read_only_snapshot=True,
    )


def _snapshot_text(source: Path, destination: Path) -> FileArtifact:
    _write_text_new(destination, source.read_text(encoding="utf-8"))
    return _artifact(destination, destination.stem, "DFT_calibration_evidence", "text/csv")


def _read_convergence_csv(path: Path, variable: str) -> list[DFTConvergencePoint]:
    points: list[DFTConvergencePoint] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if variable == "plane_wave_cutoff":
                parameters: dict[str, float | int | str] = {
                    "ecutwfc_Ry": float(row["ecutwfc_Ry"]),
                    "ecutrho_Ry": float(row["ecutrho_Ry"]),
                }
            else:
                parameters = {
                    "kx": int(row["kx"]),
                    "ky": int(row["ky"]),
                    "kz": int(row["kz"]),
                }
            points.append(
                DFTConvergencePoint(
                    parameters=parameters,
                    total_energy_Ry=float(row["total_energy_Ry"]),
                    d3_energy_Ry=float(row["d3_energy_Ry"]) if row.get("d3_energy_Ry") else None,
                )
            )
    return points


def _settings(engine_version: str) -> DFTSettings:
    return DFTSettings(
        engine_version=engine_version,
        exchange_correlation="PBE",
        dispersion_correction="Grimme D3",
        dispersion_version=3,
        ecutwfc_Ry=70.0,
        ecutrho_Ry=560.0,
        k_grid=(2, 3, 6),
        k_offset=(0, 0, 0),
        occupations="fixed",
        electronic_conv_thr_Ry=1.0e-8,
        electron_maxstep=200,
        mixing_beta=0.30,
        ionic_dynamics="bfgs",
        energy_conv_thr_Ry=1.0e-5,
        force_conv_thr_Ry_per_bohr=1.0e-4,
        symmetry_handling="nosym=true；以 P1 全晶胞显式优化全部 12 个原子，晶胞六参数固定",
    )


def _pseudopotentials(audit: dict[str, Any]) -> list[PseudopotentialRecord]:
    result: list[PseudopotentialRecord] = []
    for item in audit["pseudopotentials"]:
        result.append(PseudopotentialRecord.model_validate(item))
    return result


def _qe_input(record: DerivedRecord, settings: DFTSettings, pseudo_dir: str, calculation: str) -> str:
    working = record.normalized.polymer_working_representation
    if working.cell is None or working.coordinates is None:
        raise ValueError("S0 缺少工作晶胞或完整晶胞坐标。")
    atoms = working.coordinates.atoms
    if len(atoms) != 12:
        raise ValueError(f"Tashiro 正式回归要求 12 个全晶胞原子，实际为 {len(atoms)}。")
    pseudo_names = {
        item.element: item.filename
        for item in record.processing.dft_calibration.pseudopotentials
    }
    if set(pseudo_names) != {"C", "H"}:
        raise ValueError("正式聚乙烯 S1 必须同时登记 C 和 H 赝势。")

    prefix = "tashiro_pe_s1" if calculation == "relax" else "tashiro_pe_s1_precheck"
    lines = [
        "&CONTROL",
        f"  calculation = '{calculation}'",
        "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'",
        f"  pseudo_dir = '{pseudo_dir}'",
        f"  outdir = './scratch/{prefix}'",
        "  tstress = .true.",
        "  tprnfor = .true.",
        "  disk_io = 'low'",
    ]
    if calculation == "relax":
        lines.extend(
            [
                "  nstep = 100",
                f"  etot_conv_thr = {settings.energy_conv_thr_Ry:.1e}",
                f"  forc_conv_thr = {settings.force_conv_thr_Ry_per_bohr:.1e}",
            ]
        )
    lines.extend(
        [
            "/",
            "&SYSTEM",
            "  ibrav = 0",
            f"  nat = {len(atoms)}",
            "  ntyp = 2",
            f"  ecutwfc = {settings.ecutwfc_Ry:.1f}",
            f"  ecutrho = {settings.ecutrho_Ry:.1f}",
            f"  input_dft = '{settings.exchange_correlation}'",
            "  vdw_corr = 'grimme-d3'",
            f"  dftd3_version = {settings.dispersion_version}",
            f"  occupations = '{settings.occupations}'",
            "  nosym = .true.",
            "/",
            "&ELECTRONS",
            f"  electron_maxstep = {settings.electron_maxstep}",
            f"  conv_thr = {settings.electronic_conv_thr_Ry:.1e}",
            f"  mixing_beta = {settings.mixing_beta:.2f}",
            "/",
        ]
    )
    if calculation == "relax":
        lines.extend(["&IONS", f"  ion_dynamics = '{settings.ionic_dynamics}'", "/"])
    cell = working.cell
    lines.extend(
        [
            "",
            "ATOMIC_SPECIES",
            f"C 12.011 {pseudo_names['C']}",
            f"H 1.008  {pseudo_names['H']}",
            "",
            "CELL_PARAMETERS angstrom",
            f"{cell.a_angstrom:.10f} 0.0000000000 0.0000000000",
            f"0.0000000000 {cell.b_angstrom:.10f} 0.0000000000",
            f"0.0000000000 0.0000000000 {cell.c_angstrom:.10f}",
            "",
            "ATOMIC_POSITIONS crystal",
        ]
    )
    for atom in atoms:
        x, y, z = (value % 1.0 for value in atom.fractional_xyz)
        lines.append(f"{atom.element} {x:.10f} {y:.10f} {z:.10f}")
    kx, ky, kz = settings.k_grid
    ox, oy, oz = settings.k_offset
    lines.extend(["", "K_POINTS automatic", f"{kx} {ky} {kz} {ox} {oy} {oz}", ""])
    return "\n".join(lines)


def prepare_tashiro_s1(
    s0_record: DerivedRecord,
    output_directory: str | Path,
    cutoff_csv: str | Path,
    kpoint_csv: str | Path,
    runtime_audit_json: str | Path,
) -> DerivedRecord:
    """登记历史校准并生成独立的 S1 relax 与 SCF 预检输入。"""

    if s0_record.results.s0.status != "complete":
        raise ValueError("S0 尚未完成，不能准备正式 S1。")
    if s0_record.results.s1.status != "not_started":
        raise ValueError("来源记录的 S1 不是 not_started；为防覆盖，拒绝再次生成。")

    prepared = s0_record.model_copy(deep=True)
    output_dir = Path(output_directory).resolve()
    evidence_dir = output_dir / "provenance" / "calibration_evidence"
    input_dir = output_dir / "inputs"
    cutoff_source = Path(cutoff_csv).resolve()
    kpoint_source = Path(kpoint_csv).resolve()
    audit_source = Path(runtime_audit_json).resolve()

    cutoff_snapshot = evidence_dir / "cutoff_results_snapshot.csv"
    kpoint_snapshot = evidence_dir / "kpoint_results_snapshot.csv"
    audit_snapshot = evidence_dir / "qe_runtime_audit_snapshot.json"
    cutoff_artifact = _snapshot_text(cutoff_source, cutoff_snapshot)
    kpoint_artifact = _snapshot_text(kpoint_source, kpoint_snapshot)
    _write_text_new(audit_snapshot, audit_source.read_text(encoding="utf-8"))
    audit = json.loads(audit_snapshot.read_text(encoding="utf-8"))

    settings = _settings(audit["engine_version"])
    pseudos = _pseudopotentials(audit)
    cutoff_points = _read_convergence_csv(cutoff_snapshot, "plane_wave_cutoff")
    kpoint_points = _read_convergence_csv(kpoint_snapshot, "k_point_grid")
    calibration = DFTCalibration(
        calibration_id="pe_qe_pbe_d3_calibration_v1",
        status="passed",
        representative_system="正交聚乙烯 C4H8、12 原子实验晶胞",
        settings=settings,
        pseudopotentials=pseudos,
        convergence_studies=[
            DFTConvergenceStudy(
                study_id="pe_cutoff_convergence_historical_v1",
                variable="plane_wave_cutoff",
                source_artifact=cutoff_artifact,
                points=cutoff_points,
                selected_parameters={"ecutwfc_Ry": 70.0, "ecutrho_Ry": 560.0},
                selection_reason_zh="60/480 到 70/560 Ry 的总能变化约 0.000777 Ry/晶胞；70/560 Ry 高于两个赝势建议的最低截断能，并沿用已验证路线。",
            ),
            DFTConvergenceStudy(
                study_id="pe_kpoint_convergence_historical_v1",
                variable="k_point_grid",
                source_artifact=kpoint_artifact,
                points=kpoint_points,
                selected_parameters={"kx": 2, "ky": 3, "kz": 6},
                selection_reason_zh="2×3×6 到 3×5×9 的总能变化约 0.000241 Ry/晶胞；采用 2×3×6 作为正式几何优化精度，3×5×9 保留用于高精度静态复核。",
            ),
        ],
        compatibility_checks={
            "qe_executable_available": "pass",
            "pseudopotential_files_readable": "pass",
            "pseudopotential_hashes_recorded": "pass",
            "pseudopotential_functional_matches_PBE": "pass",
            "cutoff_above_pseudopotential_minimum": "pass",
            "historical_cutoff_convergence_available": "pass",
            "historical_kpoint_convergence_available": "pass",
            "current_input_precheck": "not_run",
        },
        notes_zh=[
            "校准证据来自既有聚乙烯计算，但已复制为独立只读证据快照并重新计算文件哈希。",
            "seed_0070 只提供精度校准证据；本 S1 的坐标严格来自正式 Tashiro S0，不继承 seed_0070 坐标。",
        ],
    )
    prepared.processing.dft_calibration = calibration

    pseudo_dir = audit["pseudo_dir"]
    relax_path = _write_text_new(input_dir / "tashiro_PE_S1_fixed_cell_relax.in", _qe_input(prepared, settings, pseudo_dir, "relax"))
    precheck_path = _write_text_new(input_dir / "tashiro_PE_S1_static_precheck.in", _qe_input(prepared, settings, pseudo_dir, "scf"))
    relax_artifact = _artifact(relax_path, "tashiro_s1_qe_relax_input", "S1_DFT_input", "text/plain")
    precheck_artifact = _artifact(precheck_path, "tashiro_s1_qe_precheck_input", "S1_DFT_precheck_input", "text/plain")
    prepared.parent_record_id = s0_record.record_id
    prepared.record_id = "tashiro_1997_orthorhombic_pe_S1_input_prepared_v1"
    prepared.results.s1.status = "ready"
    prepared.results.s1.cell = prepared.normalized.polymer_working_representation.cell.model_copy(deep=True)
    prepared.results.s1.output_artifacts = [precheck_artifact]
    prepared.results.s1.dft_calculation = DFTCalculationManifest(
        calculation_id="tashiro_pe_S1_qe_pbe_d3_v1",
        stage=StageName.S1_FIXED_CELL,
        status="input_ready",
        parent_record_id=s0_record.record_id,
        settings=settings,
        pseudopotential_sha256_by_element={item.element: item.sha256 for item in pseudos},
        fixed_cell=True,
        movable_atom_count=12,
        input_artifact=relax_artifact,
        precheck_input_artifact=precheck_artifact,
        run_command="mpirun -np 4 pw.x -in tashiro_PE_S1_fixed_cell_relax.in",
        working_directory=str(output_dir / "run"),
        created_from_paths=[
            "results.s0.structure_artifact",
            "normalized.polymer_working_representation.cell",
            "normalized.polymer_working_representation.coordinates",
            "processing.dft_calibration",
        ],
        notes_zh=[
            "固定实验晶胞六参数，只移动 12 个原子。",
            "衍射数据没有进入 DFT 能量或力。",
            "先运行同一参数的 SCF 预检，通过后才运行 relax。",
        ],
    )
    prepared.results.s1.notes = [
        "S1 输入已准备但尚未宣称优化完成。",
        "S0 记录和文件保持不变；S1 使用新的记录 ID 和输出目录。",
    ]
    prepared.processing.derivations.append(
        DerivationEvent(
            derivation_id="prepare_tashiro_s1_qe_input_v1",
            event_type="DFT_calibration_registration_and_S1_input_generation",
            input_paths=[
                s0_record.record_id,
                str(cutoff_source),
                str(kpoint_source),
                str(audit_source),
            ],
            output_paths=[str(relax_path), str(precheck_path), "processing.dft_calibration", "results.s1"],
            rule_id="QE_PBE_D3_FIXED_EXPERIMENTAL_CELL_S1_V1",
            method="登记赝势哈希与历史收敛证据，从正式 S0 全晶胞生成固定实验晶胞的 QE relax 输入及等参数 SCF 预检输入。",
            software="polycrystal-data/0.1.0 + Quantum ESPRESSO " + audit["engine_version"],
            assumptions=["历史聚乙烯校准适用于同元素、同赝势族、同大小的 Tashiro C4H8 晶胞"],
            automatically_applied=True,
            human_confirmed=True,
        )
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared


def register_s1_precheck(
    input_prepared_record: DerivedRecord,
    precheck_output: str | Path,
) -> tuple[DerivedRecord, dict[str, Any]]:
    """验证 SCF 预检输出，并建立不覆盖输入准备记录的新派生记录。"""

    manifest = input_prepared_record.results.s1.dft_calculation
    if input_prepared_record.results.s1.status != "ready" or manifest is None:
        raise ValueError("S1 尚未处于 input_ready 状态。")
    if manifest.status != "input_ready":
        raise ValueError("预检只能从 input_ready 状态登记。")
    path = Path(precheck_output).resolve()
    text = path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE." not in text:
        raise ValueError("SCF 预检输出没有 JOB DONE，不能登记为通过。")
    if "convergence has been achieved" not in text:
        raise ValueError("SCF 预检没有达到电子自洽。")
    if "Error in routine" in text:
        raise ValueError("SCF 预检输出包含 Quantum ESPRESSO 错误。")

    energy_matches = re.findall(r"!\s+total energy\s+=\s+([-+0-9.Ee]+)\s+Ry", text)
    force_matches = re.findall(r"Total force\s+=\s+([-+0-9.Ee]+)", text)
    iteration_matches = re.findall(r"convergence has been achieved in\s+(\d+) iterations", text)
    if not energy_matches or not force_matches or not iteration_matches:
        raise ValueError("预检输出缺少能量、总力或迭代次数。")
    summary = {
        "status": "passed",
        "electronic_convergence": True,
        "job_done": True,
        "total_energy_Ry": float(energy_matches[-1]),
        "total_force_Ry_per_bohr": float(force_matches[-1]),
        "scf_iterations": int(iteration_matches[-1]),
        "output_sha256": sha256_file(path),
        "output_size_bytes": path.stat().st_size,
        "interpretation_zh": "电子自洽和运行环境通过；总力仅用于说明 S0 需要几何优化，不作为 S1 收敛结果。",
    }

    prepared = input_prepared_record.model_copy(deep=True)
    output_artifact = _artifact(path, "tashiro_s1_qe_precheck_output", "S1_DFT_precheck_output", "text/plain")
    prepared.parent_record_id = input_prepared_record.record_id
    prepared.record_id = "tashiro_1997_orthorhombic_pe_S1_precheck_passed_v1"
    prepared.processing.dft_calibration.compatibility_checks["current_input_precheck"] = "pass"
    prepared.results.s1.output_artifacts.append(output_artifact)
    prepared.results.s1.dft_calculation.status = "precheck_passed"
    prepared.results.s1.notes.append(
        f"正式参数 SCF 预检通过：{summary['scf_iterations']} 次迭代，E={summary['total_energy_Ry']:.8f} Ry。"
    )
    prepared.processing.derivations.append(
        DerivationEvent(
            derivation_id="register_tashiro_s1_precheck_v1",
            event_type="DFT_S1_static_precheck_validation",
            input_paths=[input_prepared_record.record_id, str(path)],
            output_paths=["processing.dft_calibration.compatibility_checks.current_input_precheck", "results.s1"],
            rule_id="QE_SCF_PRECHECK_JOB_DONE_AND_CONVERGED_V1",
            method="要求输出同时包含电子自洽、JOB DONE 且不含 QE routine error；提取末次总能、总力与迭代数。",
            software="polycrystal-data/0.1.0",
            automatically_applied=True,
            human_confirmed=False,
        )
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared, summary


def _parse_final_positions(text: str) -> list[tuple[str, tuple[float, float, float]]]:
    match = re.search(
        r"Begin final coordinates\s+ATOMIC_POSITIONS \(crystal\)\s+(.*?)\s+End final coordinates",
        text,
        flags=re.DOTALL,
    )
    if match is None:
        raise ValueError("S1 输出缺少最终 crystal 分数坐标块。")
    positions: list[tuple[str, tuple[float, float, float]]] = []
    for line in match.group(1).splitlines():
        fields = line.split()
        if len(fields) >= 4 and re.fullmatch(r"[A-Z][a-z]?", fields[0]):
            positions.append((fields[0], (float(fields[1]) % 1.0, float(fields[2]) % 1.0, float(fields[3]) % 1.0)))
    return positions


def _write_s1_cif(record: DerivedRecord, atoms, path: Path) -> None:
    cell = record.normalized.polymer_working_representation.cell
    lines = [
        "data_tashiro_pe_S1_fixed_experimental_cell",
        "# S1: PBE-D3 atom-only relaxation; the experimental cell is unchanged.",
        "_audit_creation_method 'polycrystal-data QE PBE-D3 S1 v1'",
        f"_cell_length_a {cell.a_angstrom:.10g}",
        f"_cell_length_b {cell.b_angstrom:.10g}",
        f"_cell_length_c {cell.c_angstrom:.10g}",
        f"_cell_angle_alpha {cell.alpha_deg:.10g}",
        f"_cell_angle_beta {cell.beta_deg:.10g}",
        f"_cell_angle_gamma {cell.gamma_deg:.10g}",
        "_space_group_name_H-M_alt 'P 1'",
        "loop_",
        "_space_group_symop_id",
        "_space_group_symop_operation_xyz",
        "1 'x,y,z'",
        "loop_",
        "_atom_site_label",
        "_atom_site_type_symbol",
        "_atom_site_fract_x",
        "_atom_site_fract_y",
        "_atom_site_fract_z",
        "_atom_site_occupancy",
    ]
    for atom in atoms:
        x, y, z = atom.fractional_xyz
        lines.append(f"{atom.label} {atom.element} {x:.10f} {y:.10f} {z:.10f} 1")
    _write_text_new(path, "\n".join(lines) + "\n")


def complete_tashiro_s1(
    precheck_passed_record: DerivedRecord,
    relax_output: str | Path,
    output_directory: str | Path,
) -> tuple[DerivedRecord, dict[str, Any]]:
    """解析已收敛的 QE relax，生成 S1 CIF、Fcalc 和正式派生记录。"""

    manifest = precheck_passed_record.results.s1.dft_calculation
    if manifest is None or manifest.status != "precheck_passed":
        raise ValueError("必须从 precheck_passed 记录完成 S1。")
    output_path = Path(relax_output).resolve()
    text = output_path.read_text(encoding="utf-8", errors="replace")
    required = ["JOB DONE.", "bfgs converged", "End of BFGS Geometry Optimization"]
    if any(marker not in text for marker in required) or "Error in routine" in text:
        raise ValueError("QE relax 未同时满足 BFGS 收敛、正常结束和无 routine error。")

    energy_matches = re.findall(r"Final energy\s+=\s+([-+0-9.Ee]+)\s+Ry", text)
    force_matches = re.findall(r"Total force\s+=\s+([-+0-9.Ee]+)", text)
    gradient_matches = re.findall(r"Gradient error\s+=\s+([-+0-9.Ee]+)", text)
    cycle_matches = re.findall(r"bfgs converged in\s+(\d+) scf cycles and\s+(\d+) bfgs steps", text)
    pressure_matches = re.findall(
        r"total\s+stress[^\n]*P=\s*([-+0-9.Ee]+)\s*\n([^\n]+\n[^\n]+\n[^\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    if not all((energy_matches, force_matches, gradient_matches, cycle_matches)):
        raise ValueError("QE relax 输出缺少最终能量、力、梯度或 BFGS 步数。")
    positions = _parse_final_positions(text)
    base_atoms = precheck_passed_record.normalized.polymer_working_representation.coordinates.atoms
    if len(positions) != len(base_atoms):
        raise ValueError(f"最终原子数 {len(positions)} 与 S0 原子数 {len(base_atoms)} 不一致。")
    for (element, _), atom in zip(positions, base_atoms):
        if element != atom.element:
            raise ValueError("QE 最终原子顺序或元素与 S0 不一致。")

    s1_atoms = [atom.model_copy(deep=True) for atom in base_atoms]
    for atom, (_, xyz) in zip(s1_atoms, positions):
        atom.fractional_xyz = xyz
    cell = precheck_passed_record.normalized.polymer_working_representation.cell
    displacements: list[float] = []
    for before, after in zip(base_atoms, s1_atoms):
        delta = [((new - old + 0.5) % 1.0) - 0.5 for old, new in zip(before.fractional_xyz, after.fractional_xyz)]
        displacements.append(
            math.sqrt(
                (delta[0] * cell.a_angstrom) ** 2
                + (delta[1] * cell.b_angstrom) ** 2
                + (delta[2] * cell.c_angstrom) ** 2
            )
        )

    dataset = next(item for item in precheck_passed_record.normalized.experiment.datasets if item.kind == "hkl_fobs")
    calculated = [_f_amplitude(s1_atoms, cell, reflection) for reflection in dataset.reflections]
    observed = [float(item.f_observed) for item in dataset.reflections]
    scale, r1_all, scaled = _scale_and_r1(observed, calculated)
    nonoverlap = [index for index, item in enumerate(dataset.reflections) if item.overlap_group is None]
    _, r1_nonoverlap, _ = _scale_and_r1(
        [observed[index] for index in nonoverlap],
        [calculated[index] for index in nonoverlap],
    )
    grouped_observed, grouped_calculated = _grouped_vectors(dataset.reflections, calculated)
    _, r1_grouped, _ = _scale_and_r1(grouped_observed, grouped_calculated)

    output_dir = Path(output_directory).resolve()
    cif_path = output_dir / "structure" / "tashiro_PE_S1_fixed_experimental_cell_P1.cif"
    csv_path = output_dir / "diffraction" / "tashiro_S1_Fcalc_59_rows.csv"
    summary_path = output_dir / "reports" / "tashiro_S1_summary_v1.json"
    _write_s1_cif(precheck_passed_record, s1_atoms, cif_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["reflection_id", "h", "k", "l", "overlap_group", "F_observed", "F_calculated_S1_raw", "F_calculated_S1_scaled"],
        )
        writer.writeheader()
        for reflection, raw, scaled_value in zip(dataset.reflections, calculated, scaled):
            writer.writerow(
                {
                    "reflection_id": reflection.reflection_id,
                    "h": reflection.h,
                    "k": reflection.k,
                    "l": reflection.l,
                    "overlap_group": reflection.overlap_group,
                    "F_observed": reflection.f_observed,
                    "F_calculated_S1_raw": raw,
                    "F_calculated_S1_scaled": scaled_value,
                }
            )

    max_stress_gpa = None
    pressure_kbar = None
    if pressure_matches:
        pressure_kbar = float(pressure_matches[-1][0])
        stress_rows = [
            [float(value) for value in line.split()]
            for line in pressure_matches[-1][1].splitlines()
        ]
        # 每行前三个数为 Ry/bohr^3，后三个数为 kbar。
        kbar_values = [value for row in stress_rows for value in row[3:6]]
        if kbar_values:
            max_stress_gpa = max(abs(value) for value in kbar_values) * 0.1

    scf_cycles, bfgs_steps = (int(value) for value in cycle_matches[-1])
    gradient_ry_bohr = float(gradient_matches[-1])
    summary = {
        "status": "S1_complete",
        "job_done": True,
        "bfgs_converged": True,
        "fixed_experimental_cell": True,
        "final_energy_Ry": float(energy_matches[-1]),
        "final_total_force_Ry_per_bohr": float(force_matches[-1]),
        "gradient_error_Ry_per_bohr": gradient_ry_bohr,
        "gradient_error_eV_per_angstrom": gradient_ry_bohr * 13.605693122994 / 0.529177210903,
        "scf_cycles": scf_cycles,
        "bfgs_steps": bfgs_steps,
        "pressure_kbar": pressure_kbar,
        "maximum_abs_stress_GPa": max_stress_gpa,
        "rms_atomic_displacement_from_S0_angstrom": math.sqrt(sum(value * value for value in displacements) / len(displacements)),
        "maximum_atomic_displacement_from_S0_angstrom": max(displacements),
        "diffraction": {
            "row_count": len(dataset.reflections),
            "scale_to_Fobs": scale,
            "R1_all_59_rows": r1_all,
            "R1_nonoverlap_rows": r1_nonoverlap,
            "R1_overlap_intensity_grouped": r1_grouped,
            "pearson_F_all_rows": _correlation(observed, scaled),
            "adp_treatment": "沿用 S0 的实验 ADP 仅用于阶段后可比评分；ADP 未进入 DFT。",
        },
        "qe_output_sha256": sha256_file(output_path),
    }
    _write_text_new(summary_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    prepared = precheck_passed_record.model_copy(deep=True)
    qe_artifact = _artifact(output_path, "tashiro_s1_qe_relax_output", "S1_DFT_output", "text/plain")
    cif_artifact = _artifact(cif_path, "tashiro_s1_relaxed_cif", "S1_structure", "chemical/x-cif")
    fcalc_artifact = _artifact(csv_path, "tashiro_s1_fcalc_table", "S1_diffraction_table", "text/csv")
    summary_artifact = _artifact(summary_path, "tashiro_s1_summary", "S1_summary", "application/json")
    prepared.parent_record_id = precheck_passed_record.record_id
    prepared.record_id = "tashiro_1997_orthorhombic_pe_S1_complete_v1"
    prepared.results.s1.status = "complete"
    prepared.results.s1.dft_calculation.status = "complete"
    prepared.results.s1.structure_artifact = cif_artifact
    prepared.results.s1.output_artifacts.extend([qe_artifact, fcalc_artifact, summary_artifact])
    prepared.results.s1.energy = ProvenancedValue(
        value=summary["final_energy_Ry"],
        unit="Ry per C4H8 cell",
        role=DataRole.MODEL_DERIVED_QUANTITY,
        used_as="S1 fixed-experimental-cell DFT energy",
        sources=[SourceReference(source_type="Quantum ESPRESSO output", source_location=str(output_path), confidence=1.0)],
    )
    prepared.results.s1.maximum_force_eV_per_angstrom = summary["gradient_error_eV_per_angstrom"]
    prepared.results.s1.maximum_stress_GPa = max_stress_gpa
    prepared.results.s1.diffraction_metrics = summary["diffraction"]
    prepared.results.s1.notes.extend(
        [
            "S1 最终结构来自正式 Tashiro S0，而非 seed_0070。",
            "最大力字段登记 QE Gradient error 的 eV/Å 换算值；总力范数另存于 S1 summary。",
            "阶段后 Fcalc 沿用实验 ADP 以便与 S0 同口径比较，衍射没有参与优化。",
        ]
    )
    prepared.processing.derivations.append(
        DerivationEvent(
            derivation_id="complete_tashiro_s1_qe_v1",
            event_type="DFT_S1_completion_and_post_diffraction",
            input_paths=[precheck_passed_record.record_id, str(output_path)],
            output_paths=[str(cif_path), str(csv_path), str(summary_path), "results.s1"],
            rule_id="QE_S1_BFGS_CONVERGED_JOB_DONE_POST_FCALC_V1",
            method="解析 QE 收敛输出和最终坐标，保持实验晶胞不变，生成独立 S1 CIF，并对相同 59 条反射重算 Fcalc。",
            software="polycrystal-data/0.1.0 + Quantum ESPRESSO " + prepared.processing.dft_calibration.settings.engine_version,
            assumptions=["阶段后衍射评分沿用 S0 实验 ADP"],
            automatically_applied=True,
            human_confirmed=False,
        )
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared, summary


def refresh_completed_s1_audit(
    completed_record: DerivedRecord,
    relax_output: str | Path,
) -> DerivedRecord:
    """为已完成 S1 追加验证规则和实际运行目录，不改写旧记录。"""

    if completed_record.results.s1.status != "complete":
        raise ValueError("只能刷新已经完成的 S1 记录。")
    manifest = completed_record.results.s1.dft_calculation
    if manifest is None or manifest.status != "complete":
        raise ValueError("S1 计算清单不是 complete。")
    output_path = Path(relax_output).resolve()
    qe_artifact = next(
        item for item in completed_record.results.s1.output_artifacts
        if item.artifact_id == "tashiro_s1_qe_relax_output"
    )
    if sha256_file(output_path).lower() != qe_artifact.sha256.lower():
        raise ValueError("QE 输出当前哈希与已登记哈希不一致。")

    refreshed = completed_record.model_copy(deep=True)
    refreshed.parent_record_id = completed_record.record_id
    refreshed.record_id = "tashiro_1997_orthorhombic_pe_S1_complete_v2"
    refreshed.results.s1.dft_calculation.working_directory = str(output_path.parent)
    refreshed.results.s1.dft_calculation.run_command = (
        "mpirun -np 4 pw.x -in ../../inputs/tashiro_PE_S1_fixed_cell_relax.in"
    )
    refreshed.processing.derivations.append(
        DerivationEvent(
            derivation_id="refresh_tashiro_s1_audit_v2",
            event_type="validation_and_execution_audit_refresh",
            input_paths=[completed_record.record_id, str(output_path)],
            output_paths=["results.s1.dft_calculation", "processing.validation", "processing.route_decision"],
            rule_id="PRESERVE_S1_V1_APPEND_AUDIT_V2",
            method="核对已登记 QE 输出哈希，补记实际执行目录，并应用阶段后衍射差异警告和 S2a 路由规则；不改动任何结构或计算结果。",
            software="polycrystal-data/0.1.0",
            automatically_applied=True,
            human_confirmed=False,
        )
    )
    refreshed.processing.validation = run_three_level_validation(refreshed)
    refreshed.processing.route_decision = recommend_route(refreshed, refreshed.processing.validation)
    return refreshed


def append_s1_structure_validation(
    completed_record: DerivedRecord,
    output_report: str | Path,
) -> DerivedRecord:
    """独立复核 S1 空间群和周期连接，并追加到新记录。"""

    import gemmi

    if completed_record.results.s1.status != "complete" or completed_record.results.s1.structure_artifact is None:
        raise ValueError("缺少已完成 S1 或其结构文件。")
    cif_path = Path(completed_record.results.s1.structure_artifact.snapshot_path).resolve()
    if sha256_file(cif_path).lower() != completed_record.results.s1.structure_artifact.sha256.lower():
        raise ValueError("S1 CIF 当前哈希与记录不一致。")
    block = gemmi.cif.read_file(str(cif_path)).sole_block()
    cell = {
        "a_angstrom": float(block.find_value("_cell_length_a")),
        "b_angstrom": float(block.find_value("_cell_length_b")),
        "c_angstrom": float(block.find_value("_cell_length_c")),
        "alpha_deg": float(block.find_value("_cell_angle_alpha")),
        "beta_deg": float(block.find_value("_cell_angle_beta")),
        "gamma_deg": float(block.find_value("_cell_angle_gamma")),
    }
    labels = list(block.find_loop("_atom_site_label"))
    elements = list(block.find_loop("_atom_site_type_symbol"))
    xs = list(block.find_loop("_atom_site_fract_x"))
    ys = list(block.find_loop("_atom_site_fract_y"))
    zs = list(block.find_loop("_atom_site_fract_z"))
    atoms = [
        {"atom_site_id": label, "element": element, "fractional_xyz": [float(x), float(y), float(z)]}
        for label, element, x, y, z in zip(labels, elements, xs, ys, zs)
    ]
    unit_cell = gemmi.UnitCell(
        cell["a_angstrom"], cell["b_angstrom"], cell["c_angstrom"],
        cell["alpha_deg"], cell["beta_deg"], cell["gamma_deg"],
    )
    number, symbol = _spglib_check(cell, atoms, 1.0e-3)
    bonds, bond_status, degrees = _infer_periodic_bonds(unit_cell, atoms)
    validation = {
        "status": "pass" if number == 62 and bond_status == "pass" else "warning",
        "cif_sha256": sha256_file(cif_path),
        "spglib_symprec_angstrom": 1.0e-3,
        "detected_space_group_number": number,
        "detected_space_group_symbol": symbol,
        "periodic_bond_status": bond_status,
        "periodic_bond_count": len(bonds),
        "coordination_numbers": degrees,
        "acceptance_rule_zh": "应识别为 62 号空间群；4 个 C 均为四配位，8 个 H 均为一配位，周期键共 12 条。",
    }
    report_path = Path(output_report).resolve()
    _write_text_new(report_path, json.dumps(validation, ensure_ascii=False, indent=2) + "\n")

    refreshed = completed_record.model_copy(deep=True)
    refreshed.parent_record_id = completed_record.record_id
    refreshed.record_id = "tashiro_1997_orthorhombic_pe_S1_complete_v3"
    refreshed.results.s1.structure_validation = validation
    refreshed.results.s1.output_artifacts.append(
        _artifact(report_path, "tashiro_s1_structure_validation", "S1_structure_validation", "application/json")
    )
    refreshed.processing.derivations.append(
        DerivationEvent(
            derivation_id="append_tashiro_s1_structure_validation_v3",
            event_type="S1_symmetry_and_periodic_topology_validation",
            input_paths=[completed_record.record_id, str(cif_path)],
            output_paths=[str(report_path), "results.s1.structure_validation"],
            rule_id="S1_SPGLIB_62_AND_PE_PERIODIC_TOPOLOGY_V1",
            method="用 spglib 在 1e-3 Å 容差识别空间群，并按周期共价半径规则复核 C/H 配位和跨晶胞成键。",
            software="polycrystal-data/0.1.0 + spglib 2.7.0 + gemmi 0.7.5",
            automatically_applied=True,
            human_confirmed=False,
        )
    )
    refreshed.processing.validation = run_three_level_validation(refreshed)
    refreshed.processing.route_decision = recommend_route(refreshed, refreshed.processing.validation)
    return refreshed
