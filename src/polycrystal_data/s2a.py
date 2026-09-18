"""正式 S2a：固定链轴 c 的横向晶胞放松。"""

from __future__ import annotations

import json
import csv
import math
import re
from pathlib import Path

import gemmi

from .dft import _artifact, _write_text_new
from .crystallography import _infer_periodic_bonds, _spglib_check
from .models import (
    CellParameters,
    DataRole,
    DFTCalculationManifest,
    DFTCellControl,
    DerivationEvent,
    DerivedRecord,
    ProvenancedValue,
    SourceReference,
    StageName,
)
from .provenance import sha256_file
from .s0 import _correlation, _f_amplitude, _grouped_vectors, _scale_and_r1
from .validation import recommend_route, run_three_level_validation


QE_CELL_DOFREE_DOC = "https://www.quantum-espresso.org/Doc/INPUT_PW.html"


def _read_s1_cif(record: DerivedRecord):
    artifact = record.results.s1.structure_artifact
    if artifact is None:
        raise ValueError("S1 缺少结构文件。")
    path = Path(artifact.snapshot_path).resolve()
    if sha256_file(path).lower() != artifact.sha256.lower():
        raise ValueError("S1 CIF 当前哈希与登记值不一致。")
    block = gemmi.cif.read_file(str(path)).sole_block()
    cell = {
        "a": float(block.find_value("_cell_length_a")),
        "b": float(block.find_value("_cell_length_b")),
        "c": float(block.find_value("_cell_length_c")),
        "alpha": float(block.find_value("_cell_angle_alpha")),
        "beta": float(block.find_value("_cell_angle_beta")),
        "gamma": float(block.find_value("_cell_angle_gamma")),
    }
    labels = list(block.find_loop("_atom_site_label"))
    elements = list(block.find_loop("_atom_site_type_symbol"))
    xs = list(block.find_loop("_atom_site_fract_x"))
    ys = list(block.find_loop("_atom_site_fract_y"))
    zs = list(block.find_loop("_atom_site_fract_z"))
    atoms = [
        {"label": label, "element": element, "xyz": (float(x) % 1, float(y) % 1, float(z) % 1)}
        for label, element, x, y, z in zip(labels, elements, xs, ys, zs)
    ]
    return path, cell, atoms


def _input_text(record: DerivedRecord, calculation: str) -> str:
    _, cell, atoms = _read_s1_cif(record)
    calibration = record.processing.dft_calibration
    if calibration is None or calibration.status != "passed":
        raise ValueError("缺少已通过的 DFT 校准。")
    settings = calibration.settings
    pseudos = {item.element: item.filename for item in calibration.pseudopotentials}
    prefix = "tashiro_pe_s2a" if calculation == "vc-relax" else "tashiro_pe_s2a_precheck"
    lines = [
        "&CONTROL",
        f"  calculation = '{calculation}'",
        "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'",
        "  pseudo_dir = '/usr/share/espresso/pseudo'",
        f"  outdir = './scratch/{prefix}'",
        "  tstress = .true.",
        "  tprnfor = .true.",
        "  disk_io = 'low'",
    ]
    if calculation == "vc-relax":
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
            "  input_dft = 'PBE'",
            "  vdw_corr = 'grimme-d3'",
            "  dftd3_version = 3",
            "  occupations = 'fixed'",
            "  nosym = .false.",
            "/",
            "&ELECTRONS",
            f"  electron_maxstep = {settings.electron_maxstep}",
            f"  conv_thr = {settings.electronic_conv_thr_Ry:.1e}",
            f"  mixing_beta = {settings.mixing_beta:.2f}",
            "/",
        ]
    )
    if calculation == "vc-relax":
        lines.extend(
            [
                "&IONS",
                "  ion_dynamics = 'bfgs'",
                "/",
                "&CELL",
                "  cell_dynamics = 'bfgs'",
                "  press = 0.0",
                "  press_conv_thr = 0.5",
                "  cell_dofree = 'xy'",
                "/",
            ]
        )
    lines.extend(
        [
            "",
            "ATOMIC_SPECIES",
            f"C 12.011 {pseudos['C']}",
            f"H 1.008  {pseudos['H']}",
            "",
            "CELL_PARAMETERS angstrom",
            f"{cell['a']:.10f} 0.0000000000 0.0000000000",
            f"0.0000000000 {cell['b']:.10f} 0.0000000000",
            f"0.0000000000 0.0000000000 {cell['c']:.10f}",
            "",
            "ATOMIC_POSITIONS crystal",
        ]
    )
    lines.extend(f"{atom['element']} {atom['xyz'][0]:.10f} {atom['xyz'][1]:.10f} {atom['xyz'][2]:.10f}" for atom in atoms)
    kx, ky, kz = settings.k_grid
    ox, oy, oz = settings.k_offset
    lines.extend(["", "K_POINTS automatic", f"{kx} {ky} {kz} {ox} {oy} {oz}", ""])
    return "\n".join(lines)


