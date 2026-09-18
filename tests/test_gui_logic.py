from __future__ import annotations

import json
from pathlib import Path

from polycrystal_data.gui_logic import build_case_view_model, build_navigation_state, document_kind, import_standard_json, validate_case_input
from polycrystal_data.polymer_definition import polyethylene_template, register_polymer_definition


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "polycryst_case_input_v1.schema.json"
COMPARISON = ROOT / "output" / "标准数据模型_v1" / "tashiro_stage_comparison" / "S0_S1_S2a_S2b_comparison.json"
POLYMER_SCHEMA = ROOT / "schemas" / "masters_polymer_definition_v1.schema.json"


def test_document_kind_and_schema_validation() -> None:
    payload = json.loads(CASE.read_text(encoding="utf-8"))
    assert document_kind(payload) == "case_input"
    result = validate_case_input(payload, SCHEMA)
    assert result["valid"]
    assert result["errors"] == []


def test_literature_record_detection_from_case_source() -> None:
    payload = json.loads(CASE.read_text(encoding="utf-8"))
    source = Path(payload["source_record"]["path"])
    if source.exists():
        literature = json.loads(source.read_text(encoding="utf-8"))
        assert document_kind(literature) == "literature_record"


def test_gui_view_model_uses_real_route_and_stage_results() -> None:
    view = build_case_view_model(CASE, SCHEMA, comparison_path=COMPARISON)
    assert view["can_continue"]
    assert view["route_code"] == "known_asymmetric_unit"
    assert view["coordinate"]["scope"] == "asymmetric_unit"
    assert view["symmetry"]["source_symbol"] == "Pnam"
    assert [stage["stage"] for stage in view["stages"]] == ["S0", "S1", "S2a", "S2b"]
    assert [stage["label"] for stage in view["stages"]] == [
        "实验结构基线", "固定晶胞原子优化", "固定链周期晶胞优化", "零压晶胞优化",
    ]
    assert all(stage["status"].startswith("complete") for stage in view["stages"])
    assert view["stages"][3]["r1"] == 0.12347051104298373
    assert view["interpretation"]["recommended_experiment_anchored_DFT_structure"] == "S1"
    assert view["display"]["title"] == "正交晶系 · 聚乙烯"
    assert view["display"]["source_label"] == "Tashiro · 1997"
    navigation = build_navigation_state(view)
    assert navigation["current_page"] == "结果评估"
    assert navigation["pages"]["结构优化"]["status"] == "complete"
    assert navigation["pages"]["候选搜索"]["label"] == "本路线无需搜索"


def test_historical_s0_does_not_impersonate_local_workflow_artifact(tmp_path: Path) -> None:
    view = build_case_view_model(CASE, SCHEMA, comparison_path=COMPARISON, search_root=tmp_path)
    assert view["stages"][0]["status"].startswith("complete")
    assert view["workflow"]["s0_record"] is None
    s0_step = next(step for step in view["workflow"]["steps"] if step["code"] == "S0")
    assert s0_step["complete"] is False


def test_navigation_without_case_starts_at_data_import() -> None:
    navigation = build_navigation_state(None)
    assert navigation["current_page"] == "数据导入"
    assert navigation["pages"]["数据导入"]["status"] == "ready"


def test_display_identity_is_built_from_arbitrary_polymer_case(tmp_path: Path) -> None:
    payload = json.loads(CASE.read_text(encoding="utf-8"))
    payload["chemistry"]["name"] = "poly(ethylene oxide)"
    payload["representations"]["source"]["cell"]["crystal_system"] = "monoclinic"
    payload["source_record"]["record_id"] = "record_smith_2025_peo"
    generic_case = tmp_path / "generic_polymer_case.json"
    generic_case.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    view = build_case_view_model(generic_case, SCHEMA)
    assert view["display"]["title"] == "单斜晶系 · poly(ethylene oxide)"
    assert view["display"]["source_label"] == "Smith · 2025"


def test_wrong_json_type_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "wrong.json"
    path.write_text('{"hello": "world"}', encoding="utf-8")
    try:
        build_case_view_model(path, SCHEMA)
    except ValueError as exc:
        assert "case_input" in str(exc)
    else:
        raise AssertionError("wrong document type should be rejected")


def test_existing_case_import_is_non_destructive(tmp_path: Path) -> None:
    imported = import_standard_json(CASE, SCHEMA, tmp_path)
    assert imported["source_kind"] == "case_input"
    assert imported["created"] is False
    assert Path(imported["case_path"]) == CASE.resolve()


def test_literature_import_creates_then_reuses_hashed_case(tmp_path: Path) -> None:
    case_payload = json.loads(CASE.read_text(encoding="utf-8"))
    source = Path(case_payload["source_record"]["path"])
    if not source.exists():
        return
    first = import_standard_json(source, SCHEMA, tmp_path)
    second = import_standard_json(source, SCHEMA, tmp_path)
    assert first["source_kind"] == "literature_record"
    assert first["created"] is True
    assert second["created"] is False
    assert first["case_path"] == second["case_path"]


def test_non_pe_literature_uses_matching_registered_definition(tmp_path: Path) -> None:
    case_payload = json.loads(CASE.read_text(encoding="utf-8"))
    source = Path(case_payload["source_record"]["path"])
    if not source.exists():
        return
    literature = json.loads(source.read_text(encoding="utf-8"))
    entity = literature["source_report"]["polymer_entities"][0]
    entity["reported_names"][0]["value"] = "tutorial polymer"
    entity["reported_names"][0]["reported_text"] = "tutorial polymer"
    entity["reported_abbreviations"][0]["value"] = "TP"
    modified_source = tmp_path / "tutorial_literature.json"
    modified_source.write_text(json.dumps(literature, ensure_ascii=False), encoding="utf-8")

    definition = polyethylene_template()
    definition["definition_id"] = "tutorial_polymer_v1"
    definition["polymer_name"] = "tutorial polymer"
    definition["aliases"] = ["TP"]
    definition["repeat_graph"]["graph_id"] = "tutorial_repeat_graph"
    definition_source = tmp_path / "tutorial_definition.json"
    definition_source.write_text(json.dumps(definition, ensure_ascii=False), encoding="utf-8")
    registry = tmp_path / "registry"
    register_polymer_definition(definition_source, POLYMER_SCHEMA, registry)

    imported = import_standard_json(
        modified_source,
        SCHEMA,
        tmp_path / "imports",
        polymer_registry_root=registry,
        polymer_definition_schema=POLYMER_SCHEMA,
    )
    case = json.loads(Path(imported["case_path"]).read_text(encoding="utf-8"))
    assert case["chemistry"]["name"] == "tutorial polymer"
    assert case["chemistry"]["repeat_graph"]["graph_id"] == "tutorial_repeat_graph"
    assert case["chemistry"]["repeat_graph"]["origin"] == "project_registry"
    assert len(case["chemistry"]["repeat_graph"]["source_refs"]) == 2


def test_explicit_definition_name_mismatch_is_rejected(tmp_path: Path) -> None:
    case_payload = json.loads(CASE.read_text(encoding="utf-8"))
    source = Path(case_payload["source_record"]["path"])
    if not source.exists():
        return
    definition = polyethylene_template()
    definition["polymer_name"] = "polypropylene"
    definition["aliases"] = ["PP"]
    try:
        import_standard_json(
            source,
            SCHEMA,
            tmp_path,
            polymer_definition_schema=POLYMER_SCHEMA,
            polymer_definition=definition,
        )
    except ValueError as exc:
        assert "名称不匹配" in str(exc)
    else:
        raise AssertionError("mismatched explicit definition should be rejected")
