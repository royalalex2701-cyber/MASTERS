from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from polycrystal_data.task_control import (
    analyze_qe_task,
    build_wsl_runner_command,
    discover_qe_tasks,
    output_has_job_done,
    preflight_task,
    windows_to_wsl_path,
    probe_qe_runtime,
)


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_output_tail_detection(tmp_path: Path) -> None:
    output = tmp_path / "qe.out"
    output.write_text("header\nJOB DONE.\n", encoding="utf-8")
    assert output_has_job_done(output)
    output.write_text("header only\n", encoding="utf-8")
    assert not output_has_job_done(output)


def test_windows_path_and_command_are_quoted() -> None:
    converted = windows_to_wsl_path(r"D:\ProgramFiles\Desktop\聚合物 晶体")
    assert converted == "/mnt/d/ProgramFiles/Desktop/聚合物 晶体"
    task = {
        "working_directory": r"D:\ProgramFiles\Desktop\聚合物 晶体",
        "runner": r"D:\ProgramFiles\Desktop\聚合物 晶体\run_S1.sh",
    }
    command = build_wsl_runner_command(task)
    assert command[:3] == ["wsl.exe", "bash", "-lc"]
    assert "'/mnt/d/ProgramFiles/Desktop/聚合物 晶体'" in command[3]


def test_discovery_and_preflight_never_overwrite_existing_output(tmp_path: Path) -> None:
    case = tmp_path / "case.json"
    _write_json(case, {"case_id": "case_demo"})
    stage = tmp_path / "S1"
    stage.mkdir()
    qe_input = stage / "demo.in"
    runner = stage / "run.sh"
    output = stage / "demo.out"
    record = stage / "S1_fixed_cell_record.json"
    qe_input.write_text("&CONTROL\n/\n", encoding="utf-8")
    runner.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    output.write_text("JOB DONE.\n", encoding="utf-8")
    record.write_text("{}", encoding="utf-8")
    _write_json(
        stage / "S1_input_manifest.json",
        {
            "stage": "S1_fixed_cell",
            "case": {"path": str(case)},
            "artifacts": {"qe_input": str(qe_input), "runner": str(runner), "expected_output": str(output)},
        },
    )
    task = discover_qe_tasks("case_demo", tmp_path)["S1"]
    assert task["status"] == "complete"
    assert not task["can_start"]
    report = preflight_task(task, runtime={"ok": True, "message": "ok"})
    assert not report["ok"]
    assert next(item for item in report["checks"] if item["name"] == "输出保护")["ok"] is False


def test_preflight_rejects_runner_that_does_not_prepare_qe_outdir(tmp_path: Path) -> None:
    qe_input = tmp_path / "demo.in"
    runner = tmp_path / "run.sh"
    qe_input.write_text("&CONTROL\n outdir = './scratch/demo'\n/\n", encoding="utf-8")
    runner.write_text("#!/usr/bin/env bash\nmkdir -p tmp\n", encoding="utf-8")
    task = {
        "manifest_path": str(tmp_path / "manifest.json"),
        "qe_input": str(qe_input),
        "runner": str(runner),
        "expected_output": str(tmp_path / "demo.out"),
    }
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    report = preflight_task(task, runtime={"ok": True, "message": "ok"})
    check = next(item for item in report["checks"] if item["name"] == "QE 临时目录")
    assert check["ok"] is False
    assert report["ok"] is False


def test_completed_output_without_record_is_analysis_ready(tmp_path: Path) -> None:
    case = tmp_path / "case.json"
    _write_json(case, {"case_id": "case_analysis"})
    stage = tmp_path / "S1"
    stage.mkdir()
    qe_input, runner, output = stage / "demo.in", stage / "run.sh", stage / "demo.out"
    qe_input.write_text("input", encoding="utf-8")
    runner.write_text("runner", encoding="utf-8")
    output.write_text("JOB DONE.\n", encoding="utf-8")
    _write_json(
        stage / "S1_input_manifest.json",
        {
            "stage": "S1_fixed_cell",
            "case": {"path": str(case)},
            "artifacts": {"qe_input": str(qe_input), "runner": str(runner), "expected_output": str(output)},
        },
    )
    task = discover_qe_tasks("case_analysis", tmp_path)["S1"]
    assert task["status"] == "analysis_ready"
    assert task["can_analyze"] is True
    assert task["can_start"] is False


def test_analysis_refuses_to_overwrite_existing_record(tmp_path: Path) -> None:
    output = tmp_path / "run.out"
    output.write_text("JOB DONE.\n", encoding="utf-8")
    manifest = tmp_path / "S1_input_manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    (tmp_path / "S1_fixed_cell_record.json").write_text("{}", encoding="utf-8")
    task = {
        "stage": "S1",
        "working_directory": str(tmp_path),
        "expected_output": str(output),
        "manifest_path": str(manifest),
    }
    try:
        analyze_qe_task(task)
    except FileExistsError as exc:
        assert "拒绝覆盖" in str(exc)
    else:
        raise AssertionError("existing analysis artifacts must block post-processing")


def test_real_s1_output_can_be_postprocessed_automatically(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    source_dir = root / "output" / "标准数据模型_v1" / "tashiro_S1_fixed_cell"
    source_manifest = source_dir / "S1_input_manifest.json"
    source_output = source_dir / "tashiro_pe_S1_fixed_cell.out"
    if not source_manifest.exists() or not source_output.exists():
        return
    output = tmp_path / source_output.name
    shutil.copy2(source_output, output)
    manifest_payload = json.loads(source_manifest.read_text(encoding="utf-8"))
    manifest = tmp_path / source_manifest.name
    manifest_payload["artifacts"]["expected_output"] = str(output)
    manifest.write_text(json.dumps(manifest_payload), encoding="utf-8")
    task = {
        "stage": "S1",
        "working_directory": str(tmp_path),
        "expected_output": str(output),
        "manifest_path": str(manifest),
    }
    result = analyze_qe_task(task)
    assert result["status"] == "complete"
    assert (tmp_path / "S1_fixed_cell_record.json").exists()
    assert (tmp_path / "S1_fixed_cell_full_cell_P1.cif").exists()
    assert (tmp_path / "S1_Fcalc_59_reflections.csv").exists()


def test_qe_probe_decodes_utf8_stdout_and_utf16_stderr_separately() -> None:
    completed = subprocess.CompletedProcess(
        args=[], returncode=0,
        stdout=b"/usr/bin/pw.x\n/usr/bin/mpirun\nProgram PWSCF v.6.7\n",
        stderr="WSL 系统提示".encode("utf-16le"),
    )
    with patch("polycrystal_data.task_control.subprocess.run", return_value=completed):
        result = probe_qe_runtime()
    assert result["ok"] is True
    assert "Program PWSCF" in result["details"]
    assert "WSL 系统提示" in result["details"]
