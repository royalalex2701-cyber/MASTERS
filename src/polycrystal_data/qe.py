"""Quantum ESPRESSO 阶段输入生成器。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi

from .compute_setup import COMMON_ATOMIC_MASSES, _cell_vectors


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _qe_input(case: dict[str, Any], *, prefix: str = "tashiro_pe_S1_fixed_cell") -> str:
    representation = case["representations"]["working"]
    cell = representation["cell"]
    atoms = representation["atoms"]
    if any(atom["occupancy"] != 1.0 for atom in atoms):
        raise ValueError("S1 常规 DFT 输入要求确定的满占位原子模型")
    elements = sorted(set(atom["element"] for atom in atoms))
    pseudo_defaults = {
        "C": (12.011, "C.pbe-n-kjpaw_psl.1.0.0.UPF"),
        "H": (1.008, "H.pbe-rrkjus_psl.1.0.0.UPF"),
    }
    unsupported = sorted(set(elements) - set(pseudo_defaults))
    if unsupported:
        raise ValueError(
            "尚未为这些元素完成赝势与截断能校准：" + ", ".join(unsupported)
        )
    lines = [
        "&CONTROL",
        "  calculation = 'relax'",
        "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'",
        "  pseudo_dir = '/usr/share/espresso/pseudo'",
        "  outdir = './tmp'",
        "  tstress = .true.",
        "  tprnfor = .true.",
        "  disk_io = 'low'",
        "  nstep = 100",
        "  etot_conv_thr = 1.0d-5",
        "  forc_conv_thr = 1.0d-4",
        "/",
        "&SYSTEM",
        "  ibrav = 0",
        f"  nat = {len(atoms)}",
        f"  ntyp = {len(elements)}",
        "  ecutwfc = 70.0",
        "  ecutrho = 560.0",
        "  input_dft = 'PBE'",
        "  vdw_corr = 'grimme-d3'",
        "  dftd3_version = 3",
        "  occupations = 'fixed'",
        "  nosym = .false.",
        "/",
        "&ELECTRONS",
        "  electron_maxstep = 200",
        "  conv_thr = 1.0d-8",
        "  mixing_beta = 0.30",
        "/",
        "&IONS",
        "  ion_dynamics = 'bfgs'",
        "/",
        "",
        "ATOMIC_SPECIES",
    ]
    for element in elements:
        mass, filename = pseudo_defaults[element]
        lines.append(f"{element} {mass:.6f} {filename}")
    lines.extend([
        "",
        "CELL_PARAMETERS angstrom",
        f"{cell['a_angstrom']:.10f} 0.0000000000 0.0000000000",
        f"0.0000000000 {cell['b_angstrom']:.10f} 0.0000000000",
        f"0.0000000000 0.0000000000 {cell['c_angstrom']:.10f}",
        "",
        "ATOMIC_POSITIONS crystal",
    ])
    for atom in atoms:
        x, y, z = atom["fractional_xyz"]
        lines.append(f"{atom['element']} {x:.12f} {y:.12f} {z:.12f}")
    lines.extend(["", "K_POINTS automatic", "2 3 6 0 0 0", ""])
    return "\n".join(lines)


def _qe_input_from_baseline(case: dict[str, Any], baseline: dict[str, Any], *, prefix: str) -> str:
    representation = case["representations"]["working"]
    cell, atoms = representation["cell"], representation["atoms"]
    if not atoms or any(atom.get("occupancy") != 1.0 for atom in atoms):
        raise ValueError("正式 S1 要求完整且确定的满占位全晶胞原子模型。")
    method = baseline["method"]
    pseudo_by_element = {item["element"]: item for item in baseline["pseudopotentials"]}
    elements = sorted({atom["element"] for atom in atoms})
    if set(elements) != set(pseudo_by_element):
        raise ValueError("当前结构元素与冻结 DFT 基线中的 UPF 元素不一致。")
    missing_mass = [element for element in elements if element not in COMMON_ATOMIC_MASSES]
    if missing_mass:
        raise ValueError("缺少这些元素的原子质量：" + "、".join(missing_mass))
    lines = [
        "&CONTROL", "  calculation = 'relax'", "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'", f"  pseudo_dir = '{method['pseudo_dir']}'", f"  outdir = './scratch/{prefix}'",
        "  tstress = .true.", "  tprnfor = .true.", "  disk_io = 'low'", "  nstep = 100",
        f"  etot_conv_thr = {method['energy_conv_thr_Ry']:.1e}",
        f"  forc_conv_thr = {method['force_conv_thr_Ry_per_bohr']:.1e}", "/",
        "&SYSTEM", "  ibrav = 0", f"  nat = {len(atoms)}", f"  ntyp = {len(elements)}",
        f"  ecutwfc = {method['ecutwfc_Ry']:.1f}", f"  ecutrho = {method['ecutrho_Ry']:.1f}",
        f"  input_dft = '{method['exchange_correlation']}'", "  vdw_corr = 'grimme-d3'",
        f"  dftd3_version = {method['dispersion_version']}", f"  occupations = '{method['occupations']}'",
        "  nosym = .true.", "/", "&ELECTRONS", f"  electron_maxstep = {method['electron_maxstep']}",
        f"  conv_thr = {method['electronic_conv_thr_Ry']:.1e}", f"  mixing_beta = {method['mixing_beta']:.2f}",
        "/", "&IONS", f"  ion_dynamics = '{method['ionic_dynamics']}'", "/", "", "ATOMIC_SPECIES",
    ]
    for element in elements:
        lines.append(f"{element} {COMMON_ATOMIC_MASSES[element]:.8f} {pseudo_by_element[element]['filename']}")
    lines.extend(["", "CELL_PARAMETERS angstrom"])
    for vector in _cell_vectors(cell):
        lines.append(" ".join(f"{value:.10f}" for value in vector))
    lines.extend(["", "ATOMIC_POSITIONS crystal"])
    for atom in atoms:
        x, y, z = (float(value) % 1.0 for value in atom["fractional_xyz"])
        lines.append(f"{atom['element']} {x:.12f} {y:.12f} {z:.12f}")
    kx, ky, kz = method["k_grid"]; ox, oy, oz = method["k_offset"]
    lines.extend(["", "K_POINTS automatic", f"{kx} {ky} {kz} {ox} {oy} {oz}", ""])
    return "\n".join(lines)


def build_s1_fixed_cell_qe(
    case_path: str | Path, s0_record_path: str | Path, output_dir: str | Path,
    dft_baseline_path: str | Path | None = None,
) -> dict[str, Any]:
    case_path = Path(case_path)
    s0_record_path = Path(s0_record_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s0 = json.loads(s0_record_path.read_text(encoding="utf-8"))
    baseline_path = Path(dft_baseline_path).resolve(strict=True) if dft_baseline_path else None
    baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path else None
    if baseline and (baseline.get("schema_id") != "urn:masters:schema:dft-baseline:1.0.0" or baseline.get("status") != "frozen"):
        raise ValueError("所选文件不是已冻结的 MASTERS DFT 参数基线。")
    if baseline and baseline.get("case_id") != case.get("case_id"):
        raise ValueError("DFT 参数基线与当前 case 不一致。")
    if case["route_decision"]["status"] != "ready_for_s0" or s0["stage"] not in {"S0_reported", "S0_generated"}:
        raise ValueError("只有已确认并完成 S0 的任务才能生成 S1")

    candidate_context = case.get("candidate_context") or {}
    stem = "masters_S1_fixed_cell" if baseline else "tashiro_pe_S1_fixed_cell"
    prefix = "masters_S1_fixed_cell" if baseline else "tashiro_pe_S1_fixed_cell"
    if candidate_context:
        safe_candidate = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in str(candidate_context["candidate_id"])
        )
        stem = "candidate_S1_fixed_cell"
        prefix = ("cand_" + safe_candidate)[-48:]
    input_path = output_dir / f"{stem}.in"
    input_path.write_text(
        _qe_input_from_baseline(case, baseline, prefix=prefix) if baseline else _qe_input(case, prefix=prefix),
        encoding="utf-8",
    )
    runner_path = output_dir / "run_S1_fixed_cell.sh"
    scratch_directory = f"scratch/{prefix}" if baseline else "tmp"
    runner_path.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "__SCRATCH__"
input="__INPUT__"
output="__OUTPUT__"
mpirun -np 4 pw.x -in "$input" | tee "$output"
grep -q "JOB DONE" "$output"
grep -q "End of BFGS Geometry Optimization" "$output"
echo "MASTERS_S1_FIXED_CELL_OK"
""".replace("__SCRATCH__", scratch_directory).replace("__INPUT__", f"{stem}.in").replace("__OUTPUT__", f"{stem}.out"),
        encoding="utf-8",
        newline="\n",
    )
    if baseline:
        method = {
            "calculation": "relax", "cell_policy": "fixed_to_experimental_S0", "ion_dynamics": "BFGS",
            "symmetry_policy": baseline["method"]["symmetry_handling"],
            "exchange_correlation": baseline["method"]["exchange_correlation"],
            "dispersion": f"{baseline['method']['dispersion']} version {baseline['method']['dispersion_version']}",
            "ecutwfc_Ry": baseline["method"]["ecutwfc_Ry"], "ecutrho_Ry": baseline["method"]["ecutrho_Ry"],
            "k_points": baseline["method"]["k_grid"], "k_point_shift": baseline["method"]["k_offset"],
            "scf_conv_thr_Ry": baseline["method"]["electronic_conv_thr_Ry"],
            "energy_conv_thr_Ry": baseline["method"]["energy_conv_thr_Ry"],
            "force_conv_thr_Ry_per_Bohr": baseline["method"]["force_conv_thr_Ry_per_bohr"],
        }
        pseudopotentials: dict[str, Any] = {
            item["element"]: item["filename"] for item in baseline["pseudopotentials"]
        }
        pseudopotentials["directory"] = baseline["method"]["pseudo_dir"]
        parameter_basis = [
            f"冻结 DFT 基线：{baseline['baseline_id']}。",
            f"截断能收敛结果选择 {baseline['method']['ecutwfc_Ry']}/{baseline['method']['ecutrho_Ry']} Ry。",
            "k 点收敛结果选择 " + "x".join(str(value) for value in baseline["method"]["k_grid"]) + "。",
            "S1 固定 S0 实验晶胞，只优化原子坐标。",
        ]
    else:
        method = {
            "calculation": "relax", "cell_policy": "fixed_to_experimental_S0", "ion_dynamics": "BFGS",
            "symmetry_policy": "preserve_detected_input_symmetry", "exchange_correlation": "PBE",
            "dispersion": "Grimme D3 version 3", "ecutwfc_Ry": 70.0, "ecutrho_Ry": 560.0,
            "k_points": [2, 3, 6], "k_point_shift": [0, 0, 0], "scf_conv_thr_Ry": 1e-8,
            "energy_conv_thr_Ry": 1e-5, "force_conv_thr_Ry_per_Bohr": 1e-4,
        }
        pseudopotentials = {"C": "C.pbe-n-kjpaw_psl.1.0.0.UPF", "H": "H.pbe-rrkjus_psl.1.0.0.UPF", "directory": "/usr/share/espresso/pseudo"}
        parameter_basis = ["同一聚乙烯晶胞的截断能测试选择 70/560 Ry。", "同一聚乙烯晶胞的 k 点测试选择 2x3x6。", "S1 固定 S0 实验晶胞，只优化原子坐标。"]
    manifest = {
        "record_type": "polycryst_stage_input",
        "stage": "S1_fixed_cell",
        "status": "ready_to_run",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
        "parent_s0": {"path": str(s0_record_path.resolve()), "sha256": _sha256(s0_record_path)},
        "engine": {"name": "Quantum ESPRESSO pw.x", "expected_version": "6.7MaX"},
        "method": method, "pseudopotentials": pseudopotentials,
        "artifacts": {
            "qe_input": str(input_path.resolve()),
            "runner": str(runner_path.resolve()),
            "expected_output": str((output_dir / f"{stem}.out").resolve()),
        },
        "parameter_basis": parameter_basis,
    }
    if baseline_path:
        manifest["dft_baseline"] = {"path": str(baseline_path), "sha256": _sha256(baseline_path)}
    manifest_path = output_dir / "S1_input_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _atoms_from_review_cif(path: Path) -> tuple[dict[str, float], list[tuple[str, list[float]]]]:
    document = gemmi.cif.read_file(str(path))
    block = document.sole_block()
    cell = {
        "a_angstrom": float(block.find_value("_cell_length_a")),
        "b_angstrom": float(block.find_value("_cell_length_b")),
        "c_angstrom": float(block.find_value("_cell_length_c")),
        "alpha_deg": float(block.find_value("_cell_angle_alpha")),
        "beta_deg": float(block.find_value("_cell_angle_beta")),
        "gamma_deg": float(block.find_value("_cell_angle_gamma")),
    }
    elements = list(block.find_loop("_atom_site_type_symbol"))
    xs = list(block.find_loop("_atom_site_fract_x"))
    ys = list(block.find_loop("_atom_site_fract_y"))
    zs = list(block.find_loop("_atom_site_fract_z"))
    atoms = [(element, [float(x), float(y), float(z)]) for element, x, y, z in zip(elements, xs, ys, zs)]
    return cell, atoms