def prepare_tashiro_s2a(s1_record: DerivedRecord, output_directory: str | Path) -> DerivedRecord:
    if s1_record.results.s1.status != "complete" or s1_record.results.s2a.status != "not_started":
        raise ValueError("只有完成 S1 且尚未开始 S2a 的记录可以准备 S2a。")
    if s1_record.results.s1.structure_validation.get("status") != "pass":
        raise ValueError("S1 空间群和周期连接尚未通过独立复核。")
    _, cell, atoms = _read_s1_cif(s1_record)
    output_dir = Path(output_directory).resolve()
    input_dir = output_dir / "inputs"
    vc_path = _write_text_new(input_dir / "tashiro_PE_S2a_transverse_vc_relax.in", _input_text(s1_record, "vc-relax"))
    precheck_path = _write_text_new(input_dir / "tashiro_PE_S2a_static_precheck.in", _input_text(s1_record, "scf"))
    vc_artifact = _artifact(vc_path, "tashiro_s2a_qe_vc_relax_input", "S2a_DFT_input", "text/plain")
    precheck_artifact = _artifact(precheck_path, "tashiro_s2a_qe_precheck_input", "S2a_DFT_precheck_input", "text/plain")

    prepared = s1_record.model_copy(deep=True)
    prepared.parent_record_id = s1_record.record_id
    prepared.record_id = "tashiro_1997_orthorhombic_pe_S2a_input_prepared_v1"
    prepared.results.s2a.status = "ready"
    prepared.results.s2a.cell = prepared.results.s1.cell.model_copy(deep=True)
    prepared.results.s2a.output_artifacts = [precheck_artifact]
    settings = prepared.processing.dft_calibration.settings.model_copy(
        update={"symmetry_handling": "nosym=false；保持并使用 S1 检出的 Pnma 对称性"}
    )
    prepared.results.s2a.dft_calculation = DFTCalculationManifest(
        calculation_id="tashiro_pe_S2a_qe_pbe_d3_v1",
        stage=StageName.S2A_TRANSVERSE,
        status="input_ready",
        parent_record_id=s1_record.record_id,
        settings=settings,
        pseudopotential_sha256_by_element={
            item.element: item.sha256 for item in prepared.processing.dft_calibration.pseudopotentials
        },
        fixed_cell=False,
        calculation_kind="vc-relax",
        cell_control=DFTCellControl(
            cell_dynamics="bfgs",
            cell_dofree="xy",
            target_pressure_kbar=0.0,
            pressure_conv_thr_kbar=0.5,
            fixed_axis="c",
            fixed_axis_length_angstrom=cell["c"],
            permitted_changes_zh="只允许正交晶胞的 a、b 长度改变；c=2.545 Å 和所有剪切/晶胞角固定。",
            documentation_url=QE_CELL_DOFREE_DOC,
        ),
        movable_atom_count=len(atoms),
        input_artifact=vc_artifact,
        precheck_input_artifact=precheck_artifact,
        run_command="mpirun -np 4 pw.x -in ../../inputs/tashiro_PE_S2a_transverse_vc_relax.in",
        working_directory=str(output_dir / "run" / "vc_relax"),
        created_from_paths=[
            "results.s1.structure_artifact",
            "results.s1.structure_validation",
            "processing.dft_calibration",
        ],
        notes_zh=[
            "官方 QE 定义：cell_dofree='xy' 只移动 v1_x 和 v2_y。",
            "c 轴为聚合物链周期，严格固定为 2.545 Å；不允许剪切。",
            "衍射不进入 DFT 能量或力，结束后再单独重算。",
        ],
    )
    prepared.results.s2a.notes = ["S2a 输入已准备，尚未宣称晶胞放松完成。"]
    prepared.processing.derivations.append(
        DerivationEvent(
            derivation_id="prepare_tashiro_s2a_qe_v1",
            event_type="DFT_S2a_input_generation",
            input_paths=[s1_record.record_id, str(s1_record.results.s1.structure_artifact.snapshot_path)],
            output_paths=[str(vc_path), str(precheck_path), "results.s2a"],
            rule_id="QE_VC_RELAX_CELL_DOFREE_XY_FIXED_CHAIN_C_V1",
            method="从正式 S1 CIF 生成 QE vc-relax；按 cell_dofree='xy' 仅放松 a、b，固定 c 和剪切分量。",
            software="polycrystal-data/0.1.0 + Quantum ESPRESSO 6.7MaX",
            database_version="QE INPUT_PW online documentation checked 2026-09-16",
            automatically_applied=True,
            human_confirmed=True,
        )
    )
    prepared.processing.validation = run_three_level_validation(prepared)
    prepared.processing.route_decision = recommend_route(prepared, prepared.processing.validation)
    return prepared


