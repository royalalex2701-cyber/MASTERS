"""MASTERS 中可版本化的聚合物重复单元定义。"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, deque
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


def _load(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        value = json.loads(source.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"重复单元 JSON 格式错误（第 {exc.lineno} 行）：{exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError("重复单元定义的顶层必须是 JSON 对象。")
    return value


def validate_polymer_definition(payload: dict[str, Any], schema_path: str | Path) -> dict[str, Any]:
    """同时检查 JSON 结构和化学图的交叉引用。"""

    schema = _load(schema_path)
    errors = []
    validator = Draft202012Validator(schema)
    for error in sorted(validator.iter_errors(payload), key=lambda item: list(item.absolute_path)):
        location = "/" + "/".join(str(part) for part in error.absolute_path)
        errors.append(f"{location}：{error.message}")
    graph = payload.get("repeat_graph") or {}
    atoms = graph.get("atoms") or []
    bonds = graph.get("bonds") or []
    ports = graph.get("connection_ports") or []
    atom_ids = [str(item.get("atom_id", "")) for item in atoms]
    if len(atom_ids) != len(set(atom_ids)):
        errors.append("/repeat_graph/atoms：atom_id 必须唯一")
    atom_set = set(atom_ids)
    bond_ids = [str(item.get("bond_id", "")) for item in bonds]
    if len(bond_ids) != len(set(bond_ids)):
        errors.append("/repeat_graph/bonds：bond_id 必须唯一")
    for bond in bonds:
        for key in ("atom_1", "atom_2"):
            if bond.get(key) not in atom_set:
                errors.append(f"/repeat_graph/bonds/{bond.get('bond_id', '?')}：{key} 引用了不存在的原子")
    port_ids = [str(item.get("port_id", "")) for item in ports]
    if len(port_ids) != len(set(port_ids)):
        errors.append("/repeat_graph/connection_ports：port_id 必须唯一")
    port_set = set(port_ids)
    port_by_id = {str(item.get("port_id", "")): item for item in ports}
    for port in ports:
        if port.get("atom_id") not in atom_set:
            errors.append(f"/repeat_graph/connection_ports/{port.get('port_id', '?')}：连接原子不存在")
        if port.get("connects_to_port") not in port_set:
            errors.append(f"/repeat_graph/connection_ports/{port.get('port_id', '?')}：目标端口不存在")
            continue
        partner = port_by_id[str(port["connects_to_port"])]
        if partner.get("connects_to_port") != port.get("port_id"):
            errors.append(f"/repeat_graph/connection_ports/{port.get('port_id', '?')}：连接端口不是互相配对")
        if partner.get("bond_order") != port.get("bond_order"):
            errors.append(f"/repeat_graph/connection_ports/{port.get('port_id', '?')}：成对端口的键级不一致")
        vector = port.get("cell_translation_working")
        partner_vector = partner.get("cell_translation_working")
        if isinstance(vector, list) and isinstance(partner_vector, list) and len(vector) == len(partner_vector) == 3:
            if any(int(left) + int(right) != 0 for left, right in zip(vector, partner_vector)):
                errors.append(f"/repeat_graph/connection_ports/{port.get('port_id', '?')}：成对端口的晶胞平移不是互为相反数")

    # 重复单元内部应为一个连通的化学图；跨晶胞连接由 connection_ports 单独表达。
    if atom_set:
        adjacency = {atom_id: set() for atom_id in atom_set}
        for bond in bonds:
            left, right = bond.get("atom_1"), bond.get("atom_2")
            if left in atom_set and right in atom_set:
                adjacency[left].add(right)
                adjacency[right].add(left)
        seen = set()
        queue = deque([atom_ids[0]])
        while queue:
            current = queue.popleft()
            if current in seen:
                continue
            seen.add(current)
            queue.extend(adjacency[current] - seen)
        if seen != atom_set:
            errors.append("/repeat_graph：重复单元内部化学图不连通，请检查漏键或多余片段")

    counts = Counter(str(atom.get("element", "?")) for atom in atoms)
    formula = str(graph.get("formula", ""))
    tokens = re.findall(r"([A-Z][a-z]?)([0-9]*)", formula)
    if tokens and "".join(element + number for element, number in tokens) == formula:
        formula_counts = Counter({element: int(number or 1) for element, number in tokens})
        if formula_counts != counts:
            errors.append(f"/repeat_graph/formula：分子式 {formula} 与原子表 {dict(counts)} 不一致")
    element_summary = " ".join(f"{element}:{count}" for element, count in sorted(counts.items()))
    warnings = []
    if graph.get("review_status") != "human_verified":
        warnings.append("该定义尚未标记为 human_verified，进入计算前仍需人工核对。")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "polymer_name": payload.get("polymer_name", "—"),
            "formula": graph.get("formula", "—"),
            "atom_count": len(atoms),
            "bond_count": len(bonds),
            "port_count": len(ports),
            "elements": element_summary or "—",
        },
    }


def register_polymer_definition(
    source_path: str | Path,
    schema_path: str | Path,
    registry_root: str | Path,
) -> dict[str, Any]:
    """验证后按内容哈希不可覆盖地登记一个重复单元定义。"""

    source = Path(source_path).resolve(strict=True)
    payload = _load(source)
    report = validate_polymer_definition(payload, schema_path)
    if not report["valid"]:
        raise ValueError("重复单元定义未通过检查：\n" + "\n".join(report["errors"][:8]))
    digest = hashlib.sha256(source.read_bytes()).hexdigest().upper()
    definition_id = str(payload["definition_id"])
    safe_id = "".join(char if char.isalnum() or char in "-_" else "_" for char in definition_id)
    destination = Path(registry_root).resolve() / safe_id / f"definition_{digest[:12]}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = not destination.exists()
    if created:
        destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(destination), "sha256": digest, "created": created, "payload": payload, "report": report}


def normalize_polymer_name(value: str) -> str:
    """将名称转成仅用于精确别名匹配的稳定形式。"""

    return re.sub(r"[^0-9a-z]+", "", value.casefold())


def polymer_definition_names(payload: dict[str, Any]) -> set[str]:
    names = [str(payload.get("polymer_name", "")), *(str(item) for item in payload.get("aliases", []))]
    return {normalized for item in names if (normalized := normalize_polymer_name(item))}


def definition_matches_names(payload: dict[str, Any], reported_names: list[str]) -> bool:
    reported = {normalized for item in reported_names if (normalized := normalize_polymer_name(item))}
    return bool(reported & polymer_definition_names(payload))


def find_registered_polymer_definition(
    reported_names: list[str],
    registry_root: str | Path,
    schema_path: str | Path,
) -> dict[str, Any] | None:
    """按文献名称/缩写查找唯一的、验证通过的登记定义。"""

    root = Path(registry_root)
    if not root.exists():
        return None
    matches: list[dict[str, Any]] = []
    for path in sorted(root.rglob("definition_*.json")):
        try:
            payload = _load(path)
            report = validate_polymer_definition(payload, schema_path)
        except (OSError, ValueError):
            continue
        if report["valid"] and definition_matches_names(payload, reported_names):
            matches.append({"path": str(path.resolve()), "payload": payload, "report": report})
    if not matches:
        return None
    definition_ids = {str(item["payload"].get("definition_id")) for item in matches}
    if len(matches) > 1:
        details = "、".join(sorted(definition_ids))
        raise ValueError(f"重复单元定义库中有多个匹配版本（{details}）；请在‘分子定义’页显式导入本次使用的定义。")
    return matches[0]


def polyethylene_template() -> dict[str, Any]:
    """给初学者提供一个可直接编辑的完整示例。"""

    atoms = [
        {"atom_id": "C1", "element": "C", "formal_charge": 0},
        {"atom_id": "C2", "element": "C", "formal_charge": 0},
        {"atom_id": "H11", "element": "H", "formal_charge": 0},
        {"atom_id": "H12", "element": "H", "formal_charge": 0},
        {"atom_id": "H21", "element": "H", "formal_charge": 0},
        {"atom_id": "H22", "element": "H", "formal_charge": 0}
    ]
    bonds = [
        {"bond_id": "b_C1_C2", "atom_1": "C1", "atom_2": "C2", "order": 1.0, "aromatic": False},
        {"bond_id": "b_C1_H11", "atom_1": "C1", "atom_2": "H11", "order": 1.0, "aromatic": False},
        {"bond_id": "b_C1_H12", "atom_1": "C1", "atom_2": "H12", "order": 1.0, "aromatic": False},
        {"bond_id": "b_C2_H21", "atom_1": "C2", "atom_2": "H21", "order": 1.0, "aromatic": False},
        {"bond_id": "b_C2_H22", "atom_1": "C2", "atom_2": "H22", "order": 1.0, "aromatic": False}
    ]
    return {
        "schema_id": "urn:masters:schema:polymer-definition:1.0.0",
        "schema_version": "1.0.0",
        "definition_id": "polyethylene_C2H4_v1",
        "polymer_name": "polyethylene",
        "aliases": ["PE", "polythene"],
        "sequence_rule": "linear head-to-tail homopolymer",
        "regioregularity": "not_applicable_for_symmetric_repeat",
        "tacticity": "not_applicable_for_unsubstituted_polyethylene",
        "target_conformation": "planar zigzag",
        "repeat_graph": {
            "graph_id": "repeat_graph_polyethylene_C2H4",
            "formula": "C2H4",
            "atoms": atoms,
            "bonds": bonds,
            "connection_ports": [
                {"port_id": "head", "atom_id": "C1", "connects_to_port": "tail", "bond_order": 1.0, "cell_translation_working": [0, 0, -1]},
                {"port_id": "tail", "atom_id": "C2", "connects_to_port": "head", "bond_order": 1.0, "cell_translation_working": [0, 0, 1]}
            ],
            "net_charge": 0,
            "origin": "project_registry",
            "review_status": "human_verified"
        },
        "source": {"kind": "project_example", "citation": "", "note": "MASTERS 聚乙烯示例；换用其他聚合物时必须逐项修改并核对。"}
    }


def write_polyethylene_template(destination: str | Path) -> Path:
    path = Path(destination).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(polyethylene_template(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
