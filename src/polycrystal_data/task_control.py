"""Quantum ESPRESSO 阶段任务的发现、运行前检查与安全启动。

本模块不生成科学输入，只执行已经写入清单的 runner。已有输出无论成功与否都不会
被覆盖；失败或中断任务应在新目录中重新准备后再运行。
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STAGE_ALIASES = {
    "S1_fixed_cell": "S1",
    "S2a_transverse_relax": "S2a",
    "S2b_full_lengths_relax": "S2b",
}

RECORD_NAMES = {
    "S1": "S1_fixed_cell_record.json",
    "S2a": "S2a_transverse_record.json",
    "S2b": "S2b_full_lengths_record.json",
}

ANALYSIS_ARTIFACTS = {
    "S1": ["S1_fixed_cell_record.json", "S1_fixed_cell_full_cell_P1.cif"],
    "S2a": ["S2a_transverse_record.json", "S2a_transverse_full_cell_P1.cif"],
    "S2b": ["S2b_full_lengths_record.json", "S2b_full_lengths_full_cell_P1.cif"],
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _manifest_case_id(manifest: dict[str, Any]) -> str | None:
    case_path = (manifest.get("case") or {}).get("path")
    if not case_path:
        return None
    try:
        return _load(Path(case_path)).get("case_id")
    except (OSError, json.JSONDecodeError):
        return None


def output_has_job_done(path: str | Path) -> bool:
    output = Path(path)
    if not output.exists() or output.stat().st_size == 0:
        return False
    with output.open("rb") as stream:
        size = output.stat().st_size
        stream.seek(max(0, size - 128 * 1024))
        tail = stream.read().decode("utf-8", errors="replace")
    return "JOB DONE." in tail


def task_from_manifest(manifest_path: str | Path) -> dict[str, Any]:
    """把一个阶段输入清单转换为 GUI 可运行任务。"""

    manifest_path = Path(manifest_path).resolve(strict=True)
    manifest = _load(manifest_path)
    stage = STAGE_ALIASES.get(str(manifest.get("stage")))
    if stage is None:
        raise ValueError(f"不支持的 QE 阶段：{manifest.get('stage')}")
    artifacts = manifest.get("artifacts") or {}
    qe_input = Path(artifacts.get("qe_input", ""))
    runner = Path(artifacts.get("runner", ""))
    expected_output = Path(artifacts.get("expected_output", ""))
    record = manifest_path.parent / RECORD_NAMES[stage]
    output_exists = expected_output.exists()
    job_done = output_has_job_done(expected_output) if output_exists else False
    record_exists = record.exists()
    if job_done and record_exists:
        status, status_label = "complete", "已完成"
    elif job_done:
        status, status_label = "analysis_ready", "计算完成，待分析"
    elif output_exists:
        status, status_label = "output_exists", "已有输出，禁止覆盖"
    elif qe_input.exists() and runner.exists():
        status, status_label = "ready", "可运行"
    else:
        status, status_label = "missing_files", "输入不完整"
    return {
        "stage": stage,
        "manifest_path": str(manifest_path),
        "working_directory": str(manifest_path.parent),
        "qe_input": str(qe_input.resolve()) if qe_input else "",
        "runner": str(runner.resolve()) if runner else "",
        "expected_output": str(expected_output.resolve()) if expected_output else "",
        "record": str(record.resolve()),
        "status": status, "status_label": status_label,
        "can_start": status == "ready", "can_analyze": status == "analysis_ready",
        "job_done": job_done, "engine": manifest.get("engine") or {},
        "method": manifest.get("method") or {},
    }


def discover_qe_tasks(case_id: str, search_root: str | Path) -> dict[str, dict[str, Any]]:
    """寻找属于同一 case 的最新 S1/S2a/S2b 输入清单。"""

    found: dict[str, list[tuple[float, dict[str, Any]]]] = {"S1": [], "S2a": [], "S2b": []}
    for manifest_path in Path(search_root).glob("**/*_input_manifest.json"):
        try:
            manifest = _load(manifest_path)
        except (OSError, json.JSONDecodeError):
            continue
        stage = STAGE_ALIASES.get(str(manifest.get("stage")))
        if stage is None or _manifest_case_id(manifest) != case_id:
            continue
        task = task_from_manifest(manifest_path)
        found[stage].append((manifest_path.stat().st_mtime, task))
    return {stage: max(items, key=lambda pair: pair[0])[1] for stage, items in found.items() if items}


def windows_to_wsl_path(path: str | Path) -> str:
    """把常见 Windows 盘符路径转换为 WSL /mnt 路径。"""

    raw = str(Path(path).resolve()).replace("\\", "/")
    if len(raw) >= 3 and raw[1:3] == ":/":
        return f"/mnt/{raw[0].lower()}/{raw[3:]}"
    raise ValueError(f"当前只支持 Windows 盘符路径：{path}")


def probe_qe_runtime(timeout_seconds: int = 20) -> dict[str, Any]:
    """只读检查 WSL、pw.x 与 mpirun，并读取 QE 版本首行。"""

    command = [
        "wsl.exe",
        "bash",
        "-lc",
        "set -e; command -v pw.x; command -v mpirun; pw.x -in /dev/null 2>&1 | head -n 6",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "message": f"运行环境检查失败：{exc}", "details": "", "command": command}
    # stdout 通常为 UTF-8，Windows/WSL 服务提示可能单独以 UTF-16LE 写入 stderr；
    # 必须分别解码，不能在拼接后因少量 NUL 字节把整个正常输出误判成 UTF-16。
    def decode_stream(raw: bytes) -> str:
        if raw.count(b"\x00") > max(2, len(raw) // 8):
            return raw.decode("utf-16le", errors="replace").strip()
        return raw.decode("utf-8", errors="replace").strip()

    stdout_text = decode_stream(completed.stdout)
    stderr_text = decode_stream(completed.stderr)
    details = "\n".join(part for part in (stdout_text, stderr_text) if part)
    ok = completed.returncode == 0 and b"pw.x" in completed.stdout and b"mpirun" in completed.stdout
    return {
        "ok": ok,
        "message": "Quantum ESPRESSO 运行环境可用。" if ok else "WSL、pw.x 或 mpirun 未通过检查。",
        "details": details,
        "returncode": completed.returncode,
        "command": command,
    }


def preflight_task(task: dict[str, Any], *, runtime: dict[str, Any] | None = None) -> dict[str, Any]:
    """执行不会修改文件的运行前检查。"""

    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    manifest = Path(task.get("manifest_path", ""))
    qe_input = Path(task.get("qe_input", ""))
    runner = Path(task.get("runner", ""))
    expected = Path(task.get("expected_output", ""))
    add("输入清单", manifest.is_file(), str(manifest))
    add("QE 输入", qe_input.is_file() and qe_input.stat().st_size > 0 if qe_input.exists() else False, str(qe_input))
    add("运行脚本", runner.is_file() and runner.stat().st_size > 0 if runner.exists() else False, str(runner))
    if qe_input.is_file() and runner.is_file():
        input_text = qe_input.read_text(encoding="utf-8", errors="replace")
        runner_text = runner.read_text(encoding="utf-8", errors="replace")
        outdir_match = re.search(r"\boutdir\s*=\s*['\"]([^'\"]+)['\"]", input_text, flags=re.IGNORECASE)
        if outdir_match:
            requested = outdir_match.group(1).strip().replace("\\", "/").rstrip("/")
            requested = requested[2:] if requested.startswith("./") else requested
            prepared: set[str] = set()
            for line in runner_text.splitlines():
                stripped = line.strip()
                if not stripped.startswith("mkdir -p "):
                    continue
                try:
                    tokens = shlex.split(stripped)
                except ValueError:
                    continue
                if len(tokens) >= 3:
                    value = tokens[2].replace("\\", "/").rstrip("/")
                    prepared.add(value[2:] if value.startswith("./") else value)
            add(
                "QE 临时目录",
                requested in prepared,
                f"输入要求 {requested}；启动脚本准备：{', '.join(sorted(prepared)) or '无'}",
            )
    add("输出保护", not expected.exists(), "预期输出尚不存在" if not expected.exists() else f"已存在：{expected}")
    runtime_result = runtime if runtime is not None else probe_qe_runtime()
    add("QE 运行环境", bool(runtime_result.get("ok")), runtime_result.get("message", ""))
    ok = all(check["ok"] for check in checks)
    return {"ok": ok, "checks": checks, "runtime": runtime_result}


def build_wsl_runner_command(task: dict[str, Any]) -> list[str]:
    """建立不使用 shell=True 的 WSL 启动参数。"""

    working = windows_to_wsl_path(task["working_directory"])
    runner_name = Path(task["runner"]).name
    script = f"cd {shlex.quote(working)} && exec bash {shlex.quote('./' + runner_name)}"
    return ["wsl.exe", "bash", "-lc", script]


def write_task_state(task: dict[str, Any], status: str, **extra: Any) -> Path:
    """原子写入界面任务状态；不修改科学结果记录。"""

    destination = Path(task["working_directory"]) / "gui_task_state.json"
    payload = {
        "record_type": "polycryst_gui_task_state",
        "stage": task["stage"],
        "status": status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "manifest_path": task["manifest_path"],
        **extra,
    }
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, destination)
    return destination


def start_qe_task(task: dict[str, Any]) -> subprocess.Popen[str]:
    """安全启动一个已经通过运行前检查的 QE 任务。"""

    if Path(task["expected_output"]).exists():
        raise FileExistsError(f"输出文件已经存在，拒绝覆盖：{task['expected_output']}")
    command = build_wsl_runner_command(task)
    process = subprocess.Popen(
        command,
        cwd=task["working_directory"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    write_task_state(task, "running", pid=process.pid, command=command)
    return process


def _required_parent_paths(stage: str, manifest: dict[str, Any]) -> dict[str, Path]:
    """沿阶段记录的父级来源链找到分析函数所需文件。"""

    case = Path(manifest["case"]["path"])
    if stage == "S1":
        return {"case": case, "s0": Path(manifest["parent_s0"]["path"])}
    if stage == "S2a":
        s1 = Path(manifest["parent_S1"]["path"])
        s1_record = _load(s1)
        return {"case": case, "s0": Path(s1_record["parents"]["S0_record"]["path"]), "s1": s1}
    if stage == "S2b":
        s2a = Path(manifest["parent_S2a"]["path"])
        s2a_record = _load(s2a)
        return {
            "case": case,
            "s0": Path(s2a_record["parents"]["S0_record"]["path"]),
            "s1": Path(s2a_record["parents"]["S1_record"]["path"]),
            "s2a": s2a,
        }
    raise ValueError(f"不支持的阶段：{stage}")


def analyze_qe_task(
    task: dict[str, Any],
    *,
    comparison_root: str | Path | None = None,
) -> dict[str, Any]:
    """分析已完成的 QE 输出，并在 S2b 后生成新的四阶段比较记录。"""

    stage = task["stage"]
    workdir = Path(task["working_directory"])
    output = Path(task["expected_output"])
    manifest_path = Path(task["manifest_path"])
    if not output_has_job_done(output):
        raise ValueError("QE 输出没有 JOB DONE.，不能进入自动分析。")
    targets = [workdir / name for name in ANALYSIS_ARTIFACTS[stage]]
    existing = [path for path in targets if path.exists()]
    existing.extend(workdir.glob(f"{stage}_Fcalc_*_reflections.csv"))
    if existing:
        raise FileExistsError("分析目标已经存在，拒绝覆盖：" + ", ".join(str(path) for path in existing))
    manifest = _load(manifest_path)
    parents = _required_parent_paths(stage, manifest)
    missing = [str(path) for path in parents.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("缺少父级阶段记录：" + ", ".join(missing))

    from .qe_results import analyze_s1, analyze_s2a, analyze_s2b

    if stage == "S1":
        record = analyze_s1(parents["case"], parents["s0"], manifest_path, output, workdir)
    elif stage == "S2a":
        record = analyze_s2a(
            parents["case"], parents["s0"], parents["s1"], manifest_path, output, workdir
        )
    else:
        record = analyze_s2b(
            parents["case"], parents["s0"], parents["s1"], parents["s2a"],
            manifest_path, output, workdir,
        )

    result: dict[str, Any] = {
        "stage": stage,
        "status": record["status"],
        "record": str((workdir / RECORD_NAMES[stage]).resolve()),
        "comparison": None,
    }
    if stage == "S2b" and comparison_root is not None:
        from .stage_comparison import build_stage_comparison

        record_path = workdir / RECORD_NAMES[stage]
        digest = hashlib.sha256(record_path.read_bytes()).hexdigest().upper()[:12]
        safe_case = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in str(_load(parents["case"])["case_id"])
        )
        comparison_dir = Path(comparison_root) / safe_case / digest
        comparison_json = comparison_dir / "S0_S1_S2a_S2b_comparison.json"
        if comparison_json.exists():
            comparison = _load(comparison_json)
        else:
            comparison = build_stage_comparison(
                parents["case"], parents["s0"], parents["s1"], parents["s2a"],
                record_path, comparison_dir,
            )
        result["comparison"] = comparison.get("artifacts")
    write_task_state(task, "analysis_complete", result=result)
    return result