def register_s2a_precheck(record: DerivedRecord, output: str | Path) -> tuple[DerivedRecord, dict]:
    manifest = record.results.s2a.dft_calculation
    if record.results.s2a.status != "ready" or manifest is None or manifest.status != "input_ready":
        raise ValueError("S2a 尚未处于 input_ready 状态。")
    path = Path(output).resolve()
    text = path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE." not in text or "convergence has been achieved" not in text or "Error in routine" in text:
        raise ValueError("S2a 静态预检未正常完成电子自洽。")
    energies = re.findall(r"!\s+total energy\s+=\s+([-+0-9.Ee]+)\s+Ry", text)
    iterations = re.findall(r"convergence has been achieved in\s+(\d+) iterations", text)
    if not energies or not iterations:
        raise ValueError("S2a 预检缺少能量或迭代数。")
    summary = {
        "status": "passed",
        "total_energy_Ry": float(energies[-1]),
        "scf_iterations": int(iterations[-1]),
        "output_sha256": sha256_file(path),
    }
    checked = record.model_copy(deep=True)
    checked.parent_record_id = record.record_id
    checked.record_id = "tashiro_1997_orthorhombic_pe_S2a_precheck_passed_v1"
    checked.results.s2a.dft_calculation.status = "precheck_passed"
    checked.results.s2a.output_artifacts.append(
        _artifact(path, "tashiro_s2a_qe_precheck_output", "S2a_DFT_precheck_output", "text/plain")
    )
    checked.results.s2a.notes.append(
        f"正式参数静态预检通过：{summary['scf_iterations']} 次迭代，E={summary['total_energy_Ry']:.8f} Ry。"
    )
    checked.processing.derivations.append(
        DerivationEvent(
            derivation_id="register_tashiro_s2a_precheck_v1",
            event_type="DFT_S2a_static_precheck_validation",
            input_paths=[record.record_id, str(path)],
            output_paths=["results.s2a"],
            rule_id="QE_S2A_SCF_PRECHECK_V1",
            method="要求电子自洽、JOB DONE 且无 routine error。",
            automatically_applied=True,
        )
    )
    checked.processing.validation = run_three_level_validation(checked)
    checked.processing.route_decision = recommend_route(checked, checked.processing.validation)
    return checked, summary


