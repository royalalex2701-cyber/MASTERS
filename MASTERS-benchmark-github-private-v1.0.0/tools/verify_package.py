"""Read-only byte/inventory and metadata verification. No model or metric execution."""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

EXEMPT = {'CHECKSUMS_SHA256.json', 'CHECKSUMS_SHA256.txt', 'validation/package_validation.json'}


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): p for p in root.rglob('*')
            if p.is_file() and not any(x in {'.git', '__pycache__'} for x in p.relative_to(root).parts)}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        for key, val in attrs:
            if key in ('href', 'src') and val:
                self.links.append(val)


def check_html(path, root):
    parser = Links()
    parser.feed(path.read_text('utf-8'))
    for link in parser.links:
        u = urlsplit(link)
        if u.scheme in ('http', 'https', 'mailto', 'data', 'javascript') or not u.path:
            continue
        if u.scheme or u.netloc:
            raise ValueError(f'Nonportable link: {path.relative_to(root)} / {link}')
        target = (path.parent / unquote(u.path)).resolve()
        if not target.is_relative_to(root) or not target.exists():
            raise ValueError(f'Broken/out-of-package link: {path.relative_to(root)} / {link}')
    return len(parser.links)


def verify(root):
    root = root.resolve()
    read = lambda n: json.loads((root/n).read_text('utf-8-sig'))
    checks = read('CHECKSUMS_SHA256.json')
    found = inventory(root)
    if set(found) - EXEMPT != set(checks):
        raise ValueError('Inventory mismatch: missing=' + str(sorted(set(checks)-set(found)))
                         + ', added=' + str(sorted(set(found)-set(checks)-EXEMPT)))
    for name, value in checks.items():
        p = found[name].resolve()
        if not p.is_relative_to(root) or sha(p) != value:
            raise ValueError('Hash mismatch (or LFS pointer not pulled): ' + name)
    lines = dict(line.split('  ', 1)[::-1] for line in (root/'CHECKSUMS_SHA256.txt').read_text('utf-8').splitlines())
    if lines != checks:
        raise ValueError('Text and JSON checksum lists differ')
    spec = importlib.util.spec_from_file_location('frozen_check', root/'benchmark/verify_frozen_release.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    frozen = mod.verify(root/'benchmark')
    rows = read('metadata/pages.json')
    papers = read('metadata/papers.json')
    selected = {x['selection_id']: x for x in read('benchmark/metadata/selected_pages_input_frozen_snapshot.json')}
    assert len(rows) == 182 and len(papers) == 93
    assert len({x['selection_id'] for x in rows}) == 182
    assert len({x['document_id'] for x in rows}) == 105
    assert {x['paper_id'] for x in rows} == {x['paper_id'] for x in papers}
    for r in rows:
        s = selected[r['selection_id']]
        for key in ('title', 'doi', 'year', 'polymer_family', 'journal', 'publisher', 'all_scene_labels'):
            assert r[key] == s[key], (r['selection_id'], key)
        for key, hash_key in [('image_path', 'png_sha256'), ('pdf_path', 'single_page_pdf_sha256')]:
            p = root/r[key]
            assert p.is_file() and sha(p) == r[hash_key], r['selection_id']
    stats = read('figures/coverage_figures_v1/statistics.json')
    for s in stats['scene_summary']:
        pos = [r for r in rows if r[s['scene']] == 1]
        assert len(pos) == s['positive_pages']
        assert len({r['paper_id'] for r in pos}) == s['positive_papers']
    package = read('PACKAGE_MANIFEST.json')
    n_links = sum(check_html(root/n, root) for n in package['portable_html'])
    largest = sorted(found.values(), key=lambda p:p.stat().st_size, reverse=True)
    return {'status': 'PASS', 'verification_scope': 'file integrity, inventories, portable HTML and metadata only',
            'official_metrics_or_oracle_executed': False, 'root_checksum_files_verified': len(checks),
            'total_delivered_files': len(found), 'total_bytes': sum(p.stat().st_size for p in found.values()),
            'frozen_release': frozen, 'pages': len(rows), 'papers': len(papers), 'portable_html_links_checked': n_links,
            'largest_file': {'path': largest[0].relative_to(root).as_posix(), 'bytes': largest[0].stat().st_size},
            'files_over_25_MiB': [p.relative_to(root).as_posix() for p in largest if p.stat().st_size > 25*1024**2],
            'files_over_100_MiB': [p.relative_to(root).as_posix() for p in largest if p.stat().st_size > 100*1024**2]}


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.root), ensure_ascii=False, indent=2))
    except Exception as e:
        print('FAIL: ' + str(e), file=sys.stderr)
        sys.exit(1)
