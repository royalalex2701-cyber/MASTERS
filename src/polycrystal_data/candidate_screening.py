"""候选 CIF 登记、几何硬筛、周期指纹去重和 Pareto 分层。"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gemmi
from jsonschema import Draft202012Validator, FormatChecker


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _write_state_with_history(path: Path, payload: dict[str, Any]) -> None:
    """候选状态允许追加评价，但任何旧版本都先按哈希归档。"""

    if path.exists():
        old_hash = _sha256(path)
        history = path.parent / "history"
        history.mkdir(parents=True, exist_ok=True)
        snapshot = history / f"candidate_record_{old_hash[:16]}.json"
        if not snapshot.exists():
            shutil.copy2(path, snapshot)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_cif_structure(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve(strict=True)
    if source.suffix.lower() != ".cif":
        raise ValueError("候选结构第一版只接收 CIF 文件。")
    block = gemmi.cif.read_file(str(source)).sole_block()
    required_cell = ["_cell_length_a", "_cell_length_b", "_cell_length_c", "_cell_angle_alpha", "_cell_angle_beta", "_cell_angle_gamma"]
    values = [block.find_value(tag) for tag in required_cell]
    if any(not value for value in values):
        raise ValueError("CIF 缺少完整的六个晶胞参数。")
    a, b, c, alpha, beta, gamma = (float(value) for value in values)
    cell = gemmi.UnitCell(a, b, c, alpha, beta, gamma)
    labels = list(block.find_loop("_atom_site_label"))
    elements = list(block.find_loop("_atom_site_type_symbol"))
    xs = list(block.find_loop("_atom_site_fract_x"))
    ys = list(block.find_loop("_atom_site_fract_y"))
    zs = list(block.find_loop("_atom_site_fract_z"))
    if not labels:
        labels = [f"{element}{index + 1}" for index, element in enumerate(elements)]
    if not elements or not (len(elements) == len(xs) == len(ys) == len(zs)):
        raise ValueError("CIF 必须包含一致的元素和分数坐标列。")
    atoms = [
        {"label": str(label), "element": str(element), "fractional_xyz": [float(x) % 1.0, float(y) % 1.0, float(z) % 1.0]}
        for label, element, x, y, z in zip(labels, elements, xs, ys, zs)
    ]
    return {
        "path": str(source),
        "cell": {"a": a, "b": b, "c": c, "alpha": alpha, "beta": beta, "gamma": gamma, "volume": cell.volume},
        "atoms": atoms,
        "composition": dict(sorted(Counter(atom["element"] for atom in atoms).items())),
    }


def _periodic_distance(cell: gemmi.UnitCell, first: list[float], second: list[float]) -> float:
    best = float("inf")
    for shift in itertools.product((-1, 0, 1), repeat=3):
        delta = gemmi.Fractional(*(second[i] - first[i] + shift[i] for i in range(3)))
        cart = cell.orthogonalize(delta)
        best = min(best, math.sqrt(cart.x * cart.x + cart.y * cart.y + cart.z * cart.z))
    return best


def structure_fingerprint(structure: dict[str, Any], distance_decimals: int = 3) -> dict[str, Any]:
    c = structure["cell"]
    unit_cell = gemmi.UnitCell(c["a"], c["b"], c["c"], c["alpha"], c["beta"], c["gamma"])
    atoms = structure["atoms"]
    pairs = []
    raw_distances = []
    for index, first in enumerate(atoms):
        for second in atoms[index + 1:]:
            pair = "-".join(sorted((first["element"], second["element"])))
            distance = _periodic_distance(unit_cell, first["fractional_xyz"], second["fractional_xyz"])
            pairs.append((pair, round(distance, distance_decimals)))
            raw_distances.append((pair, distance))
    pairs.sort()
    cell_vector = [round(value, 4) for value in sorted((c["a"], c["b"], c["c"]))] + [round(value, 3) for value in sorted((c["alpha"], c["beta"], c["gamma"]))] + [round(c["volume"], 3)]
    canonical = json.dumps({"composition": structure["composition"], "cell": cell_vector, "pairs": pairs}, sort_keys=True, separators=(",", ":"))
    ordered_raw = sorted(raw_distances)
    def coordinate_digest(*, allow_sign_flips: bool, tolerance: float = 1e-6) -> str:
        signs = itertools.product((-1, 1), repeat=3) if allow_sign_flips else [(1, 1, 1)]
        signatures = []
        fractional_atoms = [(atom["element"], tuple(atom["fractional_xyz"])) for atom in atoms]
        for sign in signs:
            transformed = [
                (element, tuple((sign[index] * value) % 1.0 for index, value in enumerate(frac)))
                for element, frac in fractional_atoms
            ]
            for anchor_element in sorted({element for element, _frac in transformed}):
                for element, anchor in transformed:
                    if element != anchor_element:
                        continue
                    signature = tuple(sorted(
                        (other_element,) + tuple(int(round(((value - anchor[index]) % 1.0) / tolerance)) for index, value in enumerate(other_frac))
                        for other_element, other_frac in transformed
                    ))
                    signatures.append(signature)
        canonical = repr(min(signatures)).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest().upper()

    orthorhombic = all(abs(float(c[name]) - 90.0) <= 1e-6 for name in ("alpha", "beta", "gamma"))
    return {
        "method": "composition_cell_pair_distance", "version": "1.0.0",
        "digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper(),
        "cell_vector": cell_vector, "pair_distance_count": len(pairs),
        "pair_distance_keys": [pair for pair, _value in ordered_raw],
        "pair_distance_vector": [round(value, 5) for _pair, value in ordered_raw],
        "coordinate_digest_translation": coordinate_digest(allow_sign_flips=False),
        "coordinate_digest_orthorhombic_sign": coordinate_digest(allow_sign_flips=True) if orthorhombic else None,
        "coordinate_tolerance_fractional": 1e-6,
        "raw_pair_distances": raw_distances,
    }


def geometry_checks(structure: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    c = structure["cell"]
    cell = gemmi.UnitCell(c["a"], c["b"], c["c"], c["alpha"], c["beta"], c["gamma"])
    atoms = structure["atoms"]
    severe = 0
    minimum = float("inf")
    for index, first in enumerate(atoms):
        for second in atoms[index + 1:]:
            distance = _periodic_distance(cell, first["fractional_xyz"], second["fractional_xyz"])
            minimum = min(minimum, distance)
            radius_sum = gemmi.Element(first["element"]).covalent_r + gemmi.Element(second["element"]).covalent_r
            if distance < 0.55 * radius_sum:
                severe += 1
    repeat_atoms = ((case.get("chemistry") or {}).get("repeat_graph") or {}).get("atoms") or []
    repeat_counts = Counter(str(atom.get("element")) for atom in repeat_atoms)
    candidate_counts = Counter(structure["composition"])
    stoichiometry = "not_checked"
    messages = []
    if repeat_counts:
        factors = []
        for element, count in repeat_counts.items():
            candidate_count = candidate_counts.get(element, 0)
            if count <= 0 or candidate_count % count:
                factors = []
                break
            factors.append(candidate_count // count)
        extra = set(candidate_counts) - set(repeat_counts)
        stoichiometry = "pass" if factors and len(set(factors)) == 1 and not extra and factors[0] > 0 else "fail"
        if stoichiometry == "fail":
            messages.append("候选元素计数不是重复单元组成的整数倍。")
    if severe:
        messages.append(f"发现 {severe} 对严重原子重叠。")
    messages.append("通用周期拓扑映射尚未执行；保留为 pending，不能仅凭距离指纹宣称链连接正确。")
    status = "fail" if severe or stoichiometry == "fail" else "warning"
    return {
        "status": status, "severe_overlap_count": severe,
        "minimum_distance_angstrom": 0.0 if minimum == float("inf") else minimum,
        "repeat_stoichiometry_status": stoichiometry,
        "periodic_topology_status": "pending", "messages": messages,
    }


def validate_candidate_record(record: dict[str, Any], schema_path: str | Path) -> list[str]:
    validator = Draft202012Validator(_load(schema_path), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(record), key=lambda item: list(item.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def register_candidate(
    cif_path: str | Path,
    plan_path: str | Path,
    output_root: str | Path,
    candidate_schema_path: str | Path,
    *,
    generation_method: str = "imported_cif",
    parent_candidate_ids: list[str] | None = None,
    generation_index: int | None = None,
) -> dict[str, Any]:
    source = Path(cif_path).resolve(strict=True)
    plan = _load(plan_path)
    if plan.get("schema_id") != "urn:masters:schema:search-plan:1.0.0" or plan.get("status") != "configured":
        raise ValueError("只能向状态为 configured 的 MASTERS 搜索计划登记候选。")
    case_path = Path(plan["source_case"]["path"]).resolve(strict=True)
    if _sha256(case_path) != str(plan["source_case"]["sha256"]).upper():
        raise ValueError("搜索计划引用的 case-input 已发生变化，停止登记。")
    case = _load(case_path)
    structure = read_cif_structure(source)
    fingerprint = structure_fingerprint(structure)
    checks = geometry_checks(structure, case)
    source_hash = _sha256(source)
    plan_hash = _sha256(Path(plan_path).resolve(strict=True))
    identity_hash = hashlib.sha256((source_hash + plan_hash).encode("ascii")).hexdigest().upper()
    candidate_id = f"candidate_{identity_hash[:16]}"
    folder = Path(output_root).resolve() / plan["case_id"] / "candidates" / candidate_id
    folder.mkdir(parents=True, exist_ok=True)
    snapshot = folder / "structure.cif"
    if snapshot.exists() and _sha256(snapshot) != source_hash:
        raise ValueError(f"候选快照冲突，停止覆盖：{snapshot}")
    if not snapshot.exists():
        shutil.copy2(source, snapshot)
    public_fingerprint = {key: value for key, value in fingerprint.items() if key != "raw_pair_distances"}
    retention = "rejected_hard_filter" if checks["status"] == "fail" else "registered"
    record = {
        "schema_id": "urn:masters:schema:candidate-record:1.0.0", "schema_version": "1.0.0",
        "candidate_id": candidate_id, "case_id": plan["case_id"], "plan_id": plan["plan_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "lineage": {"generation_method": generation_method, "parent_candidate_ids": parent_candidate_ids or [], "generation_index": generation_index},
        "structure": {
            "source_path": str(source), "snapshot_path": str(snapshot), "sha256": source_hash, "format": "cif",
            "cell": structure["cell"], "atom_count": len(structure["atoms"]), "composition": structure["composition"],
        },
        "geometry_checks": checks, "fingerprint": public_fingerprint,
        "metrics": {"energy_per_repeat_ev": None, "diffraction_mismatch": None, "density_g_cm3": None},
        "selection": {"duplicate_group_id": None, "is_representative": None, "pareto_status": "pending", "retention_status": retention, "reasons": list(checks["messages"])},
    }
    errors = validate_candidate_record(record, candidate_schema_path)
    if errors:
        raise ValueError("候选记录未通过 Schema：\n" + "\n".join(errors[:8]))
    record_path = folder / "candidate_record.json"
    created = not record_path.exists()
    if created:
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(record_path), "created": created, "record": _load(record_path)}


def discover_candidates(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    folder = Path(output_root) / case_id / "candidates"
    if not folder.exists():
        return []
    records = []
    for path in sorted(folder.glob("*/candidate_record.json")):
        try:
            record = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        records.append({"path": str(path.resolve()), "record": record})
    return records


def _fingerprint_distance(first: dict[str, Any], second: dict[str, Any]) -> tuple[float, float]:
    if first["structure"]["composition"] != second["structure"]["composition"]:
        return float("inf"), float("inf")
    a = first["fingerprint"]["cell_vector"]
    b = second["fingerprint"]["cell_vector"]
    length_scale = max(sum(a[:3]) / 3.0, 1e-12)
    cell_relative = math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])) / 3.0) / length_scale
    first_distances = first["fingerprint"]["pair_distance_vector"]
    second_distances = second["fingerprint"]["pair_distance_vector"]
    if first["fingerprint"]["pair_distance_keys"] != second["fingerprint"]["pair_distance_keys"] or len(first_distances) != len(second_distances):
        return float("inf"), float("inf")
    distance_rms = math.sqrt(sum((x - y) ** 2 for x, y in zip(first_distances, second_distances)) / max(len(first_distances), 1))
    return cell_relative, distance_rms


def update_candidate_metrics(record_path: str | Path, *, energy_per_repeat_ev: float | None = None, diffraction_mismatch: float | None = None, density_g_cm3: float | None = None) -> dict[str, Any]:
    path = Path(record_path)
    record = _load(path)
    if energy_per_repeat_ev is not None:
        record["metrics"]["energy_per_repeat_ev"] = float(energy_per_repeat_ev)
    if diffraction_mismatch is not None:
        if diffraction_mismatch < 0:
            raise ValueError("衍射失配指标不能小于 0。")
        record["metrics"]["diffraction_mismatch"] = float(diffraction_mismatch)
    if density_g_cm3 is not None:
        if density_g_cm3 <= 0:
            raise ValueError("密度必须大于 0。")
        record["metrics"]["density_g_cm3"] = float(density_g_cm3)
    record["selection"]["pareto_status"] = "pending"
    _write_state_with_history(path, record)
    return record


def append_energy_evaluation(record_path: str | Path, evaluation: dict[str, Any]) -> dict[str, Any]:
    """Attach a traceable completed energy evaluation and expose its scalar metric."""
    path = Path(record_path)
    record = _load(path)
    if evaluation.get("status") != "complete" or evaluation.get("energy_per_repeat_ev") is None:
        raise ValueError("只能写入已完成且包含每重复单元能量的评价。")
    if str(evaluation.get("input_structure_sha256", "")).upper() != str(record["structure"]["sha256"]).upper():
        raise ValueError("能量评价的输入结构哈希与候选记录不一致。")
    evaluations = record.setdefault("evaluations", [])
    evaluation_id = str(evaluation.get("evaluation_id", ""))
    existing = next((item for item in evaluations if item.get("evaluation_id") == evaluation_id), None)
    if existing is not None and existing != evaluation:
        raise ValueError("相同 evaluation_id 对应不同内容，停止覆盖。")
    if existing is None:
        evaluations.append(evaluation)
    record["metrics"]["energy_per_repeat_ev"] = float(evaluation["energy_per_repeat_ev"])
    record["selection"]["pareto_status"] = "pending"
    _write_state_with_history(path, record)
    return record


def append_diffraction_evaluation(record_path: str | Path, evaluation: dict[str, Any]) -> dict[str, Any]:
    """Attach a traceable diffraction comparison and expose its mismatch metric."""
    path = Path(record_path)
    record = _load(path)
    if evaluation.get("status") != "complete" or evaluation.get("selected_mismatch") is None:
        raise ValueError("只能写入已完成且包含选定失配指标的衍射评价。")
    evaluations = record.setdefault("diffraction_evaluations", [])
    evaluation_id = str(evaluation.get("evaluation_id", ""))
    existing = next((item for item in evaluations if item.get("evaluation_id") == evaluation_id), None)
    if existing is not None and existing != evaluation:
        raise ValueError("相同衍射 evaluation_id 对应不同内容，停止覆盖。")
    if existing is None:
        evaluations.append(evaluation)
    record["metrics"]["diffraction_mismatch"] = float(evaluation["selected_mismatch"])
    record["selection"]["pareto_status"] = "pending"
    _write_state_with_history(path, record)
    return record


def screen_candidates(case_id: str, output_root: str | Path, *, cell_relative_tolerance: float = 0.005, pair_distance_rms_tolerance_angstrom: float = 0.05) -> dict[str, Any]:
    discovered = discover_candidates(case_id, output_root)
    records = [item["record"] for item in discovered]
    paths = {item["record"]["candidate_id"]: Path(item["path"]) for item in discovered}
    parent = {record["candidate_id"]: record["candidate_id"] for record in records}

    def find(value: str) -> str:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(first: str, second: str) -> None:
        left, right = find(first), find(second)
        if left != right:
            parent[right] = left

    near_duplicate_pairs = 0
    for index, first in enumerate(records):
        for second in records[index + 1:]:
            cell_delta, pair_delta = _fingerprint_distance(first, second)
            same_pe_grid = (
                first["lineage"].get("generation_method") == "pe_reference_rigid_chain_grid"
                and second["lineage"].get("generation_method") == "pe_reference_rigid_chain_grid"
            )
            digest_key = "coordinate_digest_orthorhombic_sign" if same_pe_grid else "coordinate_digest_translation"
            exact_same = (
                first["structure"]["composition"] == second["structure"]["composition"]
                and first["fingerprint"]["cell_vector"] == second["fingerprint"]["cell_vector"]
                and first["fingerprint"].get(digest_key) is not None
                and first["fingerprint"].get(digest_key) == second["fingerprint"].get(digest_key)
            )
            if exact_same:
                union(first["candidate_id"], second["candidate_id"])
            elif cell_delta <= cell_relative_tolerance and pair_delta <= pair_distance_rms_tolerance_angstrom:
                near_duplicate_pairs += 1
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[find(record["candidate_id"])].append(record)

    representatives = []
    for index, group in enumerate(sorted(groups.values(), key=lambda items: min(item["candidate_id"] for item in items)), start=1):
        group_id = f"duplicate_group_{index:04d}"
        group.sort(key=lambda item: (item["geometry_checks"]["status"] == "fail", item["candidate_id"]))
        representative = group[0]
        representatives.append(representative)
        for item in group:
            item["selection"]["duplicate_group_id"] = group_id
            item["selection"]["is_representative"] = item is representative
            if item is not representative:
                item["selection"]["retention_status"] = "duplicate"
                item["selection"]["pareto_status"] = "unranked"

    eligible = [record for record in representatives if record["geometry_checks"]["status"] != "fail"]
    ranked = [record for record in eligible if record["metrics"]["energy_per_repeat_ev"] is not None and record["metrics"]["diffraction_mismatch"] is not None]
    for record in eligible:
        record["selection"]["pareto_status"] = "unranked"
    for candidate in ranked:
        ce = candidate["metrics"]["energy_per_repeat_ev"]
        cd = candidate["metrics"]["diffraction_mismatch"]
        dominated = any(
            other is not candidate
            and other["metrics"]["energy_per_repeat_ev"] <= ce
            and other["metrics"]["diffraction_mismatch"] <= cd
            and (other["metrics"]["energy_per_repeat_ev"] < ce or other["metrics"]["diffraction_mismatch"] < cd)
            for other in ranked
        )
        candidate["selection"]["pareto_status"] = "dominated" if dominated else "pareto"
        if not dominated:
            candidate["selection"]["retention_status"] = "retained_for_s0_s1_s2"

    for record in records:
        _write_state_with_history(paths[record["candidate_id"]], record)
    summary = {
        "schema_id": "urn:masters:summary:candidate-screening:1.0.0", "case_id": case_id,
        "input_candidates": len(records), "duplicate_groups": len(groups),
        "hard_filter_pass_or_warning": len(eligible), "pareto_ranked": len(ranked),
        "pareto_retained": sum(record["selection"]["pareto_status"] == "pareto" for record in ranked),
        "near_duplicate_pairs_not_merged": near_duplicate_pairs,
        "limitations": [
            "hard duplicate merging uses exact coordinate signatures; pair-distance similarity is reported but not merged",
            "orthorhombic axis sign flips are enabled only for the explicit achiral PE reference-grid generator",
            "periodic polymer topology remains pending until graph-to-coordinate mapping is implemented",
            "candidates without both energy and diffraction metrics remain unranked",
        ],
    }
    summary_path = Path(output_root) / case_id / "candidate_screening_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(summary_path.resolve()), "summary": summary}
