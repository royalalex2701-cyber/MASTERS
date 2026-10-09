"""Verify frozen bytes and inventories, using only the Python standard library.

Read-only: does not run OCR, matching, metrics or Oracle self-evaluation.
"""
import argparse
import hashlib
import json
from pathlib import Path


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verify(root):
    root = root.resolve()
    read = lambda name: json.loads((root/name).read_text(encoding='utf-8-sig'))
    manifest = read('FREEZE_MANIFEST.json')
    checksums = read('CHECKSUMS_SHA256.json')
    exempt = {'CHECKSUMS_SHA256.json', 'CHECKSUMS_SHA256.txt'}
    found = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    expected = set(checksums) | exempt
    if found != expected:
        raise ValueError(f'Inventory changed: missing={sorted(expected-found)}, added={sorted(found-expected)}')
    for name, value in checksums.items():
        path = (root/name).resolve()
        if not path.is_relative_to(root) or digest(path) != value:
            raise ValueError('SHA-256/path verification failed: ' + name)
    text_checksums = {}
    for line in (root/'CHECKSUMS_SHA256.txt').read_text(encoding='utf-8').splitlines():
        value, name = line.split('  ', 1)
        text_checksums[name] = value
    if text_checksums != checksums:
        raise ValueError('Text and JSON checksum lists differ')
    for item in manifest['files']:
        path = root/item['path']
        if checksums[item['path']] != item['sha256'] or path.stat().st_size != item['bytes']:
            raise ValueError('Manifest file inventory mismatch: ' + item['path'])
    if {x['path'] for x in manifest['files']} != set(checksums)-{'FREEZE_MANIFEST.json'}:
        raise ValueError('Manifest and checksum inventories differ')
    pages = read('metadata/page_assets.json')
    raw = read('annotations/reviewed_original.json')
    scoring = read('annotations/end2end_scoring.json')
    layout = read('annotations/layout_scoring.json')
    assert len(pages) == len(raw) == len(scoring) == len(layout) == 182
    assert len({m['selection_id'] for m in pages}) == 182
    assert len({m['paper_id'] for m in pages}) == 93
    assert len({m['document_id'] for m in pages}) == 105
    expected_images = {m['image_path'] for m in pages}
    for data in [raw, scoring, layout]:
        assert {p['page_info']['image_path'] for p in data} == expected_images
    for m in pages:
        for name, value in [(m['image_path'], m['png_sha256']), (m['pdf_path'], m['single_page_pdf_sha256'])]:
            assert checksums[name] == value
    assert sum(len(p['layout_dets']) for p in raw) == 2471
    assert sum(len(p['layout_dets']) for p in layout) == 2387
    assert len(read('adapters/ignore_regions.json')) == 84
    assert len(read('metadata/FORMULA_REPRESENTATION_CHANGES.json')) == 2
    assert digest(root/'annotations/reviewed_original.json') == manifest['annotation_source_sha256']
    assert manifest['status'] == 'FROZEN_DATA_RELEASE_NOT_SCORING_CERTIFICATION'
    assert not manifest['validation_state']['formal_metrics_run']
    return {'status': 'PASS', 'release_id': manifest['release_id'], 'files_verified': len(checksums),
            'total_files': len(found), 'pdfs': 182, 'pngs': 182, 'pages': 182,
            'data_snapshot_frozen': True, 'official_metrics_or_oracle_executed': False,
            'verification_scope': 'byte integrity, fixed inventory and annotation/page correspondence only'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    print(json.dumps(verify(args.root), ensure_ascii=False))


if __name__ == '__main__':
    main()
