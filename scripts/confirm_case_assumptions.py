"""记录人工确认，填入确定占位率并把晶体学任务推进到 ready_for_s0。"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared_case")
    parser.add_argument("confirmed_case")
    parser.add_argument("review_record")
    parser.add_argument("--reviewer", default="project_user")
    parser.add_argument("--accept-full-occupancy", action="store_true", required=True)
    parser.add_argument("--accept-polyethylene-graph", action="store_true", required=True)
    parser.add_argument(
        "--schema",
        default=str(PROJECT_ROOT / "schemas" / "polycryst_case_input_v1.schema.json"),
    )
    args = parser.parse_args()

    source_path = Path(args.prepared_case)
    case = json.loads(source_path.read_text(encoding="utf-8"))
    if not case["crystallography_preparation"]["automatic_steps_complete"]:
        raise SystemExit("晶体学自动准备尚未完成，不能确认并进入 S0")

    accepted_ids = {"project_registry_polyethylene_graph", "unreported_occupancy_full"}
    found_ids: set[str] = set()
    for assumption in case["assumption_manifest"]:
        if assumption["assumption_id"] in accepted_ids:
            assumption["status"] = "accepted"
            assumption["reason"] += " 项目用户已明确确认用于本次计算。"
            found_ids.add(assumption["assumption_id"])
    if found_ids != accepted_ids:
        raise SystemExit(f"缺少待确认假设：{sorted(accepted_ids - found_ids)}")

    for representation in case["representations"].values():
        for atom in representation["atoms"]:
            if atom["occupancy"] is None:
                atom["occupancy"] = 1.0

    case["occupancy_treatment"].update(
        {
            "s0_policy": "来源未报告占位率；经项目用户确认，本次确定结构按全部原子满占位（1.0）计算。",
            "dft_policy": "本次有序聚乙烯确定结构按满占位进入 S1/S2。",
            "status": "ready",
        }
    )
    case["chemistry"]["topology_validation_status"] = "valid"
    case["crystallography_preparation"]["status"] = "complete"
    case["crystallography_preparation"]["messages"].append(
        "项目用户确认满占位和 C2H4 head-tail 周期化学图。"
    )
    case["route_decision"].update(
        {
            "status": "ready_for_s0",
            "next_steps": [
                "冻结完整晶胞并建立 S0_reported",
                "复算 59 条 Fcalc，分别比较 Fobs 与文献 Fcalc",
                "S0 通过后建立 S1 固定实验晶胞优化输入",
            ],
        }
    )

    schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(case),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        for error in errors:
            print("/" + "/".join(str(part) for part in error.absolute_path), error.message)
        raise SystemExit(2)

    destination = Path(args.confirmed_case)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    review = {
        "record_type": "human_review_decision",
        "case_id": case["case_id"],
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "reviewer": args.reviewer,
        "source_prepared_case": str(source_path.resolve()),
        "decisions": [
            {
                "assumption_id": "unreported_occupancy_full",
                "decision": "accepted",
                "value": 1.0,
                "evidence": "用户在当前项目对话中明确同意。",
            },
            {
                "assumption_id": "project_registry_polyethylene_graph",
                "decision": "accepted",
                "value": "C2H4 head-tail periodic graph",
                "evidence": "用户在当前项目对话中明确同意，且周期近邻价态检查通过。",
            },
        ],
        "result": "ready_for_s0",
    }
    review_path = Path(args.review_record)
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"CASE_CONFIRMED_READY_FOR_S0: {destination}")


if __name__ == "__main__":
    main()
