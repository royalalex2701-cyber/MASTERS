"""Representation-only adapter; never consults ground-truth text or page IDs."""
import argparse
import copy
import json
import re
from pathlib import Path


def normalize_formula(value):
    s = value.strip()
    if s.startswith(r'\[') and s.endswith(r'\]'):
        s = s[2:-2].strip()
    elif s.startswith('$$') and s.endswith('$$'):
        s = s[2:-2].strip()
    m = re.fullmatch(r'\$([^$\n]+)\$\s*:\s*([A-Za-z][A-Za-z -]*)\s*\n\s*\$([^$]+)\$', s)
    if not m:
        return value
    condition, label, expression = m.groups()
    return (r'\[\begin{aligned}&' + condition.strip() + r':\ \text{' + label.strip()
            + r'}\\&' + expression.strip() + r'\end{aligned}\]')


def normalize_native(pages):
    out = copy.deepcopy(pages)
    changes = []
    for page in out:
        for block in page['layout_dets']:
            if block['category_type'] != 'equation_isolated' or 'latex' not in block:
                continue
            before = block['latex']
            after = normalize_formula(before)
            if before != after:
                block['latex'] = after
                changes.append({'image_path': page['page_info']['image_path'],
                                'anno_id': block.get('anno_id'), 'before': before, 'after': after})
    return out, changes


def normalize_markdown(value):
    # Only explicit display-math regions; no rewriting ordinary prose or tables.
    changes = []
    def replace(match):
        before = match.group(0)
        after = normalize_formula(before)
        if after != before:
            changes.append({'start': match.start(), 'before': before, 'after': after})
        return after
    out = re.sub(r'(?<!\\)\\\[[\s\S]*?\\\]|(?<!\$)\$\$[\s\S]*?\$\$(?!\$)', replace, value)
    return out, changes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--audit', type=Path, required=True)
    p.add_argument('--format', choices=['native-json', 'markdown'], required=True)
    a = p.parse_args()
    targets = [a.input.resolve(), a.output.resolve(), a.audit.resolve()]
    if len(set(targets)) != 3 or a.output.exists() or a.audit.exists():
        raise ValueError('Use distinct new output/audit paths; never overwrite raw predictions')
    raw = a.input.read_text(encoding='utf-8-sig')
    if a.format == 'native-json':
        out, changes = normalize_native(json.loads(raw))
        content = json.dumps(out, ensure_ascii=False, indent=2) + '\n'
    else:
        content, changes = normalize_markdown(raw)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.audit.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(content, encoding='utf-8')
    a.audit.write_text(json.dumps({'rule': 'compound condition + expression -> aligned display',
                                  'ground_truth_consulted': False, 'changes': changes},
                                 ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'changed_formulas': len(changes)}))


if __name__ == '__main__':
    main()
