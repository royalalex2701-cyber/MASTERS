#!/usr/bin/env python3
"""Build the standalone PolyCryst schema from the modular source schemas."""

from __future__ import annotations

import copy
import json
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parents[1]
SCHEMA_DIR = PROJECT_DIR / "schema"
DIST_DIR = PROJECT_DIR / "dist"
ROOT_ID = "urn:polycryst:schema:literature-record:1.0.0"
OUTPUT_PATH = DIST_DIR / "polycryst-literature-record-1.0.0.schema.json"


def load_modules() -> tuple[dict[str, dict], dict[str, str]]:
    modules: dict[str, dict] = {}
    ids: dict[str, str] = {}
    for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        key = path.name.removesuffix(".schema.json")
        modules[key] = data
        schema_id = data.get("$id")
        if not schema_id:
            raise ValueError(f"Schema has no $id: {path}")
        if schema_id in ids:
            raise ValueError(f"Duplicate schema $id: {schema_id}")
        ids[schema_id] = key
    return modules, ids


def local_pointer(module_key: str, fragment: str) -> str:
    if not fragment:
        return f"#/$defs/modules/{module_key}"
    if not fragment.startswith("/"):
        raise ValueError(f"Unsupported non-pointer fragment: #{fragment}")
    return f"#/$defs/modules/{module_key}{fragment}"


def rewrite_refs(node, current_key: str, id_to_key: dict[str, str], embedded: bool):
    if isinstance(node, list):
        return [rewrite_refs(value, current_key, id_to_key, embedded) for value in node]
    if not isinstance(node, dict):
        return node

    result = {}
    for key, value in node.items():
        if embedded and key in {"$schema", "$id"}:
            continue
        if key == "$ref" and isinstance(value, str):
            if value.startswith("#"):
                if embedded:
                    result[key] = local_pointer(current_key, value[1:])
                else:
                    result[key] = value
                continue
            base, marker, fragment = value.partition("#")
            if base in id_to_key:
                target_key = id_to_key[base]
                if target_key == "record":
                    result[key] = f"#{fragment}" if marker else "#"
                else:
                    result[key] = local_pointer(target_key, fragment if marker else "")
                continue
        result[key] = rewrite_refs(value, current_key, id_to_key, embedded)
    return result


def find_external_polycryst_refs(node, path: str = "$") -> list[str]:
    found: list[str] = []
    if isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(find_external_polycryst_refs(value, f"{path}[{index}]"))
    elif isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str) and value.startswith("urn:polycryst:schema:"):
                found.append(f"{path}.$ref={value}")
            else:
                found.extend(find_external_polycryst_refs(value, f"{path}.{key}"))
    return found


def main() -> None:
    modules, id_to_key = load_modules()
    if ROOT_ID not in id_to_key:
        raise ValueError(f"Root schema not found: {ROOT_ID}")
    root_key = id_to_key[ROOT_ID]

    bundled = rewrite_refs(copy.deepcopy(modules[root_key]), root_key, id_to_key, embedded=False)
    bundled.setdefault("$defs", {})["modules"] = {}
    for module_key, schema in modules.items():
        if module_key == root_key:
            continue
        bundled["$defs"]["modules"][module_key] = rewrite_refs(
            copy.deepcopy(schema), module_key, id_to_key, embedded=True
        )
    bundled["x-bundled-from"] = [
        modules[key]["$id"] for key in sorted(modules) if key != root_key
    ]

    unresolved = find_external_polycryst_refs(bundled)
    if unresolved:
        raise ValueError("Unresolved PolyCryst references:\n" + "\n".join(unresolved))

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(bundled, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
