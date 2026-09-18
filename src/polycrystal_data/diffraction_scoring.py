"""Post-optimization diffraction scoring for candidate crystal structures."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .candidate_screening import (
    append_diffraction_evaluation,
    discover_candidates,
    read_cif_structure,
    screen_candidates,
)
from .structure_factors import calculate_reflection_metrics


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


def available_reflection_datasets(case: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in case.get("diffraction_inputs") or []
        if item.get("usage") == "compute_and_compare"
        and item.get("kind") in {"hkl_fobs", "hkl_iobs"}
        and item.get("reflections")
    ]


def discover_diffraction_batches(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    case_folder = Path(output_root) / case_id
    if not case_folder.exists():
        return []
    found = []
    for path in sorted(case_folder.glob("diffraction_*/diffraction_batch_record.json"), reverse=True):
        try:
            batch = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        found.append({"path": str(path.resolve()), "batch": batch})
    return found


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _element_displacement_models(case: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], str]:
    atoms = (((case.get("representations") or {}).get("working") or {}).get("atoms") or [])
    by_element: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for atom in atoms:
        by_element[str(atom["element"])].append(atom.get("displacement_parameters") or {})
    models: dict[str, dict[str, Any]] = {}
    policies = []
    for element, records in by_element.items():
        uij_records = [record.get("u_aniso_angstrom2") for record in records if record.get("parameterization") == "Uij" and record.get("u_aniso_angstrom2")]
        uiso_values = [float(record["u_iso_angstrom2"]) for record in records if record.get("parameterization") == "Uiso" and record.get("u_iso_angstrom2") is not None]
        if uij_records:
            tensor = []
            for row in range(3):
                tensor_row = []
                for column in range(3):
                    values = [float(tensor_value[row][column]) for tensor_value in uij_records if tensor_value[row][column] is not None]
                    tensor_row.append(_mean(values) if values else None)
                tensor.append(tensor_row)
            models[element] = {"parameterization": "Uij", "u_iso_angstrom2": None, "u_aniso_angstrom2": tensor, "component_completeness": "partial", "origin": "derived"}
            policies.append(f"{element}:按元素平均继承实验 Uij")
        elif uiso_values:
            models[element] = {"parameterization": "Uiso", "u_iso_angstrom2": _mean(uiso_values), "u_aniso_angstrom2": None, "component_completeness": "complete", "origin": "derived"}
            policies.append(f"{element}:按元素平均继承实验 Uiso")
        else:
            models[element] = {"parameterization": "none", "u_iso_angstrom2": None, "u_aniso_angstrom2": None, "component_completeness": "not_reported", "origin": "not_reported"}
            policies.append(f"{element}:来源未报告ADP，热因子取1")
    return models, "；".join(policies) if policies else "来源无可继承ADP，热因子取1"


def _scoring_structure(cif_path: Path, displacement: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    structure = read_cif_structure(cif_path)
    cell = {
        "a_angstrom": structure["cell"]["a"], "b_angstrom": structure["cell"]["b"], "c_angstrom": structure["cell"]["c"],
        "alpha_deg": structure["cell"]["alpha"], "beta_deg": structure["cell"]["beta"], "gamma_deg": structure["cell"]["gamma"],
    }
    atoms = []
    for index, atom in enumerate(structure["atoms"], start=1):
        atoms.append({
            "atom_site_id": atom.get("label") or f"atom_{index}", "element": atom["element"],
            "fractional_xyz": atom["fractional_xyz"], "occupancy": 1.0,
            "displacement_parameters": deepcopy(displacement.get(atom["element"]) or {
                "parameterization": "none", "u_iso_angstrom2": None, "u_aniso_angstrom2": None,
                "component_completeness": "not_reported", "origin": "not_reported",
            }),
        })
    return cell, atoms


def validate_diffraction_batch(batch: dict[str, Any], schema_path: str | Path) -> list[str]:
    validator = Draft202012Validator(_load(schema_path), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(batch), key=lambda item: list(item.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def score_candidate_reflections(
    case_path: str | Path,
    candidate_root: str | Path,
    output_root: str | Path,
    candidate_schema_path: str | Path,
    batch_schema_path: str | Path,
    *,
    dataset_id: str | None = None,
) -> dict[str, Any]:
    case_source = Path(case_path).resolve(strict=True)
    case = _load(case_source)
    datasets = available_reflection_datasets(case)
    if dataset_id is not None:
        datasets = [item for item in datasets if item.get("input_id") == dataset_id or item.get("source_dataset_id") == dataset_id]
    if len(datasets) != 1:
        if not datasets:
            raise ValueError("没有可计算的 hkl＋Fobs/Iobs 数据集；二维图像或仅来源记录不能自动评分。")
        raise ValueError("存在多个可计算反射数据集，必须明确选择一个；程序不会用固定权重自动合并。")
    dataset = datasets[0]
    candidates = [
        item for item in discover_candidates(case["case_id"], candidate_root)
        if item["record"]["geometry_checks"]["status"] != "fail"
        and item["record"]["selection"].get("is_representative") is True
        and item["record"]["metrics"].get("energy_per_repeat_ev") is not None
    ]
    if not candidates:
        raise ValueError("没有同时具备去重代表身份和快速能量结果的候选。")
    effective = []
    for item in candidates:
        evaluations = [evaluation for evaluation in item["record"].get("evaluations", []) if evaluation.get("status") == "complete"]
        if not evaluations:
            raise ValueError(f"候选有能量数值但缺少可追溯的松弛结构：{item['record']['candidate_id']}")
        evaluation = evaluations[-1]
        cif_path = Path(evaluation["relaxed_cif_path"]).resolve(strict=True)
        if _sha256(cif_path) != str(evaluation["relaxed_cif_sha256"]).upper():
            raise ValueError(f"松弛CIF哈希不一致：{item['record']['candidate_id']}")
        effective.append((item, cif_path))
    effective.sort(key=lambda pair: pair[0]["record"]["candidate_id"])
    identity = {
        "case_sha256": _sha256(case_source), "dataset_id": dataset["input_id"],
        "structures": [(item["record"]["candidate_id"], _sha256(path)) for item, path in effective],
    }
    batch_id = "diffraction_" + _json_hash(identity)[:16]
    batch_dir = Path(output_root).resolve() / case["case_id"] / batch_id
    details_dir = batch_dir / "reflection_details"
    details_dir.mkdir(parents=True, exist_ok=True)
    displacement, thermal_policy = _element_displacement_models(case)
    results = []
    overlap_present = any(row.get("overlap_group") for row in dataset["reflections"])
    selected_name = "R1_vs_Fobs_overlap_intensity_grouped" if overlap_present else "R1_vs_Fobs_all_rows"
    for item, cif_path in effective:
        record = item["record"]
        cell, atoms = _scoring_structure(cif_path, displacement)
        # AIREBO screening keeps the experimental cell fixed.  Reuse the
        # reported reflection d values so S0 and candidates share one exact
        # scattering-factor convention; cell-relaxed S2 uses current-cell d.
        details, metrics = calculate_reflection_metrics(cell, atoms, dataset, use_current_cell_d=False)
        details_path = details_dir / f"{record['candidate_id']}_reflections.csv"
        with details_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(details[0]))
            writer.writeheader(); writer.writerows(details)
        selected = float(metrics[selected_name])
        limitations = [
            "衍射比较在快速能量优化完成后独立执行，未混入AIREBO目标函数。",
            "候选统一采用相同的按元素实验ADP规则和满占位，不对单个候选拟合ADP。",
            "reported Fcalc只用于实现核验，不参与候选选择。",
        ]
        evaluation_core = {
            "kind": "experimental_diffraction_comparison", "status": "complete",
            "dataset_id": dataset["input_id"], "input_kind": dataset["kind"],
            "input_structure_path": str(cif_path), "input_structure_sha256": _sha256(cif_path),
            "scattering_model": "Gemmi IT92 neutral-atom X-ray scattering factors",
            "thermal_policy": thermal_policy, "reflection_count": int(metrics["reflection_count"]),
            "scale_to_observed": float(metrics["scale_to_fobs"]),
            "r1_all_rows": float(metrics["R1_vs_Fobs_all_rows"]),
            "r1_nonoverlap_rows": float(metrics["R1_vs_Fobs_nonoverlap_rows"]),
            "r1_overlap_grouped": float(metrics["R1_vs_Fobs_overlap_intensity_grouped"]),
            "pearson": float(metrics["pearson_Fcalc_vs_Fobs"]),
            "selected_mismatch_name": selected_name, "selected_mismatch": selected,
            "details_path": str(details_path), "details_sha256": _sha256(details_path), "limitations": limitations,
        }
        evaluation = {"evaluation_id": "diffraction_eval_" + _json_hash(evaluation_core)[:16], **evaluation_core}
        updated = append_diffraction_evaluation(item["path"], evaluation)
        validator = Draft202012Validator(_load(candidate_schema_path), format_checker=FormatChecker())
        validation_errors = list(validator.iter_errors(updated))
        if validation_errors:
            raise ValueError(f"衍射写回后的候选记录未通过Schema：{validation_errors[0].message}")
        results.append({
            "candidate_id": record["candidate_id"], "record_path": item["path"],
            "input_structure_path": str(cif_path), "input_structure_sha256": _sha256(cif_path),
            "energy_per_repeat_ev": float(record["metrics"]["energy_per_repeat_ev"]),
            "diffraction_mismatch": selected, "r1_all_rows": float(metrics["R1_vs_Fobs_all_rows"]),
            "r1_nonoverlap_rows": float(metrics["R1_vs_Fobs_nonoverlap_rows"]),
            "r1_overlap_grouped": float(metrics["R1_vs_Fobs_overlap_intensity_grouped"]),
            "pearson": float(metrics["pearson_Fcalc_vs_Fobs"]), "details_path": str(details_path),
        })
    for rank, result in enumerate(sorted(results, key=lambda row: row["energy_per_repeat_ev"]), start=1):
        result["energy_rank"] = rank
    for rank, result in enumerate(sorted(results, key=lambda row: row["diffraction_mismatch"]), start=1):
        result["diffraction_rank"] = rank
    screening = screen_candidates(case["case_id"], candidate_root)
    results.sort(key=lambda row: row["diffraction_rank"])
    batch = {
        "schema_id": "urn:masters:schema:diffraction-batch:1.0.0", "schema_version": "1.0.0",
        "batch_id": batch_id, "case_id": case["case_id"], "created_at": datetime.now(timezone.utc).isoformat(), "status": "complete",
        "dataset": {
            "input_id": dataset["input_id"], "source_dataset_id": dataset["source_dataset_id"], "kind": dataset["kind"],
            "reflection_count": len(dataset["reflections"]), "case_path": str(case_source), "case_sha256": _sha256(case_source),
        },
        "method": {
            "atomic_form_factors": "Gemmi IT92 neutral-atom X-ray scattering factors", "occupancy": "1.0 for every candidate atom",
            "thermal_motion": thermal_policy, "scale_factor": "least-squares amplitude scale per candidate",
            "overlap_treatment": "sum observed and calculated intensities within each overlap group, then compare amplitudes",
            "optimization_coupling": "post_optimization_only",
        },
        "ranking_metric": selected_name, "results": results,
        "pareto_summary": {"pareto_ranked": screening["summary"]["pareto_ranked"], "pareto_retained": screening["summary"]["pareto_retained"]},
        "limitations": [
            "候选排序只使用实验Fobs或sqrt(Iobs)；文献Fcalc不作为独立实验数据。",
            "没有逐反射不确定度时，R1是不带权诊断指标。",
            "二维纤维衍射原图在v1中只保存来源，不参与自动评分。",
            "能量和衍射保持独立指标，只通过Pareto关系筛选，没有固定加权总分。",
        ],
    }
    errors = validate_diffraction_batch(batch, batch_schema_path)
    if errors:
        raise ValueError("衍射批处理记录未通过Schema：\n" + "\n".join(errors[:8]))
    batch_path = batch_dir / "diffraction_batch_record.json"
    batch_path.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(batch_path), "batch": batch, "screening": screening}
