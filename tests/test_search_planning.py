from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.search_planning import build_search_plan, save_search_plan, validate_search_plan


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "masters_search_plan_v1.schema.json"


def test_known_coordinates_skip_normal_search() -> None:
    plan = build_search_plan(CASE)
    assert plan["status"] == "not_required"
    assert plan["route"]["search_class"] == "skip"
    assert plan["algorithm"]["code"] == "none"
    assert plan["search_space"]["variables"] == []
    assert validate_search_plan(plan, SCHEMA) == []


def test_blind_benchmark_is_separate_and_hides_coordinates() -> None:
    plan = build_search_plan(CASE, mode="blind_benchmark", maximum_candidates=240, random_seed=17)
    assert plan["status"] == "configured"
    assert plan["route"]["search_class"] == "blind_benchmark"
    assert plan["search_space"]["coordinate_policy"] == "hidden_for_blind_benchmark"
    assert plan["algorithm"]["code"] == "evolutionary"
    assert plan["selection_policy"]["fixed_weight_score"] is False
    assert validate_search_plan(plan, SCHEMA) == []


def test_global_route_builds_polymer_specific_search_space(tmp_path: Path) -> None:
    payload = json.loads(CASE.read_text(encoding="utf-8"))
    payload["case_id"] = "case_without_coordinates"
    payload["route_decision"]["route"] = "global_search"
    payload["route_decision"]["global_search_required"] = True
    source = tmp_path / "global_case.json"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    plan = build_search_plan(source)
    assert plan["route"]["search_class"] == "global_search"
    assert plan["search_space"]["coordinate_policy"] == "build_from_repeat_unit"
    assert "chain_rotation" in plan["search_space"]["variables"]
    assert plan["constraints"]["polymer_connectivity"] == "hard_constraint_from_repeat_graph"
    assert plan["algorithm"]["code"] == "evolutionary"


def test_search_plan_save_is_content_addressed(tmp_path: Path) -> None:
    plan = build_search_plan(CASE, mode="blind_benchmark", random_seed=19)
    first = save_search_plan(plan, tmp_path, SCHEMA)
    rebuilt_same_configuration = build_search_plan(CASE, mode="blind_benchmark", random_seed=19)
    second = save_search_plan(rebuilt_same_configuration, tmp_path, SCHEMA)
    assert first["created"] is True
    assert second["created"] is False
    assert first["path"] == second["path"]