def _parse_final_cell_and_positions(text: str):
    match = re.search(r"Begin final coordinates\s+(.*?)\s+End final coordinates", text, flags=re.DOTALL)
    if match is None:
        raise ValueError("S2a 输出缺少最终坐标块。")
    block = match.group(1)
    cell_match = re.search(r"CELL_PARAMETERS \(([^)]+)\)\s*\n([^\n]+)\n([^\n]+)\n([^\n]+)", block)
    pos_match = re.search(r"ATOMIC_POSITIONS \(crystal\)\s*\n(.*)", block, flags=re.DOTALL)
    if cell_match is None or pos_match is None:
        raise ValueError("S2a 最终块缺少晶胞或 crystal 分数坐标。")
    unit = cell_match.group(1).strip().lower()
    vectors = [[float(value) for value in cell_match.group(index).split()[:3]] for index in range(2, 5)]
    if unit.startswith("alat"):
        alat_match = re.search(r"alat=\s*([-+0-9.Ee]+)", unit)
        if alat_match is None:
            raise ValueError("无法解析最终晶胞的 alat。")
        factor = float(alat_match.group(1)) * 0.529177210903
        vectors = [[value * factor for value in row] for row in vectors]
    elif unit not in {"angstrom", "ang"}:
        raise ValueError(f"不支持的最终晶胞单位: {unit}")
    positions = []
    for line in pos_match.group(1).splitlines():
        fields = line.split()
        if len(fields) >= 4 and re.fullmatch(r"[A-Z][a-z]?", fields[0]):
            positions.append((fields[0], tuple(float(fields[i]) % 1.0 for i in range(1, 4))))
    return vectors, positions


def _cell_from_vectors(vectors) -> CellParameters:
    def norm(vector):
        return math.sqrt(sum(value * value for value in vector))

    def angle(first, second):
        dot = sum(x * y for x, y in zip(first, second))
        cosine = max(-1.0, min(1.0, dot / (norm(first) * norm(second))))
        return math.degrees(math.acos(cosine))

    return CellParameters(
        a_angstrom=norm(vectors[0]),
        b_angstrom=norm(vectors[1]),
        c_angstrom=norm(vectors[2]),
        alpha_deg=angle(vectors[1], vectors[2]),
        beta_deg=angle(vectors[0], vectors[2]),
        gamma_deg=angle(vectors[0], vectors[1]),
        crystal_system="orthorhombic",
    )


