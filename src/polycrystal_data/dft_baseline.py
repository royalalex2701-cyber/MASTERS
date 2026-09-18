"""把赝势、截断能和 k 点收敛证据冻结为正式 DFT 参数基线。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def freeze_dft_baseline(
    kpoint_result_path: str | Path, output_root: str | Path, schema_path: str | Path,
) -> dict[str, Any]:
    kpoint_source = Path(kpoint_result_path).resolve(strict=True)
    kpoint = _load(kpoint_source)
    k_recommended = (kpoint.get("decision") or {}).get("recommended")
    if kpoint.get("schema_id") != "urn:masters:schema:kpoint-convergence-result:1.0.0" or not k_recommended:
        raise ValueError("k 点测试尚未形成可采用的收敛结论。")
    k_plan_path = Path(kpoint["plan"]["path"])
    if not k_plan_path.is_file() or _sha256(k_plan_path) != kpoint["plan"]["sha256"]:
        raise ValueError("k 点计划缺失或内容已改变。")
    k_plan = _load(k_plan_path)
    cutoff_path = Path(k_plan["cutoff_result"]["path"])
    if not cutoff_path.is_file() or _sha256(cutoff_path) != k_plan["cutoff_result"]["sha256"]:
        raise ValueError("截断能结果缺失或内容已改变。")
    cutoff = _load(cutoff_path)
    cutoff_recommended = (cutoff.get("decision") or {}).get("recommended")
    if not cutoff_recommended:
        raise ValueError("截断能结果没有推荐值。")
    selection_path = Path(k_plan["upf_selection"]["path"])
    if not selection_path.is_file() or _sha256(selection_path) != k_plan["upf_selection"]["sha256"]:
        raise ValueError("UPF 选择记录缺失或内容已改变。")
    selection = _load(selection_path)
    setup_path = Path(selection["compute_setup"]["path"])
    setup = _load(setup_path)
    engine_version = setup["runtime"]["qe"].get("version_text", "")
    identity = {
        "kpoint_sha256": _sha256(kpoint_source), "cutoff_sha256": _sha256(cutoff_path),
        "selection_sha256": _sha256(selection_path),
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    pseudos = []
    for row in selection["elements"]:
        pseudos.append({
            "element": row["element"], **row["selected_file"],
            "upf_format_version": row["metadata"].get("upf_format_version"),
            "pseudopotential_type": row["metadata"]["pseudopotential_type"],
            "exchange_correlation": row["metadata"]["exchange_correlation"],
            "exchange_correlation_raw": row["metadata"].get("exchange_correlation_raw"),
            "suggested_ecutwfc_Ry": row["metadata"]["suggested_ecutwfc_Ry"],
            "suggested_ecutrho_Ry": row["metadata"]["suggested_ecutrho_Ry"],
        })
    payload = {
        "schema_id": "urn:masters:schema:dft-baseline:1.0.0", "schema_version": "1.0.0",
        "baseline_id": "dft_baseline_" + digest[:16], "case_id": kpoint["case_id"],
        "created_at": datetime.now(timezone.utc).isoformat(), "status": "frozen",
        "engine": {"name": "Quantum ESPRESSO pw.x", "version_text": engine_version[:4000]},
        "method": {
            "exchange_correlation": k_plan["method"]["functional"], "dispersion": "Grimme D3",
            "dispersion_version": 3, "pseudo_dir": k_plan["method"]["pseudo_dir"],
            "ecutwfc_Ry": cutoff_recommended["ecutwfc_Ry"], "ecutrho_Ry": cutoff_recommended["ecutrho_Ry"],
            "k_grid": k_recommended["k_grid"], "k_offset": k_recommended["k_offset"],
            "occupations": "fixed", "electronic_conv_thr_Ry": 1.0e-8, "electron_maxstep": 200,
            "mixing_beta": 0.30, "ionic_dynamics": "bfgs", "energy_conv_thr_Ry": 1.0e-5,
            "force_conv_thr_Ry_per_bohr": 1.0e-4,
            "symmetry_handling": "nosym=true; complete full-cell atoms are explicitly optimized",
        },
        "pseudopotentials": sorted(pseudos, key=lambda item: item["element"]),
        "evidence": {
            "upf_selection": {"path": str(selection_path.resolve()), "sha256": _sha256(selection_path)},
            "cutoff_result": {"path": str(cutoff_path.resolve()), "sha256": _sha256(cutoff_path)},
            "kpoint_result": {"path": str(kpoint_source), "sha256": _sha256(kpoint_source)},
        },
        "scope": "当前 case 的 S1/S2 及由同一化学组成、同一 UPF 方案派生的候选结构；跨化学组成必须重新校准。",
        "warnings": ["该基线冻结计算参数，不冻结结构坐标。", "更换元素组成、UPF、泛函或色散方案后必须重新执行收敛测试。"],
    }
    errors = sorted(Draft202012Validator(_load(schema_path), format_checker=FormatChecker()).iter_errors(payload), key=lambda error: list(error.absolute_path))
    if errors:
        messages = ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]
        raise ValueError("DFT 参数基线未通过 Schema：\n" + "\n".join(messages[:8]))
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in payload["case_id"])
    destination = Path(output_root).resolve() / safe_case / f"{payload['baseline_id']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(destination), "baseline": _load(destination)}


def discover_dft_baselines(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("dft_baseline_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try: payload = _load(path)
        except (OSError, ValueError, json.JSONDecodeError): continue
        if payload.get("schema_id") == "urn:masters:schema:dft-baseline:1.0.0":
            result.append({"path": str(path.resolve()), "baseline": payload})
    return result
