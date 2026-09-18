"""一般有机聚合物的 xTB/QE 运行环境与 DFT 校准准备计划。"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .task_control import probe_qe_runtime


COMMON_ATOMIC_MASSES = {
    "H": 1.008, "B": 10.81, "C": 12.011, "N": 14.007, "O": 15.999,
    "F": 18.998403, "Si": 28.085, "P": 30.973762, "S": 32.06,
    "Cl": 35.45, "Br": 79.904, "I": 126.90447, "Se": 78.971,
}


def _load(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("JSON 顶层必须是对象。")
    return payload


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def _decode(raw: bytes) -> str:
    if raw.count(b"\x00") > max(2, len(raw) // 8):
        return raw.decode("utf-16le", errors="replace").strip()
    return raw.decode("utf-8", errors="replace").strip()


def probe_xtb_runtime(timeout_seconds: int = 20) -> dict[str, Any]:
    """只读检查 WSL 中的 xtb，并记录实际版本输出。"""

    command = ["wsl.exe", "bash", "-lc", "set -e; command -v xtb; xtb --version 2>&1 | head -n 8"]
    try:
        completed = subprocess.run(
            command, capture_output=True, timeout=timeout_seconds, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "message": f"xTB 运行环境检查失败：{exc}", "version_text": ""}
    stdout_text = _decode(completed.stdout)
    stderr_text = _decode(completed.stderr)
    details = "\n".join(part for part in (stdout_text, stderr_text) if part)
    ok = completed.returncode == 0 and bool(re.search(rb"(?:^|/)xtb(?:\r?\n|$)", completed.stdout, re.IGNORECASE))
    return {
        "ok": ok,
        "message": "xTB 运行环境可用。" if ok else "WSL 中没有找到可运行的 xTB。",
        "version_text": details,
    }


def scan_qe_pseudopotentials(
    pseudo_dir: str = "/usr/share/espresso/pseudo", timeout_seconds: int = 30,
) -> dict[str, Any]:
    """只读列出 WSL 赝势目录中的 UPF 文件及 SHA-256；不自动认定其科学适用性。"""

    if not re.fullmatch(r"/[A-Za-z0-9_./+-]+", pseudo_dir):
        raise ValueError("赝势目录必须是简单的绝对 WSL 路径。")
    quoted = shlex.quote(pseudo_dir)
    script = f"set -e; test -d {quoted}; find {quoted} -maxdepth 1 -type f -iname '*.UPF' -exec sha256sum {{}} +"
    command = ["wsl.exe", "bash", "-lc", script]
    try:
        completed = subprocess.run(
            command, capture_output=True, timeout=timeout_seconds, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "pseudo_dir": pseudo_dir, "message": f"UPF 扫描失败：{exc}", "files": []}
    stdout_text = _decode(completed.stdout)
    stderr_text = _decode(completed.stderr)
    details = "\n".join(part for part in (stdout_text, stderr_text) if part)
    files: list[dict[str, str]] = []
    if completed.returncode == 0:
        for line in details.splitlines():
            parts = line.strip().split(maxsplit=1)
            if len(parts) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                continue
            installed_path = parts[1].strip()
            files.append({
                "filename": PurePosixPath(installed_path).name,
                "installed_path": installed_path,
                "sha256": parts[0].upper(),
            })
    return {
        "ok": completed.returncode == 0,
        "pseudo_dir": pseudo_dir,
        "message": f"发现 {len(files)} 个 UPF 文件。" if completed.returncode == 0 else "无法读取 QE 赝势目录。",
        "files": sorted(files, key=lambda item: item["filename"].lower()),
    }


def _read_upf_prefix(installed_path: str, timeout_seconds: int = 20) -> str:
    """读取 UPF 头部；同时支持 Windows 文件和 WSL 内的绝对路径。"""

    local = Path(installed_path)
    if local.is_file():
        return local.read_bytes()[:262144].decode("utf-8", errors="replace")
    if not re.fullmatch(r"/[A-Za-z0-9_./+\-]+", installed_path):
        raise ValueError("UPF 路径既不是本地文件，也不是安全的绝对 WSL 路径。")
    script = f"set -e; test -f {shlex.quote(installed_path)}; head -c 262144 -- {shlex.quote(installed_path)}"
    try:
        completed = subprocess.run(
            ["wsl.exe", "bash", "-lc", script], capture_output=True, timeout=timeout_seconds,
            check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"无法读取 UPF：{exc}") from exc
    if completed.returncode != 0:
        details = "\n".join(part for part in (_decode(completed.stdout), _decode(completed.stderr)) if part)
        raise ValueError("无法读取 UPF 文件。" + (f" {details}" if details else ""))
    return completed.stdout.decode("utf-8", errors="replace")


def _upf_attribute(header: str, name: str) -> str | None:
    match = re.search(rf"\b{re.escape(name)}\s*=\s*(['\"])(.*?)\1", header, re.IGNORECASE | re.DOTALL)
    return match.group(2).strip() if match else None


def _positive_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value.replace("D", "E").replace("d", "e"))
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _normalize_xc_functional(value: str | None) -> str | None:
    if not value:
        return None
    raw = " ".join(value.strip().upper().split())
    tokens = set(raw.split())
    if raw == "PBE" or {"PBX", "PBC"}.issubset(tokens):
        return "PBE"
    if "PBESOL" in raw or {"PSX", "PSC"}.issubset(tokens):
        return "PBESOL"
    return raw


def parse_upf_metadata(text: str, *, filename: str = "") -> dict[str, Any]:
    """从 UPF v2 或常见旧式头部提取可审计元数据。"""

    version_match = re.search(r"<UPF\b[^>]*\bversion\s*=\s*(['\"])(.*?)\1", text, re.IGNORECASE)
    header_match = re.search(r"<PP_HEADER\b(.*?)(?:/\s*>|>.*?</PP_HEADER\s*>)", text, re.IGNORECASE | re.DOTALL)
    header = header_match.group(1) if header_match else ""
    functional_raw = _upf_attribute(header, "functional")
    metadata = {
        "upf_format_version": version_match.group(2).strip() if version_match else None,
        "element": _upf_attribute(header, "element"),
        "pseudopotential_type": _upf_attribute(header, "pseudo_type") or _upf_attribute(header, "type"),
        "exchange_correlation": _normalize_xc_functional(functional_raw),
        "exchange_correlation_raw": functional_raw,
        "generator": _upf_attribute(header, "generated"),
        "author": _upf_attribute(header, "author"),
        "generation_date": _upf_attribute(header, "date"),
        "suggested_ecutwfc_Ry": _positive_float(_upf_attribute(header, "wfc_cutoff")),
        "suggested_ecutrho_Ry": _positive_float(_upf_attribute(header, "rho_cutoff")),
    }
    info_match = re.search(r"<PP_INFO\b[^>]*>(.*?)</PP_INFO\s*>", text, re.IGNORECASE | re.DOTALL)
    info = info_match.group(1) if info_match else text[:20000]
    fallbacks: dict[str, tuple[str, ...]] = {
        "element": (r"(?im)^\s*Element\s*:\s*([A-Z][a-z]?)\s*$",),
        "pseudopotential_type": (r"(?im)^\s*Pseudopotential\s+type\s*:\s*([^\r\n<]+)",),
        "exchange_correlation": (r"(?im)^\s*Functional\s*:\s*([^\r\n<]+)",),
        "generator": (r"(?im)^\s*(Generated\s+using[^\r\n<]+)",),
        "author": (r"(?im)^\s*Author\s*:\s*([^\r\n<]+)",),
        "generation_date": (r"(?im)^\s*Generation\s+date\s*:\s*([^\r\n<]+)",),
    }
    for key, patterns in fallbacks.items():
        if metadata[key]:
            continue
        for pattern in patterns:
            match = re.search(pattern, info)
            if match:
                metadata[key] = match.group(1).strip()
                break
    if metadata["exchange_correlation_raw"] is None and metadata["exchange_correlation"]:
        metadata["exchange_correlation_raw"] = metadata["exchange_correlation"]
    metadata["exchange_correlation"] = _normalize_xc_functional(metadata["exchange_correlation_raw"])
    if metadata["suggested_ecutwfc_Ry"] is None:
        match = re.search(r"(?i)Suggested\s+(?:minimum\s+)?cutoff\s+for\s+wavefunctions?\s*:\s*([0-9.EeDd+\-]+)", info)
        metadata["suggested_ecutwfc_Ry"] = _positive_float(match.group(1) if match else None)
    if metadata["suggested_ecutrho_Ry"] is None:
        match = re.search(r"(?i)Suggested\s+(?:minimum\s+)?cutoff\s+for\s+charge\s+density\s*:\s*([0-9.EeDd+\-]+)", info)
        metadata["suggested_ecutrho_Ry"] = _positive_float(match.group(1) if match else None)
    if not metadata["element"] and filename:
        match = re.match(r"([A-Z][a-z]?)(?:[._-])", filename)
        metadata["element"] = match.group(1) if match else None
    if metadata["element"]:
        metadata["element"] = str(metadata["element"]).strip().title()
    for key in ("pseudopotential_type", "exchange_correlation"):
        if metadata[key]:
            metadata[key] = str(metadata[key]).strip()
    return metadata


def inspect_upf_candidate(candidate: dict[str, Any], *, expected_element: str) -> dict[str, Any]:
    """读取单个候选文件，并把文件身份、UPF 元数据和检查结果放在一起。"""

    selected = {
        "filename": str(candidate["filename"]),
        "installed_path": str(candidate["installed_path"]),
        "sha256": str(candidate["sha256"]).upper(),
    }
    try:
        metadata = parse_upf_metadata(
            _read_upf_prefix(selected["installed_path"]), filename=selected["filename"],
        )
        read_error = None
    except ValueError as exc:
        metadata = parse_upf_metadata("", filename=selected["filename"])
        read_error = str(exc)
    checks = {
        "file_read": "pass" if read_error is None else "fail",
        "element_matches": "pass" if metadata.get("element") == expected_element else "fail",
        "functional_present": "pass" if metadata.get("exchange_correlation") else "fail",
        "type_present": "pass" if metadata.get("pseudopotential_type") else "fail",
        "suggested_ecutwfc_present": "pass" if metadata.get("suggested_ecutwfc_Ry") else "fail",
        "suggested_ecutrho_present": "pass" if metadata.get("suggested_ecutrho_Ry") else "fail",
    }
    return {
        "element": expected_element,
        "selected_file": selected,
        "metadata": metadata,
        "checks": checks,
        "status": "ready_for_confirmation" if all(value == "pass" for value in checks.values()) else "blocked",
        "message": read_error or ("UPF 元数据完整，等待用户确认。" if all(value == "pass" for value in checks.values()) else "UPF 元数据不完整或元素不匹配。"),
    }


def inspect_upf_selections(setup_path: str | Path, selected_filenames: dict[str, str]) -> dict[str, Any]:
    """按准备计划逐元素读取用户所选 UPF；此函数不保存确认。"""

    setup_source = Path(setup_path).resolve(strict=True)
    setup = _load(setup_source)
    if setup.get("schema_id") != "urn:masters:schema:compute-setup:1.0.0":
        raise ValueError("所选文件不是 MASTERS 计算准备记录。")
    rows = []
    for assignment in setup["qe_calibration"]["required_elements"]:
        element = str(assignment["element"])
        filename = str(selected_filenames.get(element, "")).strip()
        candidate = next((item for item in assignment.get("candidates", []) if item.get("filename") == filename), None)
        if candidate is None:
            raise ValueError(f"{element} 尚未选择有效的 UPF 文件。")
        rows.append(inspect_upf_candidate(candidate, expected_element=element))
    functionals = sorted({str(row["metadata"].get("exchange_correlation") or "").strip().upper() for row in rows} - {""})
    return {
        "setup_path": str(setup_source),
        "setup_sha256": _sha256(setup_source),
        "case_id": setup["case_id"],
        "elements": rows,
        "functional_consistency": "pass" if len(functionals) == 1 else "fail",
        "normalized_functionals": functionals,
        "status": "ready_for_confirmation" if rows and all(row["status"] == "ready_for_confirmation" for row in rows) and len(functionals) == 1 else "blocked",
    }


def _required_elements(case: dict[str, Any]) -> list[str]:
    graph = ((case.get("chemistry") or {}).get("repeat_graph") or {})
    elements = sorted({str(atom.get("element", "")).strip() for atom in graph.get("atoms") or []} - {""})
    if elements:
        return elements
    for name in ("working", "standard", "source"):
        representation = (case.get("representations") or {}).get(name) or {}
        elements = sorted({str(atom.get("element", "")).strip() for atom in representation.get("atoms") or []} - {""})
        if elements:
            return elements
    raise ValueError("输入没有可识别的元素组成。")


def _cell(case: dict[str, Any]) -> dict[str, float]:
    for name in ("working", "standard", "source"):
        cell = ((case.get("representations") or {}).get(name) or {}).get("cell")
        if cell:
            return {key: float(cell[key]) for key in (
                "a_angstrom", "b_angstrom", "c_angstrom", "alpha_deg", "beta_deg", "gamma_deg"
            )}
    raise ValueError("输入没有晶胞，不能建立 k 点收敛测试计划。")


def _reciprocal_lengths(cell: dict[str, float]) -> list[float]:
    a, b, c = (cell[name] for name in ("a_angstrom", "b_angstrom", "c_angstrom"))
    alpha, beta, gamma = (math.radians(cell[name]) for name in ("alpha_deg", "beta_deg", "gamma_deg"))
    va = (a, 0.0, 0.0)
    vb = (b * math.cos(gamma), b * math.sin(gamma), 0.0)
    cx = c * math.cos(beta)
    cy = c * (math.cos(alpha) - math.cos(beta) * math.cos(gamma)) / math.sin(gamma)
    cz2 = c * c - cx * cx - cy * cy
    if cz2 <= 0:
        raise ValueError("晶胞角度产生非正体积，不能建立 k 点计划。")
    vc = (cx, cy, math.sqrt(cz2))

    def cross(u: tuple[float, float, float], v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

    volume = sum(va[i] * cross(vb, vc)[i] for i in range(3))
    reciprocal = []
    for u, v in ((vb, vc), (vc, va), (va, vb)):
        vector = tuple(2 * math.pi * value / volume for value in cross(u, v))
        reciprocal.append(math.sqrt(sum(value * value for value in vector)))
    return reciprocal


def _kpoint_candidates(cell: dict[str, float]) -> list[dict[str, Any]]:
    reciprocal = _reciprocal_lengths(cell)
    candidates = []
    for label, spacing in (("coarse", 0.50), ("medium", 0.35), ("fine", 0.25)):
        grid = [max(1, math.ceil(length / spacing)) for length in reciprocal]
        candidates.append({"label": label, "target_spacing_inv_angstrom": spacing, "grid": grid})
    return candidates


def _runtime_summary(runtime: dict[str, Any], *, version_key: str) -> dict[str, Any]:
    text = str(runtime.get(version_key) or runtime.get("details") or runtime.get("version_text") or "")
    return {"ok": bool(runtime.get("ok")), "message": str(runtime.get("message", "")), "version_text": text[:4000]}


def build_compute_setup(
    case_path: str | Path,
    *,
    xtb_runtime: dict[str, Any],
    qe_runtime: dict[str, Any],
    pseudo_inventory: dict[str, Any],
) -> dict[str, Any]:
    """建立环境/赝势/收敛测试准备计划，不替用户自动选择 UPF。"""

    source = Path(case_path).resolve(strict=True)
    case = _load(source)
    elements = _required_elements(case)
    cell = _cell(case)
    inventory = pseudo_inventory.get("files") or []
    assignments = []
    missing = []
    for element in elements:
        pattern = re.compile(rf"^{re.escape(element)}(?:[._-])", re.IGNORECASE)
        candidates = [item for item in inventory if pattern.match(str(item.get("filename", "")))]
        status = "missing" if not candidates else ("single_candidate" if len(candidates) == 1 else "multiple_candidates")
        if not candidates:
            missing.append(element)
        assignments.append({"element": element, "status": status, "candidates": candidates})

    blockers = []
    if not qe_runtime.get("ok"):
        blockers.append("Quantum ESPRESSO 运行环境未通过检查。")
    if not pseudo_inventory.get("ok"):
        blockers.append("QE 赝势目录无法读取。")
    if missing:
        blockers.append("缺少这些元素的 UPF 候选：" + "、".join(missing))
    route_ready = str((case.get("route_decision") or {}).get("status")) == "ready_for_s0"
    repeat_review = str((((case.get("chemistry") or {}).get("repeat_graph") or {}).get("review_status", "unknown")))
    topology_ready = route_ready or repeat_review in {"accepted", "human_verified", "valid"}
    xtb_status = "unavailable"
    if xtb_runtime.get("ok"):
        xtb_status = "ready_for_fixed_cell_trial" if topology_ready else "blocked_topology_review"

    source_hash = _sha256(source)
    identity = {
        "source_sha256": source_hash,
        "elements": elements,
        "pseudo_inventory": [[item["element"], item["status"], [c["sha256"] for c in item["candidates"]]] for item in assignments],
        "xtb_ok": bool(xtb_runtime.get("ok")), "qe_ok": bool(qe_runtime.get("ok")),
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "schema_id": "urn:masters:schema:compute-setup:1.0.0",
        "schema_version": "1.0.0", "setup_id": "compute_setup_" + digest[:16],
        "case_id": str(case.get("case_id", "unknown_case")),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {"path": str(source), "sha256": source_hash},
        "chemical_scope": {"elements": elements, "cell": cell},
        "runtime": {
            "xtb": _runtime_summary(xtb_runtime, version_key="version_text"),
            "qe": _runtime_summary(qe_runtime, version_key="details"),
        },
        "xtb_plan": {
            "status": xtb_status, "model": "mcGFN-FF/GFN-FF",
            "first_trial": "fixed_cell_atomic_optimization_with_--nocellopt",
            "requirements": ["周期连接已核对", "总电荷明确", "与DFT代表子集交叉验证"],
        },
        "qe_calibration": {
            "status": "blocked" if blockers else "ready_for_pseudopotential_selection",
            "functional": "PBE", "dispersion": "Grimme D3",
            "pseudopotential_policy": {
                "preferred_source": "SSSP PBE efficiency for routine calibration; precision subset for cross-check",
                "selection_rule": "用户确认每个元素的同一PBE库版本；记录文件、类型、来源、许可证与SHA-256",
                "inventory_only": True,
                "pseudo_dir": str(pseudo_inventory.get("pseudo_dir", "/usr/share/espresso/pseudo")),
            },
            "required_elements": assignments,
            "cutoff_plan": {
                "status": "awaiting_selected_UPF_metadata",
                "rule": "读取所选UPF/SSSP建议值后生成递增截断能组；最终值由本体系总能、力和压力收敛共同决定",
                "candidate_ecutwfc_Ry": [], "candidate_ecutrho_Ry": [],
            },
            "kpoint_plan": {
                "status": "initial_grids_pending_convergence",
                "basis": "根据晶胞倒易矢量长度生成粗、中、细三组初始网格；不是最终自动答案",
                "candidates": _kpoint_candidates(cell),
            },
            "required_observables": ["total_energy_per_atom", "maximum_force", "stress_or_pressure", "SCF_iterations"],
        },
        "status": "blocked" if blockers else "ready_for_calibration",
        "blocking_conditions": blockers,
        "warnings": [
            "发现UPF文件不等于已经选择赝势；必须核对PBE、库版本、赝势类型和建议截断能。",
            "k点网格由晶胞几何给出初始候选，必须用实际收敛结果选择。",
            "xTB固定晶胞试算只用于快速预处理/筛选，不能代替PBE-D3正式结果。",
        ],
    }


def validate_compute_setup(payload: dict[str, Any], schema_path: str | Path) -> list[str]:
    validator = Draft202012Validator(_load(schema_path), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.absolute_path))
    return ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]


def save_compute_setup(
    case_path: str | Path, output_root: str | Path, schema_path: str | Path,
    *, xtb_runtime: dict[str, Any] | None = None, qe_runtime: dict[str, Any] | None = None,
    pseudo_inventory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    xtb = xtb_runtime if xtb_runtime is not None else probe_xtb_runtime()
    qe = qe_runtime if qe_runtime is not None else probe_qe_runtime()
    inventory = pseudo_inventory if pseudo_inventory is not None else scan_qe_pseudopotentials()
    setup = build_compute_setup(case_path, xtb_runtime=xtb, qe_runtime=qe, pseudo_inventory=inventory)
    errors = validate_compute_setup(setup, schema_path)
    if errors:
        raise ValueError("计算环境准备计划未通过Schema：\n" + "\n".join(errors[:8]))
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in setup["case_id"])
    destination = Path(output_root).resolve() / safe_case / f"{setup['setup_id']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(setup, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(destination), "setup": _load(destination)}


def discover_compute_setups(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    result = []
    if not folder.exists():
        return result
    for path in sorted(folder.glob("compute_setup_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            payload = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload.get("schema_id") == "urn:masters:schema:compute-setup:1.0.0":
            result.append({"path": str(path.resolve()), "setup": payload})
    return result


def _validate_with_schema(payload: dict[str, Any], schema_path: str | Path, label: str) -> None:
    validator = Draft202012Validator(_load(schema_path), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.absolute_path))
    if errors:
        messages = ["/" + "/".join(str(part) for part in error.absolute_path) + "：" + error.message for error in errors]
        raise ValueError(f"{label}未通过 Schema：\n" + "\n".join(messages[:8]))


def save_upf_selection(
    setup_path: str | Path,
    selected_filenames: dict[str, str],
    confirmed_elements: set[str],
    output_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    """保存逐元素人工确认后的不可变 UPF 选择记录。"""

    review = inspect_upf_selections(setup_path, selected_filenames)
    required = {row["element"] for row in review["elements"]}
    missing_confirmation = sorted(required - set(confirmed_elements))
    blockers = []
    if review["status"] != "ready_for_confirmation":
        blockers.append("至少一个 UPF 的元数据检查未通过。")
    if review["functional_consistency"] != "pass":
        blockers.append("各元素 UPF 的交换-相关泛函不一致。")
    if missing_confirmation:
        blockers.append("这些元素尚未人工确认：" + "、".join(missing_confirmation))
    if blockers:
        raise ValueError("不能保存 UPF 选择：" + "；".join(blockers))
    for row in review["elements"]:
        row["user_confirmed"] = row["element"] in confirmed_elements
        row["confirmed_at"] = datetime.now(timezone.utc).isoformat()
    identity = {
        "setup_sha256": review["setup_sha256"],
        "files": [[row["element"], row["selected_file"]["sha256"]] for row in review["elements"]],
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    payload = {
        "schema_id": "urn:masters:schema:upf-selection:1.0.0",
        "schema_version": "1.0.0",
        "selection_id": "upf_selection_" + digest[:16],
        "case_id": review["case_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "compute_setup": {"path": review["setup_path"], "sha256": review["setup_sha256"]},
        "functional_consistency": {
            "status": review["functional_consistency"],
            "normalized_functionals": review["normalized_functionals"],
        },
        "elements": review["elements"],
        "status": "confirmed",
        "blocking_conditions": [],
        "warnings": [
            "UPF 中的建议截断能只是收敛测试起点，不是本体系的最终收敛值。",
            "本记录确认的是具体文件身份和元数据；最终设置仍需根据计算结果选定。",
        ],
    }
    _validate_with_schema(payload, schema_path, "UPF 选择记录")
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in payload["case_id"])
    destination = Path(output_root).resolve() / safe_case / f"{payload['selection_id']}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str(destination), "selection": _load(destination)}


def discover_upf_selections(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("upf_selection_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            payload = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload.get("schema_id") == "urn:masters:schema:upf-selection:1.0.0":
            result.append({"path": str(path.resolve()), "selection": payload})
    return result


def _working_structure(case: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    for name in ("working", "standard", "source"):
        representation = (case.get("representations") or {}).get(name) or {}
        cell = representation.get("cell")
        atoms = representation.get("atoms") or []
        if cell and atoms and all(atom.get("element") and atom.get("fractional_xyz") for atom in atoms):
            return cell, atoms
    raise ValueError("输入没有同时包含晶胞和完整分数坐标的结构表示。")


def _cell_vectors(cell: dict[str, Any]) -> list[tuple[float, float, float]]:
    a, b, c = (float(cell[name]) for name in ("a_angstrom", "b_angstrom", "c_angstrom"))
    alpha, beta, gamma = (math.radians(float(cell[name])) for name in ("alpha_deg", "beta_deg", "gamma_deg"))
    if abs(math.sin(gamma)) < 1e-12:
        raise ValueError("晶胞 gamma 角导致退化晶胞。")
    va = (a, 0.0, 0.0)
    vb = (b * math.cos(gamma), b * math.sin(gamma), 0.0)
    cx = c * math.cos(beta)
    cy = c * (math.cos(alpha) - math.cos(beta) * math.cos(gamma)) / math.sin(gamma)
    cz2 = c * c - cx * cx - cy * cy
    if cz2 <= 0:
        raise ValueError("晶胞参数不能生成正体积。")
    return [va, vb, (cx, cy, math.sqrt(cz2))]


def _round_up(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)


def _cutoff_candidates(selection: dict[str, Any]) -> tuple[list[int], list[int], float]:
    rows = selection["elements"]
    wfc_values = [row["metadata"].get("suggested_ecutwfc_Ry") for row in rows]
    rho_values = [row["metadata"].get("suggested_ecutrho_Ry") for row in rows]
    if any(value is None or float(value) <= 0 for value in wfc_values + rho_values):
        raise ValueError("至少一个已选 UPF 没有有效的波函数或电荷密度建议截断能。")
    base = _round_up(max(float(value) for value in wfc_values), 5)
    wfc = sorted({_round_up(base * factor, 5) for factor in (1.0, 1.2, 1.4, 1.6)})
    ratio = max(float(rho) / float(wave) for wave, rho in zip(wfc_values, rho_values))
    ratio = max(4.0, ratio)
    rho = [_round_up(value * ratio, 10) for value in wfc]
    return wfc, rho, ratio


def _qe_cutoff_input(
    *, case_id: str, cell: dict[str, Any], atoms: list[dict[str, Any]],
    selected: list[dict[str, Any]], ecutwfc: int, ecutrho: int,
    functional: str, pseudo_dir: str, k_grid: list[int],
) -> str:
    by_element = {row["element"]: row for row in selected}
    elements = sorted({str(atom["element"]) for atom in atoms})
    missing_mass = [element for element in elements if element not in COMMON_ATOMIC_MASSES]
    if missing_mass:
        raise ValueError("缺少这些元素的原子质量配置：" + "、".join(missing_mass))
    prefix = re.sub(r"[^A-Za-z0-9_]", "_", case_id)[:36] + f"_ecut{ecutwfc}"
    lines = [
        "&CONTROL", "  calculation = 'scf'", "  restart_mode = 'from_scratch'",
        f"  prefix = '{prefix}'", f"  pseudo_dir = '{pseudo_dir}'",
        f"  outdir = './scratch/{prefix}'", "  tstress = .true.", "  tprnfor = .true.",
        "  disk_io = 'low'", "/", "&SYSTEM", "  ibrav = 0",
        f"  nat = {len(atoms)}", f"  ntyp = {len(elements)}", f"  ecutwfc = {float(ecutwfc):.1f}",
        f"  ecutrho = {float(ecutrho):.1f}", f"  input_dft = '{functional}'",
        "  vdw_corr = 'grimme-d3'", "  dftd3_version = 3", "  occupations = 'fixed'",
        "  nosym = .true.", "/", "&ELECTRONS", "  electron_maxstep = 200",
        "  conv_thr = 1.0d-8", "  mixing_beta = 0.30", "/", "", "ATOMIC_SPECIES",
    ]
    for element in elements:
        lines.append(f"{element} {COMMON_ATOMIC_MASSES[element]:.8f} {by_element[element]['selected_file']['filename']}")
    lines.extend(["", "CELL_PARAMETERS angstrom"])
    for vector in _cell_vectors(cell):
        lines.append(" ".join(f"{value:.10f}" for value in vector))
    lines.extend(["", "ATOMIC_POSITIONS crystal"])
    for atom in atoms:
        x, y, z = (float(value) % 1.0 for value in atom["fractional_xyz"])
        lines.append(f"{atom['element']} {x:.10f} {y:.10f} {z:.10f}")
    lines.extend(["", "K_POINTS automatic", f"{k_grid[0]} {k_grid[1]} {k_grid[2]} 0 0 0", ""])
    return "\n".join(lines)


def generate_cutoff_convergence_inputs(
    case_path: str | Path,
    selection_path: str | Path,
    output_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any]:
    """用已确认的 UPF 生成一组固定结构、固定 k 网格的 QE 截断能 SCF 输入。"""

    case_source = Path(case_path).resolve(strict=True)
    selection_source = Path(selection_path).resolve(strict=True)
    case = _load(case_source)
    selection = _load(selection_source)
    if selection.get("schema_id") != "urn:masters:schema:upf-selection:1.0.0" or selection.get("status") != "confirmed":
        raise ValueError("UPF 选择尚未形成已确认记录。")
    if str(case.get("case_id")) != str(selection.get("case_id")):
        raise ValueError("UPF 选择记录与当前结构不属于同一个 case。")
    setup_path = Path(selection["compute_setup"]["path"])
    if not setup_path.is_file() or _sha256(setup_path) != selection["compute_setup"]["sha256"]:
        raise ValueError("计算准备记录缺失或内容已改变。")
    setup = _load(setup_path)
    cell, atoms = _working_structure(case)
    structure_elements = sorted({str(atom["element"]) for atom in atoms})
    selected_elements = sorted(row["element"] for row in selection["elements"])
    if structure_elements != selected_elements:
        raise ValueError("完整结构中的元素与已确认 UPF 元素不一致。")
    wfc_values, rho_values, ratio = _cutoff_candidates(selection)
    k_grid = list(setup["qe_calibration"]["kpoint_plan"]["candidates"][0]["grid"])
    functional = selection["functional_consistency"]["normalized_functionals"][0]
    pseudo_dir = setup["qe_calibration"]["pseudopotential_policy"]["pseudo_dir"]
    identity = {
        "case_sha256": _sha256(case_source), "selection_sha256": _sha256(selection_source),
        "wfc": wfc_values, "rho": rho_values, "k_grid": k_grid,
    }
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan_id = "cutoff_plan_" + digest[:16]
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in selection["case_id"])
    folder = Path(output_root).resolve() / safe_case / plan_id
    input_dir = folder / "inputs"
    input_files = []
    for ecutwfc, ecutrho in zip(wfc_values, rho_values):
        filename = f"ecutwfc_{ecutwfc:03d}_ecutrho_{ecutrho:04d}.in"
        input_files.append({"ecutwfc_Ry": ecutwfc, "ecutrho_Ry": ecutrho, "path": str((input_dir / filename).resolve())})
    payload = {
        "schema_id": "urn:masters:schema:cutoff-convergence-plan:1.0.0",
        "schema_version": "1.0.0", "plan_id": plan_id, "case_id": selection["case_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": {"path": str(case_source), "sha256": _sha256(case_source)},
        "upf_selection": {"path": str(selection_source), "sha256": _sha256(selection_source)},
        "method": {
            "engine": "Quantum ESPRESSO pw.x", "calculation": "scf", "functional": functional,
            "dispersion": "Grimme D3", "dispersion_version": 3, "pseudo_dir": pseudo_dir,
            "fixed_k_grid": k_grid, "k_offset": [0, 0, 0], "structure_fixed": True,
        },
        "cutoff_series": {
            "basis": "不低于全部已选 UPF 中最大的建议值，并按约 20% 递增；电荷密度截断能保持不低于 UPF 建议比例。",
            "max_recommended_ecutwfc_Ry": max(row["metadata"]["suggested_ecutwfc_Ry"] for row in selection["elements"]),
            "max_recommended_ecutrho_Ry": max(row["metadata"]["suggested_ecutrho_Ry"] for row in selection["elements"]),
            "rho_to_wfc_ratio": ratio, "points": input_files,
        },
        "status": "inputs_generated",
        "selection_rule": "比较相邻点的每原子总能、最大原子力和压力变化；达到项目阈值后选择最低的已收敛截断能。",
        "warnings": [
            "本阶段只生成输入，不代表已经完成收敛测试。",
            "所有测试点使用同一固定结构和同一初始 k 网格；完成截断能测试后仍需单独做 k 点收敛测试。",
        ],
    }
    _validate_with_schema(payload, schema_path, "截断能收敛测试计划")
    created = not (folder / "manifest.json").exists()
    if created:
        input_dir.mkdir(parents=True, exist_ok=True)
        for point in input_files:
            Path(point["path"]).write_text(_qe_cutoff_input(
                case_id=selection["case_id"], cell=cell, atoms=atoms, selected=selection["elements"],
                ecutwfc=point["ecutwfc_Ry"], ecutrho=point["ecutrho_Ry"], functional=functional,
                pseudo_dir=pseudo_dir, k_grid=k_grid,
            ), encoding="utf-8")
        script_lines = ["#!/usr/bin/env bash", "set -euo pipefail", "mkdir -p outputs scratch"]
        for point in input_files:
            name = Path(point["path"]).name
            script_lines.append(f"pw.x -in inputs/{name} | tee outputs/{Path(name).stem}.out")
        (folder / "run_cutoff_convergence.sh").write_text("\n".join(script_lines) + "\n", encoding="utf-8", newline="\n")
        csv_lines = ["ecutwfc_Ry,ecutrho_Ry,total_energy_Ry,total_energy_per_atom_Ry,maximum_force_Ry_per_bohr,pressure_kbar,scf_iterations"]
        csv_lines.extend(f"{w},{r},,,,," for w, r in zip(wfc_values, rho_values))
        (folder / "results_template.csv").write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
        (folder / "manifest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"created": created, "path": str((folder / "manifest.json").resolve()), "folder": str(folder), "plan": _load(folder / "manifest.json")}


def discover_cutoff_plans(case_id: str, output_root: str | Path) -> list[dict[str, Any]]:
    safe_case = "".join(char if char.isalnum() or char in "-_" else "_" for char in case_id)
    folder = Path(output_root) / safe_case
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("cutoff_plan_*/manifest.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            payload = _load(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if payload.get("schema_id") == "urn:masters:schema:cutoff-convergence-plan:1.0.0":
            result.append({"path": str(path.resolve()), "plan": payload})
    return result
