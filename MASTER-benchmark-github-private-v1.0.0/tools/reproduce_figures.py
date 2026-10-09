"""Re-run archived coverage plotting sources outside the package, with portable paths."""
import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--group', choices=['all', 'coverage', 'views', 'radar'], default='all')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    out = args.output.resolve()
    if out == repo or out.is_relative_to(repo) or repo.is_relative_to(out):
        parser.error('Output must be outside, and must not contain, this package')
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        parser.error('Output must not exist or must be an empty directory')
    from matplotlib import font_manager
    for font in ('arial.ttf', 'arialbd.ttf', 'msyh.ttc', 'msyhbd.ttc'):
        path = Path('C:/Windows/Fonts')/font
        if path.is_file():
            font_manager.fontManager.addfont(str(path))
    available = {f.name for f in font_manager.fontManager.ttflist}
    zh = next((s for s in ('Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans CJK JP',
                          'Source Han Sans SC', 'SimHei', 'WenQuanYi Zen Hei', 'PingFang SC') if s in available), None)
    if not zh:
        parser.error('Install a CJK font (e.g. Noto Sans CJK); refusing to render missing Chinese glyphs')
    en = 'Arial' if 'Arial' in available else 'DejaVu Sans'
    base = out/'output/pdf'
    groups = ('coverage_figures_v1', 'coverage_views_v2', 'coverage_radar_projection_v1')
    for group in groups:
        folder = base/group
        folder.mkdir(parents=True, exist_ok=True)
        for src in (repo/'figures'/group).iterdir():
            if src.suffix == '.py' or src.name in ('statistics.json', 'coverage_data.json'):
                shutil.copy2(src, folder/src.name)
    # Asset/source paths are rewritten only in generated copies. Frozen input is read-only.
    asset = {x['selection_id']: x for x in json.loads((repo/'metadata/pages.json').read_text('utf-8'))}
    def rebase(value):
        if not isinstance(value, str):
            return value
        v = value.replace('\\', '/')
        marker = '/polycryst_pdf_benchmark_182_v1.0/'
        if marker in v:
            return str(repo/'benchmark'/v.split(marker,1)[1])
        if '/output/pdf/' in v:
            return str(base/v.split('/output/pdf/',1)[1])
        if '/scenario_census_v1/' in v:
            return str(repo/'sources/candidate_pool'/v.split('/scenario_census_v1/',1)[1])
        return value
    def transform(obj):
        if isinstance(obj, list):
            return [transform(x) for x in obj]
        if isinstance(obj, dict):
            d = {k:transform(v) for k,v in obj.items()}
            if 'selection_id' in d and 'png_path' in d:
                d['png_path'] = str(repo/asset[d['selection_id']]['image_path'])
            if 'path' in d and 'sha256' in d and Path(d['path']).is_file():
                d['sha256'] = hashlib.sha256(Path(d['path']).read_bytes()).hexdigest()
            return d
        return rebase(obj)
    for group, name in [('coverage_figures_v1','statistics.json'), ('coverage_views_v2','coverage_data.json')]:
        path = base/group/name
        data = transform(json.loads(path.read_text('utf-8')))
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    patched = []
    for path in base.rglob('*.py'):
        source = path.read_text('utf-8-sig')
        source = re.sub(r'^ROOT=Path\(r[^\n]+\)$', lambda m: 'ROOT=Path('+repr(str(out))+')', source, flags=re.M)
        source = source.replace("REL=ROOT/'交付文件/polycryst_pdf_benchmark_182_v1.0'", 'REL=Path('+repr(str(repo/'benchmark'))+')')
        source = source.replace("CEN=ROOT/'outputs/pdf_parser_benchmark_v1/expanded_benchmark_v3/scenario_census_v1'", 'CEN=Path('+repr(str(repo/'sources/candidate_pool'))+')')
        source = re.sub(r"^font_manager\.fontManager\.addfont\([^\n]+\)\n", '', source, flags=re.M)
        source = source.replace("'Microsoft YaHei'", repr(zh)).replace("'Arial'", repr(en))
        path.write_text(source,encoding='utf-8')
        patched.append({'source': str((repo/'figures'/path.parent.name/path.name).relative_to(repo)),
                        'generated_copy': str(path.relative_to(out)), 'changes': 'environment paths and installed font names only'})
    def run(group, script):
        print('Rendering: '+group+'/'+script, flush=True)
        runpy.run_path(str(base/group/script), run_name='__main__')
    if args.group in ('all','coverage'):
        run('coverage_figures_v1','prepare_statistics.py')
        run('coverage_figures_v1','draw_figures.py')
    if args.group in ('all','views'):
        run('coverage_views_v2','prepare_data.py')
        run('coverage_views_v2','draw_views.py')
    if args.group in ('all','radar'):
        run('coverage_radar_projection_v1','draw_radar_projection.py')
    (out/'REPRODUCTION_RUN.json').write_text(json.dumps({'status':'COMPLETED','group':args.group,
        'package_input':str(repo),'fonts':{'zh':zh,'en':en},'patched_copies':patched,
        'frozen_inputs_changed':False,'byte_identical_plot_files_promised':False},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Completed: '+str(out),flush=True)


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    main()