def complete_tashiro_s2a(
    precheck_record: DerivedRecord,
    vc_relax_output: str | Path,
    output_directory: str | Path,
) -> tuple[DerivedRecord, dict]:
    manifest = precheck_record.results.s2a.dft_calculation
    if manifest is None or manifest.status != "precheck_passed":
        raise ValueError("必须从 S2a precheck_passed 记录完成 S2a。")
    path = Path(vc_relax_output).resolve()
    text = path.read_text(encoding="utf-8", errors="replace")
    if "JOB DONE." not in text or "End of BFGS Geometry Optimization" not in text or "Error in routine" in text:
        raise ValueError("S2a vc-relax 没有正常收敛完成。")
    vectors, positions = _parse_final_cell_and_positions(text)
    final_cell = _cell_from_vectors(vectors)
    _, initial_cell, initial_atoms = _read_s1_cif(precheck_record)
    if len(positions) != len(initial_atoms):
        raise ValueError("S2a 最终原子数与 S1 不一致。")
    for (element, _), atom in zip(positions, initial_atoms):
        if element != atom["element"]:
            raise ValueError("S2a 最终元素顺序与 S1 不一致。")
    c_drift = final_cell.c_angstrom - initial_cell["c"]
    angle_deviation = max(abs(final_cell.alpha_deg - 90), abs(final_cell.beta_deg - 90), abs(final_cell.gamma_deg - 90))
    if abs(c_drift) > 1.0e-7 or angle_deviation > 1.0e-7:
        raise ValueError(f"S2a 违反固定 c/正交约束：dc={c_drift}, angle_dev={angle_deviation}")

    base_atoms = precheck_record.normalized.polymer_working_representation.coordinates.atoms
    final_atoms = [atom.model_copy(deep=True) for atom in base_atoms]
    for atom, (_, xyz) in zip(final_atoms, positions):
        atom.fractional_xyz = xyz
    cell_dict = final_cell.model_dump(mode="json")
    topology_atoms = [
        {"atom_site_id": atom.label, "element": atom.element, "fractional_xyz": list(atom.fractional_xyz)}
        for atom in final_atoms
    ]
    unit_cell = gemmi.UnitCell(
        final_cell.a_angstrom, final_cell.b_angstrom, final_cell.c_angstrom,
        final_cell.alpha_deg, final_cell.beta_deg, final_cell.gamma_deg,
    )
    sg_number, sg_symbol = _spglib_check(cell_dict, topology_atoms, 1.0e-3)
    bonds, bond_status, degrees = _infer_periodic_bonds(unit_cell, topology_atoms)

    dataset = next(item for item in precheck_record.normalized.experiment.datasets if item.kind == "hkl_fobs")
    calculated = [_f_amplitude(final_atoms, final_cell, reflection) for reflection in dataset.reflections]
    observed = [float(item.f_observed) for item in dataset.reflections]
    scale, r1_all, scaled = _scale_and_r1(observed, calculated)
    nonoverlap = [index for index, item in enumerate(dataset.reflections) if item.overlap_group is None]
    _, r1_nonoverlap, _ = _scale_and_r1(
        [observed[index] for index in nonoverlap], [calculated[index] for index in nonoverlap]
    )
    grouped_observed, grouped_calculated = _grouped_vectors(dataset.reflections, calculated)
    _, r1_grouped, _ = _scale_and_r1(grouped_observed, grouped_calculated)

    energies = re.findall(r"!\s+total energy\s+=\s+([-+0-9.Ee]+)\s+Ry", text)
    final_energy = re.findall(r"Final (?:energy|enthalpy)\s+=\s+([-+0-9.Ee]+)\s+Ry", text)
    forces = re.findall(r"Total force\s+=\s+([-+0-9.Ee]+)", text)
    gradients = re.findall(r"Gradient error\s+=\s+([-+0-9.Ee]+)", text)
    cycles = re.findall(r"bfgs converged in\s+(\d+) scf cycles and\s+(\d+) bfgs steps", text)
    pressures = re.findall(r"\(kbar\)\s+P=\s*([-+0-9.Ee]+)", text)
    if not energies or not forces or not cycles:
        raise ValueError("S2a 输出缺少能量、力或 BFGS 步数。")
    # vc-relax 结束后 QE 会在重建 G 向量的最终晶胞上再做一次 SCF；阶段能量取这次
    # 最后 SCF，而优化器的 Final enthalpy 另行保存，避免混淆两个不同数值。
    energy = float(energies[-1])
    optimizer_final_enthalpy = float(final_energy[-1]) if final_energy else None
    scf_cycles, bfgs_steps = (int(value) for value in cycles[-1])
    force_vectors = [
        tuple(float(value) for value in match)
        for match in re.findall(
            r"atom\s+\d+\s+type\s+\d+\s+force\s+=\s+([-+0-9.Ee]+)\s+([-+0-9.Ee]+)\s+([-+0-9.Ee]+)",
            text,
        )
    ]
    final_force_vectors = force_vectors[-len(final_atoms):]
    max_atom_force_ry_bohr = max(
        math.sqrt(x * x + y * y + z * z) for x, y, z in final_force_vectors
    )
    stress_blocks = re.findall(
        r"total\s+stress[^\n]*P=\s*([-+0-9.Ee]+)\s*\n([^\n]+\n[^\n]+\n[^\n]+)",
        text,
        flags=re.IGNORECASE,
    )
    final_stress_rows = [[float(value) for value in line.split()] for line in stress_blocks[-1][1].splitlines()]
    final_stress_kbar = [row[3:6] for row in final_stress_rows]
    max_transverse_stress_kbar = max(abs(final_stress_kbar[0][0]), abs(final_stress_kbar[1][1]))
    fixed_c_stress_kbar = final_stress_kbar[2][2]

    output_dir = Path(output_directory).resolve()
    cif_path = output_dir / "structure" / "tashiro_PE_S2a_fixed_c_transverse_relaxed_P1.cif"
    lines = [
        "data_tashiro_pe_S2a_fixed_c_transverse_relaxed",
        "# S2a PBE-D3 vc-relax: a,b and atoms relaxed; chain-axis c fixed.",
        "_audit_creation_method 'polycrystal-data QE PBE-D3 S2a v1'",
        f"_cell_length_a {final_cell.a_angstrom:.10f}",
        f"_cell_length_b {final_cell.b_angstrom:.10f}",
        f"_cell_length_c {final_cell.c_angstrom:.10f}",
        f"_cell_angle_alpha {final_cell.alpha_deg:.10f}",
        f"_cell_angle_beta {final_cell.beta_deg:.10f}",
        f"_cell_angle_gamma {final_cell.gamma_deg:.10f}",
        "_space_group_name_H-M_alt 'P 1'", "loop_", "_space_group_symop_id",
        "_space_group_symop_operation_xyz", "1 'x,y,z'", "loop_", "_atom_site_label",
        "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z",
        "_atom_site_occupancy",
    ]
    for atom in final_atoms:
        x, y, z = atom.fractional_xyz
        lines.append(f"{atom.label} {atom.element} {x:.10f} {y:.10f} {z:.10f} 1")
    _write_text_new(cif_path, "\n".join(lines) + "\n")

    csv_path = output_dir / "diffraction" / "tashiro_S2a_Fcalc_59_rows.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["reflection_id", "h", "k", "l", "overlap_group", "F_observed", "F_calculated_S2a_raw", "F_calculated_S2a_scaled"])
        for reflection, raw, scaled_value in zip(dataset.reflections, calculated, scaled):
            writer.writerow([reflection.reflection_id, reflection.h, reflection.k, reflection.l, reflection.overlap_group, reflection.f_observed, raw, scaled_value])

    structure_validation = {
        "status": "pass" if sg_number == 62 and bond_status == "pass" else "warning",
        "detected_space_group_number": sg_number,
        "detected_space_group_symbol": sg_symbol,
        "spglib_symprec_angstrom": 1.0e-3,
        "periodic_bond_status": bond_status,
        "periodic_bond_count": len(bonds),
        "coordination_numbers": degrees,
        "fixed_c_drift_angstrom": c_drift,
        "maximum_angle_deviation_deg": angle_deviation,
    }
    diffraction = {
        "row_count": len(dataset.reflections),
        "scale_to_Fobs": scale,
        "R1_all_59_rows": r1_all,
        "R1_nonoverlap_rows": r1_nonoverlap,
        "R1_overlap_intensity_grouped": r1_grouped,
        "pearson_F_all_rows": _correlation(observed, scaled),
        "adp_treatment": "沿用 S0 实验 ADP 仅用于阶段后同口径评分。",
    }
    summary = {
        "status": "S2a_complete",
        "job_done": True,
        "bfgs_converged": True,
        "final_energy_Ry": energy,
        "optimizer_final_enthalpy_Ry": optimizer_final_enthalpy,
        "energy_value_policy_zh": "阶段能量采用最终晶胞重建 G 向量后的末次 SCF；优化器 Final enthalpy 单独保存。",
        "final_total_force_Ry_per_bohr": float(forces[-1]),
        "final_max_atom_force_Ry_per_bohr": max_atom_force_ry_bohr,
        "gradient_error_Ry_per_bohr": float(gradients[-1]) if gradients else None,
        "scf_cycles": scf_cycles,
        "bfgs_steps": bfgs_steps,
        "final_pressure_kbar": float(pressures[-1]) if pressures else None,
        "final_stress_tensor_kbar": final_stress_kbar,
        "maximum_allowed_transverse_stress_kbar": max_transverse_stress_kbar,
        "fixed_c_axis_stress_kbar": fixed_c_stress_kbar,
        "initial_cell_angstrom": initial_cell,
        "final_cell": final_cell.model_dump(mode="json"),
        "a_change_percent": (final_cell.a_angstrom / initial_cell["a"] - 1) * 100,
        "b_change_percent": (final_cell.b_angstrom / initial_cell["b"] - 1) * 100,
        "c_change_percent": (final_cell.c_angstrom / initial_cell["c"] - 1) * 100,
        "volume_change_percent": (final_cell.volume_angstrom3 / precheck_record.results.s1.cell.volume_angstrom3 - 1) * 100,
        "structure_validation": structure_validation,
        "diffraction": diffraction,
        "qe_output_sha256": sha256_file(path),
    }
    summary_path = output_dir / "reports" / "tashiro_S2a_summary_v1.json"
    _write_text_new(summary_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    completed = precheck_record.model_copy(deep=True)
    completed.parent_record_id = precheck_record.record_id
    completed.record_id = "tashiro_1997_orthorhombic_pe_S2a_complete_v1"
    completed.results.s2a.status = "complete"
    completed.results.s2a.dft_calculation.status = "complete"
    completed.results.s2a.structure_artifact = _artifact(cif_path, "tashiro_s2a_relaxed_cif", "S2a_structure", "chemical/x-cif")
    completed.results.s2a.output_artifacts.extend(
        [
            _artifact(path, "tashiro_s2a_qe_vc_relax_output", "S2a_DFT_output", "text/plain"),
            _artifact(csv_path, "tashiro_s2a_fcalc_table", "S2a_diffraction_table", "text/csv"),
            _artifact(summary_path, "tashiro_s2a_summary", "S2a_summary", "application/json"),
        ]
    )
    completed.results.s2a.cell = final_cell
    completed.results.s2a.energy = ProvenancedValue(
        value=energy,
        unit="Ry per C4H8 cell",
        role=DataRole.MODEL_DERIVED_QUANTITY,
        used_as="S2a fixed-chain-axis transverse-relaxed DFT energy",
        sources=[SourceReference(source_type="Quantum ESPRESSO output", source_location=str(path), confidence=1.0)],
    )
    completed.results.s2a.maximum_force_eV_per_angstrom = (
        max_atom_force_ry_bohr * 13.605693122994 / 0.529177210903
    )
    completed.results.s2a.maximum_stress_GPa = max_transverse_stress_kbar * 0.1
    completed.results.s2a.diffraction_metrics = diffraction
    completed.results.s2a.structure_validation = structure_validation
    completed.results.s2a.notes.extend(
        [
            "S2a 只放松 a、b 和原子；c 与正交角保持固定。",
            "阶段后 Fcalc 沿用 S0 实验 ADP；衍射没有进入 DFT。",
        ]
    )
    completed.processing.derivations.append(
        DerivationEvent(
            derivation_id="complete_tashiro_s2a_qe_v1",
            event_type="DFT_S2a_completion_and_post_validation",
            input_paths=[precheck_record.record_id, str(path)],
            output_paths=[str(cif_path), str(csv_path), str(summary_path), "results.s2a"],
            rule_id="QE_S2A_XY_RELAX_FIXED_C_POST_VALIDATION_V1",
            method="解析收敛 vc-relax，验证 c/角约束、空间群和周期拓扑，并对相同 59 条反射重算 Fcalc。",
            software="polycrystal-data/0.1.0 + Quantum ESPRESSO 6.7MaX",
            automatically_applied=True,
        )
    )
    completed.processing.validation = run_three_level_validation(completed)
    completed.processing.route_decision = recommend_route(completed, completed.processing.validation)
    return completed, summary