def _inherited_dft_baseline(
    stage_record: dict[str, Any], parent_manifest_key: str, case: dict[str, Any]
) -> tuple[dict[str, Any] | None, Path | None]:
    """沿父阶段输入清单继承已经冻结的 DFT 参数基线。"""

    manifest_ref = (stage_record.get("parents") or {}).get(parent_manifest_key) or {}
    manifest_path_text = manifest_ref.get("path")
    if not manifest_path_text:
        return None, None
    manifest_path = Path(manifest_path_text).resolve(strict=True)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    baseline_ref = manifest.get("dft_baseline") or {}
    baseline_path_text = baseline_ref.get("path")
    if not baseline_path_text:
        return None, None
    baseline_path = Path(baseline_path_text).resolve(strict=True)
    if baseline_ref.get("sha256") and baseline_ref["sha256"] != _sha256(baseline_path):
        raise ValueError("父阶段引用的 DFT 参数基线校验值不一致。")
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    if baseline.get("status") != "frozen" or baseline.get("case_id") != case.get("case_id"):
        raise ValueError("父阶段的 DFT 参数基线未冻结或与当前 case 不一致。")
    return baseline, baseline_path


def _vc_relax_input(
    *, cell: dict[str, float], atoms: list[tuple[str, list[float]]],
    baseline: dict[str, Any] | None, prefix: str, cell_dofree: str,
) -> tuple[str, dict[str, Any], dict[str, str], str]:
    """生成 S2a/S2b 共用的受控 vc-relax 输入及可追溯参数。"""

    if baseline:
        frozen = baseline["method"]
        pseudo_by_element = {item["element"]: item for item in baseline["pseudopotentials"]}
        method = {
            "exchange_correlation": frozen["exchange_correlation"],
            "dispersion": f"{frozen['dispersion']} version {frozen['dispersion_version']}",
            "ecutwfc_Ry": frozen["ecutwfc_Ry"], "ecutrho_Ry": frozen["ecutrho_Ry"],
            "k_points": frozen["k_grid"], "k_point_shift": frozen["k_offset"],
            "scf_conv_thr_Ry": frozen["electronic_conv_thr_Ry"],
            "energy_conv_thr_Ry": frozen["energy_conv_thr_Ry"],
            "force_conv_thr_Ry_per_Bohr": frozen["force_conv_thr_Ry_per_bohr"],
        }
        pseudo_dir = frozen["pseudo_dir"]
        electron_maxstep = frozen["electron_maxstep"]
        mixing_beta = frozen["mixing_beta"]
        nosym = ".true."
        scratch = f"scratch/{prefix}"
    else:
        pseudo_by_element = {
            "C": {"filename": "C.pbe-n-kjpaw_psl.1.0.0.UPF"},
            "H": {"filename": "H.pbe-rrkjus_psl.1.0.0.UPF"},
        }
        method = {
            "exchange_correlation": "PBE", "dispersion": "Grimme D3 version 3",
            "ecutwfc_Ry": 70.0, "ecutrho_Ry": 560.0,
            "k_points": [2, 3, 6], "k_point_shift": [0, 0, 0],
            "scf_conv_thr_Ry": 1e-8, "energy_conv_thr_Ry": 1e-5,
            "force_conv_thr_Ry_per_Bohr": 1e-4,
        }
        pseudo_dir, electron_maxstep, mixing_beta, nosym, scratch = "/usr/share/espresso/pseudo", 200, 0.30, ".false.", "tmp"
    elements = sorted({element for element, _ in atoms})
    missing = [element for element in elements if element not in pseudo_by_element or element not in COMMON_ATOMIC_MASSES]
    if missing:
        raise ValueError("S2 缺少元素质量或已确认 UPF：" + ", ".join(missing))
    lines = [
        "&CONTROL", "  calculation = 'vc-relax'", "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'", f"  pseudo_dir = '{pseudo_dir}'", f"  outdir = './{scratch}'",
        "  tstress = .true.", "  tprnfor = .true.", "  disk_io = 'low'", "  nstep = 100",
        f"  etot_conv_thr = {method['energy_conv_thr_Ry']:.8e}",
        f"  forc_conv_thr = {method['force_conv_thr_Ry_per_Bohr']:.8e}", "/", "&SYSTEM", "  ibrav = 0",
        f"  nat = {len(atoms)}", f"  ntyp = {len(elements)}",
        f"  ecutwfc = {method['ecutwfc_Ry']}", f"  ecutrho = {method['ecutrho_Ry']}",
        f"  input_dft = '{method['exchange_correlation']}'", "  vdw_corr = 'grimme-d3'", "  dftd3_version = 3",
        "  occupations = 'fixed'", f"  nosym = {nosym}", "/", "&ELECTRONS",
        f"  electron_maxstep = {electron_maxstep}", f"  conv_thr = {method['scf_conv_thr_Ry']:.8e}",
        f"  mixing_beta = {mixing_beta:.4f}", "/", "&IONS", "  ion_dynamics = 'bfgs'", "/", "&CELL",
        "  cell_dynamics = 'bfgs'", "  press = 0.0", "  press_conv_thr = 0.5",
        f"  cell_dofree = '{cell_dofree}'", "/", "", "ATOMIC_SPECIES",
    ]
    for element in elements:
        lines.append(f"{element} {COMMON_ATOMIC_MASSES[element]:.8f} {pseudo_by_element[element]['filename']}")
    lines.extend(["", "CELL_PARAMETERS angstrom"])
    for vector in _cell_vectors(cell):
        lines.append(" ".join(f"{value:.10f}" for value in vector))
    lines.extend(["", "ATOMIC_POSITIONS crystal"])
    lines.extend(f"{element} {xyz[0]:.12f} {xyz[1]:.12f} {xyz[2]:.12f}" for element, xyz in atoms)
    kx, ky, kz = method["k_points"]; ox, oy, oz = method["k_point_shift"]
    lines.extend(["", "K_POINTS automatic", f"{kx} {ky} {kz} {ox} {oy} {oz}", ""])
    pseudopotentials = {element: pseudo_by_element[element]["filename"] for element in elements}
    pseudopotentials["directory"] = pseudo_dir
    return "\n".join(lines), method, pseudopotentials, scratch


