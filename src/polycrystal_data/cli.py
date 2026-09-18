"""标准数据模型、三级验证和 Tashiro 派生记录命令行入口。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from .crystallography import prepare_derived_record_crystallography, write_review_cifs
from .derive import build_tashiro_derived_record
from .dft import (
    append_s1_structure_validation,
    complete_tashiro_s1,
    prepare_tashiro_s1,
    refresh_completed_s1_audit,
    register_s1_precheck,
)
from .models import DerivedRecord
from .provenance import write_json_new
from .s0 import build_s0_reported
from .s2a import complete_tashiro_s2a, prepare_tashiro_s2a, register_s2a_precheck
from .validation import recommend_route, run_three_level_validation


def _load_derived(path: str | Path) -> DerivedRecord:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return DerivedRecord.model_validate(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    derive = commands.add_parser("derive-tashiro", help="生成 Tashiro 第一版正式派生记录")
    derive.add_argument("source_json")
    derive.add_argument("polymer_definition_json")
    derive.add_argument("output_directory")

    validate = commands.add_parser("validate-derived", help="验证正式派生 JSON")
    validate.add_argument("derived_json")

    schema = commands.add_parser("export-schema", help="从 Pydantic 模型导出 JSON Schema")
    schema.add_argument("output_json")

    prepare = commands.add_parser("prepare-crystallography", help="补全空间群、展开 ASU 并生成三种晶体学表示")
    prepare.add_argument("derived_json")
    prepare.add_argument("output_directory")
    prepare.add_argument("--dedup-tolerance-angstrom", type=float, default=1e-5)
    prepare.add_argument("--symprec-angstrom", type=float, default=1e-3)

    s0 = commands.add_parser("build-s0", help="建立 Tashiro S0 并复算 59 行 Fcalc")
    s0.add_argument("crystallography_prepared_json")
    s0.add_argument("output_directory")

    s1 = commands.add_parser("prepare-s1", help="登记 DFT 校准证据并生成 Tashiro 正式 S1 输入")
    s1.add_argument("s0_record_json")
    s1.add_argument("cutoff_results_csv")
    s1.add_argument("kpoint_results_csv")
    s1.add_argument("runtime_audit_json")
    s1.add_argument("output_directory")

    precheck = commands.add_parser("register-s1-precheck", help="验证并登记 S1 静态预检输出")
    precheck.add_argument("s1_input_prepared_json")
    precheck.add_argument("precheck_output")
    precheck.add_argument("output_record_json")
    precheck.add_argument("output_report_json")

    complete_s1 = commands.add_parser("complete-s1", help="解析收敛的 QE relax 并建立正式 S1 结果")
    complete_s1.add_argument("s1_precheck_passed_json")
    complete_s1.add_argument("relax_output")
    complete_s1.add_argument("output_directory")

    refresh_s1 = commands.add_parser("refresh-s1-audit", help="不覆盖旧记录，追加 S1 验证和实际执行审计")
    refresh_s1.add_argument("s1_complete_json")
    refresh_s1.add_argument("relax_output")
    refresh_s1.add_argument("output_record_json")
    refresh_s1.add_argument("output_validation_json")

    validate_s1_structure = commands.add_parser("validate-s1-structure", help="追加 S1 空间群和周期连接复核")
    validate_s1_structure.add_argument("s1_complete_json")
    validate_s1_structure.add_argument("output_report_json")
    validate_s1_structure.add_argument("output_record_json")

    s2a = commands.add_parser("prepare-s2a", help="从正式 S1 生成固定链轴 c 的 S2a 输入")
    s2a.add_argument("s1_complete_json")
    s2a.add_argument("output_directory")

    s2a_precheck = commands.add_parser("register-s2a-precheck", help="验证并登记 S2a 静态预检")
    s2a_precheck.add_argument("s2a_input_prepared_json")
    s2a_precheck.add_argument("precheck_output")
    s2a_precheck.add_argument("output_record_json")
    s2a_precheck.add_argument("output_report_json")

    complete_s2a = commands.add_parser("complete-s2a", help="解析收敛的 S2a vc-relax 并完成阶段后验证")
    complete_s2a.add_argument("s2a_precheck_passed_json")
    complete_s2a.add_argument("vc_relax_output")
    complete_s2a.add_argument("output_directory")

    args = parser.parse_args()
    if args.command == "derive-tashiro":
        output_dir = Path(args.output_directory).resolve()
        record = build_tashiro_derived_record(
            args.source_json,
            args.polymer_definition_json,
            output_dir,
        )
        derived_path = write_json_new(output_dir / "derived" / "tashiro_1997_pe_derived_record_v1.json", record)
        write_json_new(output_dir / "reports" / "validation_report_v1.json", record.processing.validation)
        write_json_new(
            output_dir / "reports" / "data_usage_manifest_v1.json",
            {
                "workflow_mode": record.workflow_mode.value,
                "items": [item.model_dump(mode="json") for item in record.processing.data_usage_manifest],
            },
        )
        write_json_new(
            output_dir / "reports" / "assumption_manifest_v1.json",
            [item.model_dump(mode="json") for item in record.processing.assumptions],
        )
        print(f"DERIVED_RECORD_CREATED: {derived_path}")
        print(f"CAN_CONTINUE: {record.processing.validation.can_continue}")
        print(f"ROUTE: {record.processing.route_decision.status if record.processing.route_decision else 'unknown'}")
        return

    if args.command == "validate-derived":
        try:
            record = _load_derived(args.derived_json)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise SystemExit(f"PYDANTIC_VALIDATION_FAILED\n{exc}") from exc
        report = run_three_level_validation(record)
        route = recommend_route(record, report)
        print(json.dumps({"validation": report.model_dump(mode="json"), "route": route.model_dump(mode="json")}, ensure_ascii=False, indent=2))
        if not report.can_continue:
            raise SystemExit(2)
        return

    if args.command == "prepare-crystallography":
        source_record = _load_derived(args.derived_json)
        prepared_record = prepare_derived_record_crystallography(
            source_record,
            dedup_tolerance_angstrom=args.dedup_tolerance_angstrom,
            symprec=args.symprec_angstrom,
        )
        output_dir = Path(args.output_directory).resolve()
        record_path = write_json_new(
            output_dir / "derived" / "tashiro_1997_pe_crystallography_prepared_v1.json",
            prepared_record,
        )
        write_json_new(
            output_dir / "reports" / "crystallography_preparation_report_v1.json",
            prepared_record.processing.crystallography,
        )
        write_json_new(
            output_dir / "reports" / "validation_after_crystallography_v1.json",
            prepared_record.processing.validation,
        )
        cif_paths = write_review_cifs(prepared_record, output_dir / "cif_review")
        print(f"CRYSTALLOGRAPHY_RECORD_CREATED: {record_path}")
        print(f"AUTOMATIC_STEPS_COMPLETE: {prepared_record.processing.crystallography.automatic_steps_complete}")
        print(f"STATUS: {prepared_record.processing.crystallography.status}")
        print(f"CIFS_CREATED: {len(cif_paths)}")
        return

    if args.command == "build-s0":
        source_record = _load_derived(args.crystallography_prepared_json)
        output_dir = Path(args.output_directory).resolve()
        s0_record, summary = build_s0_reported(source_record, output_dir)
        record_path = write_json_new(
            output_dir / "derived" / "tashiro_1997_pe_S0_reported_v1.json",
            s0_record,
        )
        write_json_new(
            output_dir / "reports" / "validation_after_S0_v1.json",
            s0_record.processing.validation,
        )
        print(f"S0_RECORD_CREATED: {record_path}")
        print(f"R1_GROUPED: {summary['R1_overlap_intensity_grouped']:.8f}")
        print(f"IMPLEMENTATION_R1_VS_REPORTED_FCALC: {summary['implementation_validation_R1_vs_reported_Fcalc']:.8f}")
        return

    if args.command == "prepare-s1":
        source_record = _load_derived(args.s0_record_json)
        output_dir = Path(args.output_directory).resolve()
        s1_record = prepare_tashiro_s1(
            source_record,
            output_dir,
            args.cutoff_results_csv,
            args.kpoint_results_csv,
            args.runtime_audit_json,
        )
        record_path = write_json_new(
            output_dir / "derived" / "tashiro_1997_pe_S1_input_prepared_v1.json",
            s1_record,
        )
        write_json_new(output_dir / "reports" / "DFT_calibration_v1.json", s1_record.processing.dft_calibration)
        write_json_new(output_dir / "reports" / "validation_before_S1_v1.json", s1_record.processing.validation)
        print(f"S1_INPUT_RECORD_CREATED: {record_path}")
        print(f"CALIBRATION_STATUS: {s1_record.processing.dft_calibration.status}")
        print(f"S1_STATUS: {s1_record.results.s1.status}")
        return

    if args.command == "register-s1-precheck":
        source_record = _load_derived(args.s1_input_prepared_json)
        checked_record, summary = register_s1_precheck(source_record, args.precheck_output)
        record_path = write_json_new(args.output_record_json, checked_record)
        report_path = write_json_new(args.output_report_json, summary)
        print(f"S1_PRECHECK_RECORD_CREATED: {record_path}")
        print(f"S1_PRECHECK_REPORT_CREATED: {report_path}")
        print(f"PRECHECK_STATUS: {summary['status']}")
        return

    if args.command == "complete-s1":
        source_record = _load_derived(args.s1_precheck_passed_json)
        completed, summary = complete_tashiro_s1(source_record, args.relax_output, args.output_directory)
        record_path = write_json_new(
            Path(args.output_directory) / "derived" / "tashiro_1997_pe_S1_complete_v1.json",
            completed,
        )
        write_json_new(Path(args.output_directory) / "reports" / "validation_after_S1_v1.json", completed.processing.validation)
        print(f"S1_COMPLETE_RECORD_CREATED: {record_path}")
        print(f"FINAL_ENERGY_RY: {summary['final_energy_Ry']:.10f}")
        print(f"R1_GROUPED: {summary['diffraction']['R1_overlap_intensity_grouped']:.10f}")
        return

    if args.command == "refresh-s1-audit":
        source_record = _load_derived(args.s1_complete_json)
        refreshed = refresh_completed_s1_audit(source_record, args.relax_output)
        record_path = write_json_new(args.output_record_json, refreshed)
        report_path = write_json_new(args.output_validation_json, refreshed.processing.validation)
        print(f"S1_AUDIT_RECORD_CREATED: {record_path}")
        print(f"S1_VALIDATION_CREATED: {report_path}")
        print(f"NEXT_ROUTE: {refreshed.processing.route_decision.recommended_route}")
        return

    if args.command == "validate-s1-structure":
        source_record = _load_derived(args.s1_complete_json)
        validated = append_s1_structure_validation(source_record, args.output_report_json)
        record_path = write_json_new(args.output_record_json, validated)
        print(f"S1_STRUCTURE_VALIDATED_RECORD_CREATED: {record_path}")
        print(json.dumps(validated.results.s1.structure_validation, ensure_ascii=False, indent=2))
        return

    if args.command == "prepare-s2a":
        source_record = _load_derived(args.s1_complete_json)
        prepared = prepare_tashiro_s2a(source_record, args.output_directory)
        record_path = write_json_new(
            Path(args.output_directory) / "derived" / "tashiro_1997_pe_S2a_input_prepared_v1.json",
            prepared,
        )
        write_json_new(
            Path(args.output_directory) / "reports" / "validation_before_S2a_v1.json",
            prepared.processing.validation,
        )
        print(f"S2A_INPUT_RECORD_CREATED: {record_path}")
        print(f"S2A_STATUS: {prepared.results.s2a.status}")
        return

    if args.command == "register-s2a-precheck":
        source_record = _load_derived(args.s2a_input_prepared_json)
        checked, summary = register_s2a_precheck(source_record, args.precheck_output)
        record_path = write_json_new(args.output_record_json, checked)
        report_path = write_json_new(args.output_report_json, summary)
        print(f"S2A_PRECHECK_RECORD_CREATED: {record_path}")
        print(f"S2A_PRECHECK_REPORT_CREATED: {report_path}")
        print(f"PRECHECK_STATUS: {summary['status']}")
        return

    if args.command == "complete-s2a":
        source_record = _load_derived(args.s2a_precheck_passed_json)
        completed, summary = complete_tashiro_s2a(source_record, args.vc_relax_output, args.output_directory)
        record_path = write_json_new(
            Path(args.output_directory) / "derived" / "tashiro_1997_pe_S2a_complete_v1.json",
            completed,
        )
        write_json_new(
            Path(args.output_directory) / "reports" / "validation_after_S2a_v1.json",
            completed.processing.validation,
        )
        print(f"S2A_COMPLETE_RECORD_CREATED: {record_path}")
        print(f"FINAL_ENERGY_RY: {summary['final_energy_Ry']:.10f}")
        print(f"FINAL_CELL: {summary['final_cell']['a_angstrom']:.6f} {summary['final_cell']['b_angstrom']:.6f} {summary['final_cell']['c_angstrom']:.6f}")
        print(f"R1_GROUPED: {summary['diffraction']['R1_overlap_intensity_grouped']:.10f}")
        return

    write_json_new(args.output_json, DerivedRecord.model_json_schema())
    print(f"JSON_SCHEMA_CREATED: {Path(args.output_json).resolve()}")


if __name__ == "__main__":
    main()
