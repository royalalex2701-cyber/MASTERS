"""Prepare, run, and analyze traceable LAMMPS/AIREBO candidate screening."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi
from jsonschema import Draft202012Validator, FormatChecker

from .candidate_screening import append_energy_evaluation, discover_candidates, read_cif_structure
from .chain_builder import write_p1_cif


DEFAULT_LAMMPS_EXE = Path(r"D:\LAMMPS\LAMMPS 64-bit 22Jul2025 with GUI\bin\lmp.exe")
DEFAULT_AIREBO_POTENTIAL = Path(r"D:\LAMMPS\LAMMPS 64-bit 22Jul2025 with GUI\Potentials\CH.airebo")


def _load(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _json_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def probe_lammps_runtime(
    executable_path: str | Path | None = None,
    potential_path: str | Path | None = None,
) -> dict[str, Any]:
    executable = Path(executable_path) if executable_path else Path(shutil.which("lmp") or DEFAULT_LAMMPS_EXE)
    potential = Path(potential_path) if potential_path else DEFAULT_AIREBO_POTENTIAL
    checks = {
        "executable_exists": executable.is_file(),
        "potential_exists": potential.is_file(),
    }
    return {
        "ok": all(checks.values()),
        "message": "LAMMPS 与 CH.airebo 已就绪。" if all(checks.values()) else "LAMMPS 或 CH.airebo 未找到。",
        "checks": checks,
        "executable_path": str(executable.resolve()) if executable.exists() else str(executable),
        "potential_path": str(potential.resolve()) if potential.exists() else str(potential),
    }


def discover_energy_batches(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    case_folder = Path(output_root) / case_id
    if not case_folder.exists():
        return []
    found = []
    for path in sorted(case_folder.glob("energy_airebo_*/energy_batch_manifest.json"), reverse=True):
        try:
            manifest = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        task_dir = path.parent
        state_path = task_dir / "task_state.json"
        summary_path = task_dir / "energy_analysis_summary.json"
        state = _load(state_path) if state_path.exists() else None
        if summary_path.exists():
            display_status = "results_imported"
        elif state and state.get("status") == "finished":
            display_status = "finished_not_imported"
        elif state and state.get("status") == "failed":
            display_status = "failed"
        else:
            display_status = "prepared"
        found.append({"path": str(path.resolve()), "manifest": manifest, "state": state, "display_status": display_status})
    return found


def _repeat_units_per_cell(composition: dict[str, int], repeat_atoms: list[dict[str, Any]]) -> int:
    repeat = Counter(str(atom["element"]) for atom in repeat_atoms)
    candidate = Counter({str(key): int(value) for key, value in composition.items()})
    if not repeat or set(candidate) != set(repeat):
        raise ValueError("候选组成与化学重复单元的元素集合不一致。")
    factors = []
    for element, count in repeat.items():
        if count <= 0 or candidate[element] % count:
            raise ValueError("候选组成不是化学重复单元组成的整数倍。")
        factors.append(candidate[element] // count)
    if len(set(factors)) != 1 or factors[0] <= 0:
        raise ValueError("无法得到唯一的每晶胞重复单元数。")
    return factors[0]


def _replication(cell: dict[str, float], minimum_span_angstrom: float) -> tuple[int, int, int]:
    if any(abs(float(cell[name]) - 90.0) > 1e-6 for name in ("alpha", "beta", "gamma")):
        raise ValueError("当前 AIREBO 快速筛选器只实现了正交晶胞的显式超胞。")
    return tuple(max(1, math.ceil(minimum_span_angstrom / float(cell[name]))) for name in ("a", "b", "c"))  # type: ignore[return-value]


def _write_lammps_data(structure: dict[str, Any], path: Path, replication: tuple[int, int, int]) -> int:
    cell = structure["cell"]
    a, b, c = (float(cell[name]) for name in ("a", "b", "c"))
    nx, ny, nz = replication
    elements = sorted(structure["composition"], key=lambda symbol: (symbol != "C", symbol != "H", symbol))
    if not set(elements).issubset({"C", "H"}):
        raise ValueError("AIREBO 后端只允许 C/H 元素。")
    type_map = {element: index + 1 for index, element in enumerate(elements)}
    masses = {"C": 12.011, "H": 1.008}
    rows = []
    atom_id = 1
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for atom in structure["atoms"]:
                    frac = atom["fractional_xyz"]
                    rows.append((atom_id, type_map[atom["element"]], frac[0] * a + ix * a, frac[1] * b + iy * b, frac[2] * c + iz * c))
                    atom_id += 1
    lines = [
        "MASTERS fixed-cell AIREBO candidate supercell", "", f"{len(rows)} atoms", f"{len(elements)} atom types", "",
        f"0.0 {nx * a:.12f} xlo xhi", f"0.0 {ny * b:.12f} ylo yhi", f"0.0 {nz * c:.12f} zlo zhi", "", "Masses", "",
    ]
    lines.extend(f"{type_map[element]} {masses[element]:.6f} # {element}" for element in elements)
    lines.extend(["", "Atoms # atomic", ""])
    lines.extend(f"{identifier} {atom_type} {x:.12f} {y:.12f} {z:.12f}" for identifier, atom_type, x, y, z in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return len(rows)


def validate_energy_manifest(manifest: dict[str, Any], schema_path: str | Path) -> list[str]:
    validator = Draft202012Validator(_load(schema_path), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(manifest), key=lambda item: list(item.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def prepare_airebo_batch(
    case_path: str | Path,
    candidate_root: str | Path,
    output_root: str | Path,
    schema_path: str | Path,
    *,
    executable_path: str | Path | None = None,
    potential_path: str | Path | None = None,
    minimum_supercell_span_angstrom: float = 20.5,
) -> dict[str, Any]:
    """Prepare AIREBO only for hard-filtered duplicate representatives."""
    case_source = Path(case_path).resolve(strict=True)
    case = _load(case_source)
    runtime = probe_lammps_runtime(executable_path, potential_path)
    if not runtime["ok"]:
        raise ValueError(runtime["message"])
    executable = Path(runtime["executable_path"]).resolve(strict=True)
    potential = Path(runtime["potential_path"]).resolve(strict=True)
    discovered = discover_candidates(case["case_id"], candidate_root)
    selected = [
        item for item in discovered
        if item["record"]["geometry_checks"]["status"] != "fail"
        and item["record"]["selection"].get("is_representative") is True
        and item["record"]["selection"].get("retention_status") != "duplicate"
    ]
    if not selected:
        raise ValueError("没有可计算的去重代表结构；请先执行候选去重与初筛。")
    selected.sort(key=lambda item: item["record"]["candidate_id"])
    unsupported = sorted({element for item in selected for element in item["record"]["structure"]["composition"] if element not in {"C", "H"}})
    if unsupported:
        raise ValueError("AIREBO 仅适用于 C/H；发现不支持元素：" + "、".join(unsupported))
    identity = {
        "case_id": case["case_id"],
        "candidate_ids": [item["record"]["candidate_id"] for item in selected],
        "potential_sha256": _sha256(potential),
        "minimum_supercell_span_angstrom": minimum_supercell_span_angstrom,
    }
    task_id = "energy_airebo_" + _json_hash(identity)[:16]
    task_dir = Path(output_root).resolve() / case["case_id"] / task_id
    data_dir, dump_dir = task_dir / "data", task_dir / "relaxed_dumps"
    data_dir.mkdir(parents=True, exist_ok=True)
    dump_dir.mkdir(parents=True, exist_ok=True)
    repeat_atoms = ((case.get("chemistry") or {}).get("repeat_graph") or {}).get("atoms") or []
    candidate_rows = []
    blocks = [
        "# MASTERS fixed-cell AIREBO screening; C/H systems only.",
        'print "candidate_id,total_energy_eV,energy_per_repeat_eV,pressure_bar,fmax_eV_per_A" file candidate_energies.csv screen no',
        "",
    ]
    potential_lammps = potential.as_posix()
    for index, item in enumerate(selected, start=1):
        record_path = Path(item["path"]).resolve(strict=True)
        record = item["record"]
        structure_path = Path(record["structure"]["snapshot_path"]).resolve(strict=True)
        if _sha256(structure_path) != str(record["structure"]["sha256"]).upper():
            raise ValueError(f"候选结构哈希变化：{record['candidate_id']}")
        structure = read_cif_structure(structure_path)
        replication = _replication(structure["cell"], minimum_supercell_span_angstrom)
        unit_cells = math.prod(replication)
        repeats_per_cell = _repeat_units_per_cell(structure["composition"], repeat_atoms)
        repeats_supercell = unit_cells * repeats_per_cell
        candidate_id = record["candidate_id"]
        data_path = data_dir / f"{candidate_id}.data"
        _write_lammps_data(structure, data_path, replication)
        dump_path = dump_dir / f"{candidate_id}_relaxed.lammpstrj"
        elements = sorted(structure["composition"], key=lambda symbol: (symbol != "C", symbol != "H", symbol))
        blocks.extend([
            "clear", "units metal", "dimension 3", "boundary p p p", "atom_style atomic",
            f"read_data data/{data_path.name}", "pair_style airebo 3.0 1 1",
            f'pair_coeff * * "{potential_lammps}" ' + " ".join(elements),
            "neighbor 2.0 bin", "neigh_modify every 1 delay 0 check yes", "thermo 100",
            "thermo_style custom step atoms pe press fmax", "min_style cg",
            "min_modify dmax 0.05 line quadratic", "minimize 1.0e-8 1.0e-10 2000 20000",
            "variable total_e equal pe", f"variable repeat_e equal pe/{repeats_supercell}.0",
            "variable final_p equal press", "variable final_f equal fmax",
            f'print "{candidate_id},$(v_total_e:%.12f),$(v_repeat_e:%.12f),$(v_final_p:%.6f),$(v_final_f:%.9f)" append candidate_energies.csv screen yes',
            f"write_dump all custom relaxed_dumps/{dump_path.name} id type element x y z modify element " + " ".join(elements) + " sort id",
            f'print "COMPLETED {index}/{len(selected)} {candidate_id}"', "",
        ])
        candidate_rows.append({
            "candidate_id": candidate_id,
            "record_path": str(record_path), "record_sha256": _sha256(record_path),
            "input_cif_path": str(structure_path), "input_cif_sha256": _sha256(structure_path),
            "composition": structure["composition"], "replication": list(replication),
            "unit_cells_supercell": unit_cells, "repeat_units_per_cell": repeats_per_cell,
            "repeat_units_supercell": repeats_supercell, "data_path": str(data_path),
            "relaxed_dump_path": str(dump_path),
        })
    success_marker = "MASTERS_AIREBO_BATCH_OK"
    blocks.append(f'print "{success_marker}"')
    input_path = task_dir / "in.masters_airebo_batch.lmp"
    input_path.write_text("\n".join(blocks) + "\n", encoding="utf-8")
    manifest = {
        "schema_id": "urn:masters:schema:energy-batch:1.0.0", "schema_version": "1.0.0",
        "task_id": task_id, "case_id": case["case_id"], "created_at": datetime.now(timezone.utc).isoformat(), "status": "prepared",
        "model": {"code": "lammps_airebo_ch", "label": "LAMMPS AIREBO (C/H only)", "supported_elements": ["C", "H"], "potential_path": str(potential), "potential_sha256": _sha256(potential)},
        "runtime": {"executable_path": str(executable), "executable_sha256": _sha256(executable)},
        "method": {"cell_relaxation": False, "pair_style": "airebo 3.0 1 1", "minimum_supercell_span_angstrom": float(minimum_supercell_span_angstrom), "minimizer": "cg", "energy_normalization": "per_constitutional_repeat"},
        "candidates": candidate_rows,
        "files": {"input_script": str(input_path), "energy_csv": str(task_dir / "candidate_energies.csv"), "run_log": str(task_dir / "lammps_run.log"), "success_marker": success_marker},
        "limitations": [
            "AIREBO 后端只适用于仅含 C/H 的烃类体系。",
            "本步骤固定实验晶胞，只优化超胞中的原子位置。",
            "快速力场能量只用于候选初筛，不能替代 S1/S2 的色散修正 DFT。",
            "不同化学组成、不同重复单元定义或不同能量模型的数值不能直接混排。",
        ],
    }
    errors = validate_energy_manifest(manifest, schema_path)
    if errors:
        raise ValueError("能量任务未通过 Schema：\n" + "\n".join(errors[:8]))
    manifest_path = task_dir / "energy_batch_manifest.json"
    if manifest_path.exists():
        existing = _load(manifest_path)
        comparable_existing = {key: value for key, value in existing.items() if key != "created_at"}
        comparable_new = {key: value for key, value in manifest.items() if key != "created_at"}
        if comparable_existing != comparable_new:
            raise ValueError("同一 task_id 已存在不同任务内容，停止覆盖。")
        manifest = existing
    else:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(manifest_path), "manifest": manifest}


def run_airebo_batch(manifest_path: str | Path, *, timeout_seconds: float | None = None) -> dict[str, Any]:
    manifest_source = Path(manifest_path).resolve(strict=True)
    manifest = _load(manifest_source)
    executable = Path(manifest["runtime"]["executable_path"]).resolve(strict=True)
    potential = Path(manifest["model"]["potential_path"]).resolve(strict=True)
    if _sha256(executable) != manifest["runtime"]["executable_sha256"]:
        raise ValueError("LAMMPS 可执行文件与任务准备时不同。")
    if _sha256(potential) != manifest["model"]["potential_sha256"]:
        raise ValueError("AIREBO 势文件与任务准备时不同。")
    task_dir = manifest_source.parent
    input_path = Path(manifest["files"]["input_script"]).resolve(strict=True)
    log_path = Path(manifest["files"]["run_log"])
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            [str(executable), "-in", input_path.name], cwd=task_dir, stdout=log, stderr=subprocess.STDOUT,
            text=True, timeout=timeout_seconds, check=False,
        )
    text = log_path.read_text(encoding="utf-8", errors="replace")
    ok = completed.returncode == 0 and manifest["files"]["success_marker"] in text
    state = {
        "task_id": manifest["task_id"], "status": "finished" if ok else "failed",
        "returncode": completed.returncode, "completed_at": datetime.now(timezone.utc).isoformat(),
        "run_log": str(log_path), "success_marker_found": manifest["files"]["success_marker"] in text,
    }
    state_path = task_dir / "task_state.json"
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not ok:
        raise RuntimeError(f"LAMMPS 批处理未正常完成，请检查：{log_path}")
    return {"path": str(state_path), "state": state}


def _read_last_dump_frame(path: Path) -> tuple[list[dict[str, Any]], list[float]]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    starts = [index for index, line in enumerate(lines) if line == "ITEM: TIMESTEP"]
    if not starts:
        raise ValueError(f"LAMMPS dump 没有时间步：{path}")
    frame = lines[starts[-1]:]
    try:
        bounds_index = next(i for i, line in enumerate(frame) if line.startswith("ITEM: BOX BOUNDS"))
        atoms_index = next(i for i, line in enumerate(frame) if line.startswith("ITEM: ATOMS"))
    except StopIteration as exc:
        raise ValueError(f"LAMMPS dump 缺少 BOX BOUNDS 或 ATOMS：{path}") from exc
    bounds = [[float(value) for value in frame[bounds_index + offset].split()[:2]] for offset in (1, 2, 3)]
    headers = frame[atoms_index].split()[2:]
    rows = []
    for line in frame[atoms_index + 1:]:
        values = line.split()
        if len(values) != len(headers):
            continue
        row = dict(zip(headers, values))
        rows.append({"id": int(row["id"]), "element": row["element"], "x": float(row["x"]), "y": float(row["y"]), "z": float(row["z"])})
    rows.sort(key=lambda item: item["id"])
    return rows, [high - low for low, high in bounds]


def _relaxed_unit_cell_cif(candidate: dict[str, Any], dump_path: Path, destination: Path) -> None:
    original = read_cif_structure(candidate["input_cif_path"])
    rows, _supercell = _read_last_dump_frame(dump_path)
    atom_count = sum(original["composition"].values())
    if len(rows) < atom_count:
        raise ValueError(f"relaxed dump 原子数不足：{candidate['candidate_id']}")
    a, b, c = (float(original["cell"][name]) for name in ("a", "b", "c"))
    cell = gemmi.UnitCell(a, b, c, original["cell"]["alpha"], original["cell"]["beta"], original["cell"]["gamma"])
    atoms = [
        {"label": f"{row['element']}{index}", "element": row["element"], "fractional_xyz": [(row["x"] / a) % 1.0, (row["y"] / b) % 1.0, (row["z"] / c) % 1.0]}
        for index, row in enumerate(rows[:atom_count], start=1)
    ]
    if Counter(atom["element"] for atom in atoms) != Counter(original["composition"]):
        raise ValueError(f"relaxed dump 前一个原胞的元素组成不符：{candidate['candidate_id']}")
    write_p1_cif(destination, candidate["candidate_id"] + "_airebo_relaxed", cell, atoms)


def analyze_airebo_batch(manifest_path: str | Path, candidate_schema_path: str | Path) -> dict[str, Any]:
    manifest_source = Path(manifest_path).resolve(strict=True)
    manifest = _load(manifest_source)
    log_path = Path(manifest["files"]["run_log"]).resolve(strict=True)
    if manifest["files"]["success_marker"] not in log_path.read_text(encoding="utf-8", errors="replace"):
        raise ValueError("运行日志中没有成功标记，不能导入能量。")
    csv_path = Path(manifest["files"]["energy_csv"]).resolve(strict=True)
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {row["candidate_id"]: row for row in rows}
    if len(by_id) != len(rows) or set(by_id) != {item["candidate_id"] for item in manifest["candidates"]}:
        raise ValueError("能量 CSV 的候选集合、数量或唯一性与任务清单不一致。")
    results = []
    relaxed_dir = manifest_source.parent / "relaxed_unit_cells"
    relaxed_dir.mkdir(exist_ok=True)
    for candidate in manifest["candidates"]:
        record_path = Path(candidate["record_path"]).resolve(strict=True)
        record = _load(record_path)
        if record["candidate_id"] != candidate["candidate_id"] or record["structure"]["sha256"].upper() != candidate["input_cif_sha256"].upper():
            raise ValueError(f"候选记录或结构已变化：{candidate['candidate_id']}")
        row = by_id[candidate["candidate_id"]]
        energy_total = float(row["total_energy_eV"])
        energy_per_repeat = float(row["energy_per_repeat_eV"])
        expected = energy_total / int(candidate["repeat_units_supercell"])
        if not math.isclose(energy_per_repeat, expected, rel_tol=1e-8, abs_tol=1e-8):
            raise ValueError(f"每重复单元能量归一化不一致：{candidate['candidate_id']}")
        dump_path = Path(candidate["relaxed_dump_path"]).resolve(strict=True)
        relaxed_cif = relaxed_dir / f"{candidate['candidate_id']}_airebo_relaxed.cif"
        _relaxed_unit_cell_cif(candidate, dump_path, relaxed_cif)
        evaluation_core = {
            "kind": "fast_energy_fixed_cell_relax", "model": "LAMMPS AIREBO (C/H only)", "status": "complete",
            "input_structure_sha256": candidate["input_cif_sha256"],
            "task_manifest_path": str(manifest_source), "task_manifest_sha256": _sha256(manifest_source),
            "energy_total_ev": energy_total, "energy_per_repeat_ev": energy_per_repeat,
            "repeat_units_supercell": int(candidate["repeat_units_supercell"]),
            "pressure_bar": float(row["pressure_bar"]), "final_fmax_ev_per_angstrom": float(row["fmax_eV_per_A"]),
            "relaxed_dump_path": str(dump_path), "relaxed_dump_sha256": _sha256(dump_path),
            "relaxed_cif_path": str(relaxed_cif), "relaxed_cif_sha256": _sha256(relaxed_cif),
        }
        evaluation = {"evaluation_id": "evaluation_" + _json_hash(evaluation_core)[:16], **evaluation_core}
        updated = append_energy_evaluation(record_path, evaluation)
        validator = Draft202012Validator(_load(candidate_schema_path), format_checker=FormatChecker())
        errors = list(validator.iter_errors(updated))
        if errors:
            raise ValueError(f"写回后的候选记录未通过 Schema：{errors[0].message}")
        results.append({"candidate_id": candidate["candidate_id"], "energy_per_repeat_ev": energy_per_repeat, "record_path": str(record_path), "relaxed_cif_path": str(relaxed_cif)})
    results.sort(key=lambda item: item["energy_per_repeat_ev"])
    minimum = results[0]["energy_per_repeat_ev"]
    for rank, item in enumerate(results, start=1):
        item["energy_rank"] = rank
        item["relative_energy_mev_per_repeat"] = (item["energy_per_repeat_ev"] - minimum) * 1000.0
    summary = {
        "schema_id": "urn:masters:summary:fast-energy:1.0.0", "task_id": manifest["task_id"],
        "model": manifest["model"], "candidate_count": len(results), "minimum_energy_per_repeat_ev": minimum,
        "results": results,
        "interpretation": "AIREBO 固定晶胞松弛能量仅用于 C/H 候选初筛；最终保留结构仍需衍射评价与 S0/S1/S2。",
    }
    summary_path = manifest_source.parent / "energy_analysis_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(summary_path), "summary": summary}
