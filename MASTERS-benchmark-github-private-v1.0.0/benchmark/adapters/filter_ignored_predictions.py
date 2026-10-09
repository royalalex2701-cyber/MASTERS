"""Apply the published two-zone ignore rule to native layout predictions.

Suppression criterion: intersection area / prediction bbox area >= 0.5.
The same fixed regions and criterion apply to every model. This is a benchmark
input adapter, not a modification to the official COCODet implementation.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


HERE = Path(__file__).resolve().parent
ZONES = HERE / "ignore_regions.json"
THRESHOLD = 0.5


def to_bbox(poly: list[float]) -> list[float]:
    if len(poly) != 8:
        raise ValueError(f"Expected 8 polygon coordinates, got {len(poly)}")
    return [min(poly[0::2]), min(poly[1::2]), max(poly[0::2]), max(poly[1::2])]


def covered_fraction(pred: list[float], ignore: list[float]) -> float:
    x0, y0, x1, y1 = pred
    ix0, iy0, ix1, iy1 = ignore
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        raise ValueError(f"Degenerate prediction bbox: {pred}")
    intersection = max(0.0, min(x1, ix1) - max(x0, ix0)) * max(0.0, min(y1, iy1) - max(y0, iy0))
    return intersection / area


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        raise ValueError("Refusing to overwrite source predictions")
    if args.output.exists() or args.audit.exists():
        raise FileExistsError("Output or audit exists; use a new versioned filename")
    zones_by_page = defaultdict(list)
    for zone in json.loads(ZONES.read_text(encoding="utf-8")):
        zones_by_page[zone["image_path"]].append(zone)
    predictions = json.loads(args.input.read_text(encoding="utf-8"))
    if not isinstance(predictions, list):
        raise ValueError("Native-format predictions must be a page list")
    kept_counts: Counter[str] = Counter()
    suppressed: list[dict] = []
    page_names: set[str] = set()
    for sample in predictions:
        page = sample["page_info"]["image_path"]
        if page in page_names:
            raise ValueError(f"Duplicate prediction page: {page}")
        page_names.add(page)
        kept = []
        for item in sample["layout_dets"]:
            pred_box = to_bbox(item["poly"])
            matches = [
                (covered_fraction(pred_box, zone["bbox"]), zone)
                for zone in zones_by_page.get(page, [])
            ]
            best = max(matches, key=lambda pair: pair[0]) if matches else None
            if best is not None and best[0] >= THRESHOLD:
                suppressed.append({
                    "image_path": page,
                    "prediction_anno_id": item.get("anno_id"),
                    "prediction_category_type": item["category_type"],
                    "ignore_anno_id": best[1]["anno_id"],
                    "covered_fraction": best[0],
                })
            else:
                kept.append(item)
                kept_counts[page] += 1
        sample["layout_dets"] = kept
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.audit.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(predictions, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    audit = {
        "rule": "intersection_area / prediction_bbox_area >= 0.5",
        "threshold": THRESHOLD,
        "ignore_region_count": sum(map(len, zones_by_page.values())),
        "prediction_page_count": len(predictions),
        "suppressed_count": len(suppressed),
        "kept_count": sum(kept_counts.values()),
        "suppressed": suppressed,
    }
    args.audit.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pages": len(predictions), "kept": audit["kept_count"], "suppressed": audit["suppressed_count"]}))


if __name__ == "__main__":
    main()