def build_s2a_transverse_qe(
    case_path: str | Path, s1_record_path: str | Path, output_dir: str | Path
) -> dict[str, Any]:
    case_path, s1_record_path, output_dir = Path(case_path), Path(s1_record_path), Path(output_dir)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s1 = json.loads(s1_record_path.read_text(encoding="utf-8"))
    if s1["stage"] != "S1_fixed_cell" or s1["status"] not in {"complete", "complete_with_warnings"}:
        raise ValueError("只有已完成的 S1 才能生成 S2a")
    cif_path = Path(s1["structure_validation"]["cif"])
    cell, atoms = _atoms_from_review_cif(cif_path)
    baseline, baseline_path = _inherited_dft_baseline(s1, "S1_input_manifest", case)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = "masters_S2a_transverse" if baseline else "tashiro_pe_S2a_transverse"
    input_text, frozen_method, pseudopotentials, scratch = _vc_relax_input(
        cell=cell, atoms=atoms, baseline=baseline, prefix=stem, cell_dofree="xy",
    )
    input_path = output_dir / f"{stem}.in"
    input_path.write_text(input_text, encoding="utf-8")
    runner_path = output_dir / "run_S2a_transverse.sh"
    runner_path.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "__SCRATCH__"
mpirun -np 4 pw.x -in __STEM__.in | tee __STEM__.out
grep -q "JOB DONE" __STEM__.out
grep -q "End of BFGS Geometry Optimization" __STEM__.out
echo "MASTERS_S2A_TRANSVERSE_OK"
""".replace("__SCRATCH__", scratch).replace("__STEM__", stem),
        encoding="utf-8", newline="\n",
    )
    manifest = {
        "record_type": "polycryst_stage_input", "stage": "S2a_transverse_relax",
        "status": "ready_to_run", "created_at": datetime.now(timezone.utc).isoformat(),
        "case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
        "parent_S1": {"path": str(s1_record_path.resolve()), "sha256": _sha256(s1_record_path)},
        "engine": {"name": "Quantum ESPRESSO pw.x", "expected_version": "6.7MaX"},
        "method": {
            "calculation": "vc-relax", "cell_dynamics": "BFGS", "ion_dynamics": "BFGS",
            "cell_dofree": "xy", "fixed_chain_axis": "c", "fixed_c_angstrom": cell["c_angstrom"],
            "angle_policy": "orthorhombic axes remain orthogonal; no shear freedom",
            "target_pressure_kbar": 0.0, "pressure_convergence_kbar": 0.5,
            **frozen_method,
        },
        "pseudopotentials": pseudopotentials,
        "cell_dofree_basis": {
            "source": "Quantum ESPRESSO official INPUT_PW documentation",
            "url": "https://www.quantum-espresso.org/Doc/INPUT_PW.html#cell_dofree",
            "interpretation": "xy moves only v1_x and v2_y; v3_z (polymer c period) and shear components remain fixed.",
        },
        "artifacts": {
            "qe_input": str(input_path.resolve()), "runner": str(runner_path.resolve()),
            "expected_output": str((output_dir / f"{stem}.out").resolve()),
        },
    }
    if baseline_path:
        manifest["dft_baseline"] = {"path": str(baseline_path), "sha256": _sha256(baseline_path)}
    (output_dir / "S2a_input_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def build_s2b_full_lengths_qe(
    case_path: str | Path, s2a_record_path: str | Path, output_dir: str | Path
) -> dict[str, Any]:
    """从 S2a 结构生成只改变 a、b、c 三个长度的 S2b 输入。"""
    case_path, s2a_record_path, output_dir = Path(case_path), Path(s2a_record_path), Path(output_dir)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    s2a = json.loads(s2a_record_path.read_text(encoding="utf-8"))
    if s2a["stage"] != "S2a_transverse_relax" or s2a["status"] not in {"complete", "complete_with_warnings"}:
        raise ValueError("只有已完成的 S2a 才能生成 S2b")
    if not s2a["decision"]["proceed_to_S2b"]:
        raise ValueError("S2a 阶段判定不允许自动进入 S2b")
    cif_path = Path(s2a["structure_validation"]["cif"])
    cell, atoms = _atoms_from_review_cif(cif_path)
    baseline, baseline_path = _inherited_dft_baseline(s2a, "S2a_input_manifest", case)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = "masters_S2b_full_lengths" if baseline else "tashiro_pe_S2b_full_lengths"
    input_text, frozen_method, pseudopotentials, scratch = _vc_relax_input(
        cell=cell, atoms=atoms, baseline=baseline, prefix=stem, cell_dofree="xyz",
    )
    input_path = output_dir / f"{stem}.in"
    input_path.write_text(input_text, encoding="utf-8")
    runner_path = output_dir / "run_S2b_full_lengths.sh"
    runner_path.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "__SCRATCH__"
mpirun -np 4 pw.x -in __STEM__.in | tee __STEM__.out
grep -q "JOB DONE" __STEM__.out
grep -q "End of BFGS Geometry Optimization" __STEM__.out
echo "MASTERS_S2B_FULL_LENGTHS_OK"
""".replace("__SCRATCH__", scratch).replace("__STEM__", stem),
        encoding="utf-8", newline="\n",
    )
    manifest = {
        "record_type": "polycryst_stage_input", "stage": "S2b_full_lengths_relax",
        "status": "ready_to_run", "created_at": datetime.now(timezone.utc).isoformat(),
        "case": {"path": str(case_path.resolve()), "sha256": _sha256(case_path)},
        "parent_S2a": {"path": str(s2a_record_path.resolve()), "sha256": _sha256(s2a_record_path)},
        "engine": {"name": "Quantum ESPRESSO pw.x", "expected_version": "6.7MaX"},
        "method": {
            "calculation": "vc-relax", "cell_dynamics": "BFGS", "ion_dynamics": "BFGS",
            "cell_dofree": "xyz", "free_lengths": ["a", "b", "c"],
            "angle_policy": "orthorhombic axes remain orthogonal; no shear freedom",
            "target_pressure_kbar": 0.0, "pressure_convergence_kbar": 0.5,
            **frozen_method,
        },
        "pseudopotentials": pseudopotentials,
        "cell_dofree_basis": {
            "source": "Quantum ESPRESSO official INPUT_PW documentation",
            "url": "https://www.quantum-espresso.org/Doc/INPUT_PW.html#cell_dofree",
            "interpretation": "xyz moves only v1_x, v2_y and v3_z; all three orthorhombic lengths vary while shear and angles remain fixed.",
        },
        "artifacts": {
            "qe_input": str(input_path.resolve()), "runner": str(runner_path.resolve()),
            "expected_output": str((output_dir / f"{stem}.out").resolve()),
        },
    }
    if baseline_path:
        manifest["dft_baseline"] = {"path": str(baseline_path), "sha256": _sha256(baseline_path)}
    (output_dir / "S2b_input_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest
