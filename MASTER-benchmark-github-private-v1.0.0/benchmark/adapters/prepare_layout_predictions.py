"""Validate native predictions against canvas metadata, then filter ignore zones.

Requires all pages, including explicitly empty results. No reading-order/text
correction is performed. Coordinates must already use the frozen PNG canvas.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
from filter_ignored_predictions import covered_fraction, to_bbox, THRESHOLD

ROOT = Path(__file__).resolve().parents[1]


def prepare(predictions, manifest, categories, zones, allow_missing_scores=False):
    if not isinstance(predictions, list):
        raise ValueError('Expected native page-array JSON')
    pages = {m['image_path']: m for m in manifest}
    aliases = {}
    for name in pages:
        aliases[Path(name).name] = name
        aliases[Path(name).stem.split('__')[0]] = name
    out = copy.deepcopy(predictions)
    seen = set()
    suppressed, renames, score_defaults = [], [], []
    mapping = categories['gt_cat_mapping']
    allowed = sum(categories['eval_cat'].values(), [])
    for sample in out:
        info = sample['page_info']
        old = info['image_path']
        name = old if old in pages else aliases.get(old)
        if name not in pages or name in seen:
            raise ValueError('Unknown/duplicate page key: ' + old)
        seen.add(name)
        m = pages[name]
        if name != old:
            renames.append({'before': old, 'after': name})
        info['image_path'] = name
        for field in ['width', 'height', 'page_no']:
            if field in info and info[field] != m[field]:
                raise ValueError(f'Canvas/page mismatch: {name}/{field}; explicit tool adapter required')
            info[field] = m[field]
        kept = []
        for index, item in enumerate(sample['layout_dets']):
            cat = item['category_type']
            if mapping.get(cat, cat) not in allowed:
                raise ValueError(f'Unmapped class: {name}/{cat}; do not silently discard detections')
            poly = item['poly']
            if len(poly) != 8 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in poly):
                raise ValueError('Expected eight finite canvas coordinates')
            if min(poly[::2]) < 0 or max(poly[::2]) > m['width'] or min(poly[1::2]) < 0 or max(poly[1::2]) > m['height']:
                raise ValueError('Prediction outside canvas: ' + name)
            bbox = to_bbox(poly)
            if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                raise ValueError('Degenerate box: ' + name)
            if 'score' not in item:
                if not allow_missing_scores:
                    raise ValueError('Missing confidence; declare --allow-missing-scores explicitly if model has none')
                item['score'] = 1.0
                score_defaults.append({'image_path': name, 'block_index': index})
            score = item['score']
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 < score <= 1:
                raise ValueError('Confidence must satisfy 0 < score <= 1; official loader misreads zero as one')
            matches = [(covered_fraction(bbox, z['bbox']), z) for z in zones if z['image_path'] == name]
            best = max(matches, key=lambda x: x[0]) if matches else None
            if best and best[0] >= THRESHOLD:
                suppressed.append({'image_path': name, 'block_index': index,
                                   'prediction_anno_id': item.get('anno_id'),
                                   'ignore_anno_id': best[1]['anno_id'], 'covered_fraction': best[0]})
            else:
                kept.append(item)
        sample['layout_dets'] = kept
    if seen != set(pages):
        raise ValueError(f'Missing {len(set(pages) - seen)} pages; explicitly represent failed/empty pages')
    order = {m['image_path']: i for i, m in enumerate(manifest)}
    out.sort(key=lambda x: order[x['page_info']['image_path']])
    return out, {'rule': 'max(single-zone intersection / prediction bbox area) >= 0.5',
                 'threshold': THRESHOLD, 'page_count': len(out), 'ignore_region_count': len(zones),
                 'suppressed_count': len(suppressed), 'suppressed': suppressed,
                 'page_key_changes': renames, 'explicit_missing_confidence_defaults': score_defaults,
                 'ground_truth_text_or_detection_boxes_used_to_repair_predictions': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--audit', type=Path, required=True)
    p.add_argument('--allow-missing-scores', action='store_true')
    a = p.parse_args()
    if len({a.input.resolve(), a.output.resolve(), a.audit.resolve()}) != 3 or a.output.exists() or a.audit.exists():
        raise ValueError('Use distinct new paths; raw predictions must not be overwritten')
    read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
    out, audit = prepare(read(a.input), read(ROOT/'metadata/page_assets.json'),
                         read(ROOT/'metadata/layout_categories.json'), read(ROOT/'adapters/ignore_regions.json'),
                         a.allow_missing_scores)
    audit['raw_prediction_sha256'] = hashlib.sha256(a.input.read_bytes()).hexdigest()
    for target in [a.output, a.audit]:
        target.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    a.audit.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: audit[k] for k in ['page_count', 'ignore_region_count', 'suppressed_count']}))


if __name__ == '__main__':
    main()
