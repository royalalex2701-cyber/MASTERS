"""Read-only input/loader checks. No matching, metric, or Oracle execution."""
import ast
import copy
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def extract_class(path, name, methods, namespace):
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    nodes = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    assert {n.name for n in nodes} == set(methods)
    module = ast.Module(body=[ast.ClassDef(name=name, bases=[], keywords=[], body=nodes, decorator_list=[])], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, str(path), 'exec'), namespace)
    return namespace[name]()


def main():
    sys.dont_write_bytecode = True
    original = ROOT/'annotations/reviewed_original.json'
    pages = read(ROOT/'annotations/end2end_scoring.json')
    raw = read(original)
    layout = read(ROOT/'annotations/layout_scoring.json')
    control = read(ROOT/'annotations/layout_literal_control.json')
    assert sha(original) == 'a13aa6200bfc7a857ab7ac66a0fb776b59d6972f99f4ec81fc8306f99879ff63'
    assert raw == control
    changes = read(ROOT/'metadata/FORMULA_REPRESENTATION_CHANGES.json')
    assert len(changes) == 2
    restore = copy.deepcopy(pages)
    for change in changes:
        page = next(p for p in restore if p['page_info']['image_path'] == change['image_path'])
        block = next(b for b in page['layout_dets'] if b['anno_id'] == change['anno_id'])
        assert block['latex'] == change['after']
        block['latex'] = change['before']
    assert restore == raw, 'Unexpected change beyond the two authorized LaTeX representations'
    filtered = copy.deepcopy(pages)
    for p in filtered:
        p['layout_dets'] = [b for b in p['layout_dets'] if not b['ignore']]
    assert filtered == layout
    assets = read(ROOT/'metadata/page_assets.json')
    assert len(assets) == len(pages) == len(layout) == 182
    assetmap = {x['image_path']: x for x in assets}
    assert len(assetmap) == 182
    checks = 0
    for page in pages:
        info = page['page_info']; m = assetmap[info['image_path']]
        assert not Path(info['image_path']).is_absolute() and '..' not in Path(info['image_path']).parts
        for relative, expected in [(m['image_path'], m['png_sha256']), (m['pdf_path'], m['single_page_pdf_sha256'])]:
            assert sha(ROOT/relative) == expected
            checks += 1
        with Image.open(ROOT/m['image_path']) as image:
            assert image.size == (info['width'], info['height']) == (m['width'], m['height'])
            assert image.mode == 'RGB'
        assert info['page_no'] == m['page_no'] == int(m['source_pdf_page']) - 1
        ids = {b['anno_id']: b for b in page['layout_dets']}
        assert len(ids) == len(page['layout_dets'])
        for rel in page['extra']['relation']:
            a = ids[rel['source_anno_id']]; b = ids[rel['target_anno_id']]
            assert rel['relation_type'] == 'truncated' and a['order'] < b['order']
    lock = read(ROOT/'provenance/CODE_PATH_LOCK.json')
    for entry in lock['used'].values():
        assert sha(ROOT/entry['path']) == entry['sha256'], entry['path']
    end = ROOT/'vendor/end2end'
    detector = ROOT/'vendor/layout'
    loader = extract_class(end/'src/dataset/end2end_dataset.py', 'End2EndDataset',
                           ['get_page_elements', 'get_page_elements_list'], {'defaultdict': defaultdict})
    loaded = [loader.get_page_elements(copy.deepcopy(p)) for p in pages]
    dp = end/'src/core/preprocess/data_preprocess.py'
    tree = ast.parse(dp.read_text(encoding='utf-8'))
    nodes = [n for n in tree.body if isinstance(n,(ast.FunctionDef, ast.Assign, ast.AnnAssign, ast.Import))
             or isinstance(n,ast.ImportFrom) and not str(n.module).startswith('src.')]
    module = ast.Module(body=nodes,type_ignores=[]); ast.fix_missing_locations(module)
    ns = {}; exec(compile(module,str(dp),'exec'),ns)
    formula_count = table_count = 0
    for page in pages:
        for block in page['layout_dets']:
            if block['category_type'] == 'equation_isolated':
                assert ns['normalized_formula'](block['latex']).strip()
                formula_count += 1
            elif block['category_type'] == 'table':
                assert ns['normalized_table'](block['html'], 'html').strip()
                table_count += 1
    op = detector/'utils/ocr_utils.py'
    fn = next(n for n in ast.parse(op.read_text(encoding='utf-8')).body
              if isinstance(n,ast.FunctionDef) and n.name == 'poly2bbox')
    module = ast.Module(body=[fn],type_ignores=[]); ast.fix_missing_locations(module)
    boxns = {}; exec(compile(module,str(op),'exec'),boxns)
    dl = extract_class(detector/'dataset/detection_dataset.py', 'DetectionDataset',
                       ['get_omni_annos', 'reform_gt'], {'np': np, 'poly2bbox': boxns['poly2bbox']})
    categories = read(ROOT/'metadata/layout_categories.json')
    levels = categories['eval_cat']; classes = sum(levels.values(),[])
    mapping = categories['gt_cat_mapping']; literal = read(ROOT/'metadata/layout_literal_categories.json')['gt_cat_mapping']
    primary = dl.reform_gt(layout, classes, levels, mapping)
    literal_rows = dl.reform_gt(control, classes, levels, literal)
    assert sum(len(p['labels']) for p in primary) == 2387
    assert sum(len(p['labels']) for p in literal_rows) == 2318
    assert len(read(ROOT/'adapters/ignore_regions.json')) == 84
    assert sum(b['category_type'] == 'reference' for p in layout for b in p['layout_dets']) == 153
    for path in list((ROOT/'adapters').glob('*.py')) + list((ROOT/'tests').glob('*.py')):
        ast.parse(path.read_text(encoding='utf-8'))
    manifest = ROOT/'CHECKSUMS_SHA256.json'
    if manifest.exists():
        for name, expected in read(manifest).items():
            assert sha(ROOT/name) == expected, 'Package file changed: ' + name
    report = {'status': 'STATIC_INPUT_AND_LOADERS_PASS', 'pages': 182, 'asset_hashes_checked': checks,
              'source_reviewed_json_preserved': True, 'authorized_latex_changes_only': 2,
              'boxes_categories_order_relations_preserved': True, 'formulas_normalized': formula_count,
              'tables_normalized': table_count, 'official_end2end_loaded_pages': len(loaded),
              'layout_primary_boxes': 2387, 'layout_literal_control_boxes': 2318,
              'ignored_boxes_removed_from_layout': 84, 'reference_boxes_kept_as_text': 153,
              'annotation_snapshot_frozen': (ROOT/'FREEZE_MANIFEST.json').exists(),
              'not_run': ['model inference', 'prediction matching', 'Edit_dist', 'TEDS', 'CDM', 'COCODet', 'Oracle'],
              'full_scoring_runtime_verified': False}
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
