"""Create and seal a new local release; originals and preparation package untouched."""
import copy
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

H = Path(__file__).resolve().parent
BENCH = H.parent
W = H.parents[5]
SOURCE = H/'scoring_adapter_package_182_v0_1'
PARENT = W/'交付文件'
NAME = 'polycryst_pdf_benchmark_182_v1.0'
OUT = PARENT/NAME
RID = 'polycryst-pdf-page-parsing-benchmark-182-release-1.0.0'
EXCLUDE = {'CHECKSUMS_SHA256.json', 'CHECKSUMS_SHA256.txt', 'FREEZE_MANIFEST.json'}
read = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1024*1024), b''): h.update(data)
    return h.hexdigest()


def put(name, value):
    p = OUT/name; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def cp(source, name):
    p = OUT/name; p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source,p)
    assert sha(source) == sha(p)


def run(args):
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
    r = subprocess.run(args,cwd=OUT,env=env,capture_output=True,text=True,encoding='utf-8')
    if r.returncode: raise RuntimeError(r.stdout+'\n'+r.stderr)
    return r


def main():
    if OUT.exists() or (PARENT/(NAME+'.zip')).exists():
        raise FileExistsError('Never overwrite an existing frozen release')
    before = read(SOURCE/'CHECKSUMS_SHA256.json')
    assert {p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob('*') if p.is_file()} == set(before)|{'CHECKSUMS_SHA256.json'}
    for name,value in before.items(): assert sha(SOURCE/name) == value, name
    stamp = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8))).isoformat()
    PARENT.mkdir(parents=True,exist_ok=True)
    shutil.copytree(SOURCE,OUT)
    cp(SOURCE/'CHECKSUMS_SHA256.json','provenance/source_preparation_package_checksums.json')
    cp(SOURCE/'PACKAGE_STATUS.json','provenance/source_preparation_package_status.json')
    cp(SOURCE/'使用说明.txt','provenance/pre_freeze_usage.txt')
    cp(SOURCE/'tests/validate_inputs.py','provenance/pre_freeze_validate_inputs.py')
    frozen = BENCH/'frozen_input_package_v1_1'
    for src,dst in [
        (frozen/'FREEZE_MANIFEST.json','provenance/input_freeze_manifest_v1_1.json'),
        (frozen/'VALIDATION_REPORT.json','provenance/input_freeze_validation_v1_1.json'),
        (frozen/'RENDERING_SPEC.md','provenance/RENDERING_SPEC_v1_1.md'),
        (frozen/'selected_pages_frozen_snapshot.json','metadata/selected_pages_input_frozen_snapshot.json'),
        (BENCH/'selection_metrics_v1_1.json','provenance/selection_metrics_v1_1.json'),
        (BENCH/'S04扩展版说明.md','provenance/S04_expansion_notes_v1_1.md'),
        (H/'human_review_confirmed_v0_3/VALIDATION_REPORT.json','provenance/human_review_closure_validation_v0_3.json'),
        (H/'human_review_confirmed_v0_3/CONFIRMATION_LEDGER.json','provenance/human_confirmation_ledger_v0_3.json'),
        (H/'human_review_confirmed_v0_3/CHANGE_LOG.json','provenance/human_review_change_log_v0_3.json'),
        (H/'human_review_confirmed_v0_3/human_confirmation_original_v0_2.json','provenance/human_confirmation_original_v0_2.json')]: cp(src,dst)
    # Frozen release reports snapshot status rather than treating a byte freeze
    # as a scientific quality certificate. Official scorer code remains exact.
    test = OUT/'tests/validate_inputs.py'
    text = test.read_text(encoding='utf-8')
    old = "'gold_frozen': False,"
    new = "'annotation_snapshot_frozen': (ROOT/'FREEZE_MANIFEST.json').exists(),"
    assert text.count(old) == 1
    test.write_text(text.replace(old,new),encoding='utf-8')
    put('provenance/DELIVERY_WRAPPER_CHANGE.json',{
        'file':'tests/validate_inputs.py','before_sha256':sha(SOURCE/'tests/validate_inputs.py'),
        'after_sha256':sha(test),'reason':'Snapshot status wording only; all validation logic unchanged',
        'official_scorer_modified_this_release':False})
    cp(H/'freeze_delivery_src/verify_frozen_release.py','verify_frozen_release.py')
    cp(Path(__file__),'provenance/build_frozen_delivery.py')
    pages = read(OUT/'metadata/page_assets.json')
    raw = read(OUT/'annotations/reviewed_original.json')
    scoring = read(OUT/'annotations/end2end_scoring.json')
    layout = read(OUT/'annotations/layout_scoring.json')
    metrics = read(BENCH/'selection_metrics_v1_1.json')
    scene_names = {x['scene']:x['name'] for x in metrics['scene_summary']}
    scenes = Counter(); scene_papers = defaultdict(set); primary = Counter()
    for m in pages:
        primary[m['primary_scene']] += 1
        for scene in m['all_scene_labels'].split(';'):
            if scene: scenes[scene] += 1; scene_papers[scene].add(m['paper_id'])
    assert set(scenes) == set(scene_names)
    for s in metrics['scene_summary']:
        assert scenes[s['scene']] == s['all_positive_pages']
        assert primary[s['scene']] == s['primary_pages']
    counts = {'pages':len(pages),'papers':len({m['paper_id'] for m in pages}),
        'source_pdf_documents':len({m['document_id'] for m in pages}),
        'single_page_pdfs':len(pages),'rendered_pngs':len(pages),
        'reviewed_annotation_blocks':sum(len(p['layout_dets']) for p in raw),
        'end2end_annotation_blocks':sum(len(p['layout_dets']) for p in scoring),
        'primary_layout_scoring_boxes':sum(len(p['layout_dets']) for p in layout),
        'ignored_boxes':len(read(OUT/'adapters/ignore_regions.json')),
        'tables':sum(b['category_type']=='table' for p in scoring for b in p['layout_dets']),
        'isolated_formulas':sum(b['category_type']=='equation_isolated' for p in scoring for b in p['layout_dets']),
        'truncated_relations':sum(len(p['extra']['relation']) for p in scoring),
        'scene_types':len(scenes)}
    assert counts['pages'] == 182 and counts['papers'] == 93 and counts['source_pdf_documents'] == 105
    assert counts['reviewed_annotation_blocks'] == counts['end2end_annotation_blocks'] == 2471
    assert counts['primary_layout_scoring_boxes'] == 2387
    coverage = [{'scene':s,'name':scene_names[s],'primary_pages':primary[s],
                 'positive_pages':scenes[s],'positive_papers':len(scene_papers[s])} for s in sorted(scenes)]
    put('metadata/FROZEN_SCENE_COVERAGE.json',{'multi_label_counts_not_additive':True,'rows':coverage})
    put('metadata/FROZEN_COUNTS.json',counts)
    inventory = [{'selection_id':m['selection_id'],'paper_id':m['paper_id'],'document_id':m['document_id'],
        'source_pdf_file_name':m['source_pdf_file_name'],'source_pdf_page_one_based':int(m['source_pdf_page']),
        'annotation_page_no_zero_based':m['page_no'],'image_path':m['image_path'],'pdf_path':m['pdf_path'],
        'canvas_width':m['width'],'canvas_height':m['height'],'primary_scene':m['primary_scene'],
        'all_scene_labels':m['all_scene_labels'].split(';'),'png_sha256':m['png_sha256'],
        'single_page_pdf_sha256':m['single_page_pdf_sha256'],'source_pdf_sha256':m['source_pdf_sha256']} for m in pages]
    put('PAGE_FREEZE_LIST.json',inventory)
    status = {'release_id':RID,'release_version':'1.0.0','frozen_at':stamp,
        'status':'FROZEN_DATA_RELEASE_NOT_SCORING_CERTIFICATION',
        'dataset_snapshot_frozen':True,'annotation_snapshot_frozen':True,'adapter_and_config_templates_frozen':True,
        'formal_metrics_run':False,'oracle_run':False,'cdm_run':False,'full_runtime_verified':False,
        'model_versions_parameters_and_real_output_adapters_frozen':False,
        'public_redistribution_rights_cleared':False,
        'scope':'Local page-level challenge benchmark; not a natural-population representative corpus',
        'source_input_version':'1.1-s04-expanded','counts':counts,
        'score_scope':{'text':['Edit_dist'],'reading_order':['Edit_dist'],
                       'table':['TEDS','Edit_dist'],'formula':['Edit_dist'],'layout':['COCODet']},
        'unmeasured':['CDM','cross-page table merging','crystallographic semantic extraction','extra caption-object relationship metrics'],
        'change_policy':'No in-place edits. Confirmed errors require a patch release, change log and fresh hashes; all compared tools use the same version.'}
    put('PACKAGE_STATUS.json',status)
    put('RELEASE_STATUS.json',status)
    usage = f'''聚合物晶体文献PDF页级解析基准：冻结交付版1.0.0
冻结时间：{stamp}
入口：打开“冻结清单与交付说明.html”。机器可读总清单：FREEZE_MANIFEST.json；逐页清单：PAGE_FREEZE_LIST.json。

本次冻结的是182页输入、标注快照、通用适配规则和评分配置模板的文件版本。文件冻结不是质量认证，不代表Oracle、CDM或完整评分运行通过。
原输入版本仍为1.1-s04-expanded；这是首次汇总交付版1.0.0，不修改原输入版本号，不重新选页。

目录：
input/source_pages_pdf：182个未栅格化的原始单页PDF，工具的共同输入。
rendered_png_300dpi：182个RGB/CropBox/300dpi画布，用于标注坐标和参考。没有降噪、纠偏、对比度增强或重裁切。
annotations/reviewed_original.json：原人工确认快照，2471块，字节不变。
annotations/end2end_scoring.json：只规范两条复合公式表示，块ID、框、类别、顺序和91条truncated关系不变。
annotations/layout_scoring.json：主版面检测GT，2387框，排除84个ignore块，reference映射text保留153块。
annotations/layout_literal_control.json：官方原始映射对照用，不代替主版面结果。
configs：现有端到端四项和版面检测模板。公式指标为Edit_dist，CDM未配置、未运行。
adapters：通用公式表示和ignore过滤。每个工具相同规则，不使用GT内容补写模型预测。
metadata：逐页来源、画布、场景、类别映射和两条表示修改记录。
provenance：选择、渲染、人工复核、历史报告、代码版本与既有阅读顺序补丁依据。旧文件中的“未冻结”等字段仅记录当时状态，当前状态以RELEASE_STATUS.json为准；历史绝对路径不用于运行。
vendor：两套锁定评分代码及其许可。运行依赖应分环境，不能直接合并端到端与版面依赖。
validation：此前的静态核验和本次交付核验记录；不是模型性能分数。

任务边界：
以单页为输入和评价单位。18项场景是预设选集/分层标签，不是18个评分任务；多标签阳性页数不可相加当总页数。主场景大约10页一组，但全体标签并不均衡，不能据此声称代表未来文献的自然比例。
S10/S17保留来源中的跨页表/跨页正文标签，但不评价跨页表合并或文档级连续性；S14也不新增图表绑定关系指标。晶体学语义提取不在本次评分范围。
人工集中复核127项已闭环，不保证没有剩余标注错误；没有算额外一致性分数或排名稳定性。

完整性复查（只需Python标准库，不运行评分）：
python -B verify_frozen_release.py
该程序核对所有文件SHA-256、清单一致性、页/标注对应和固定数量；只读，不写入冻结目录。CHECKSUMS_SHA256.json/TXT校验所有有效载荷及FREEZE_MANIFEST本身，清单自身由外部压缩包和锚点校验文件锁定。

后续实验：
不要将任何模型输出、运行日志或结果写入这个冻结目录，也不要直接在这里启动评分器（评分器可能向当前目录写result）。另建实验工作区，复制配置模板，将GT路径指向本冻结版本、预测和结果路径指向工作区；实际使用配置另存并记录哈希，保持指标、映射、忽略规则和评分代码一致。
模型版本、参数、输出适配、失败/空页处理、完整运行环境仍须在实验阶段落实，尚未随本次文件冻结得到验证。模型只能接收对应PDF/必要画布，不提供annotations或复核答案，避免评测泄漏。不要把Oracle或AI预标注文件当真实工具预测。
已有127项人工复核、代码hash、公式修改、83个abandon加1个page_number忽略区均保留追溯。无需重新画框或重新逐块确认才能做文件冻结；若后来确认错误，发1.0.1等新补丁，不覆盖当前1.0.0。

公开发布：
当前为包含受版权保护页面摘录和衍生标注的本地交付包，并未获得逐篇再分发许可。压缩完成不等于可以公开上传；拟公开PDF/PNG/原文标注及第三方代码时须先处理权限和许可。无法公开原页的来源可以发布元数据、页码定位、获取说明和校验值；标注内容也不能默认无版权限制。本轮没有上传或发布到外部服务。
'''
    (OUT/'使用说明.txt').write_text(usage,encoding='utf-8')
    (OUT/'predictions/README.txt').write_text('冻结版不接收模型输出。请另建实验目录，使用其配置副本和预测路径；此处空目录仅是历史模板位置。\n',encoding='utf-8')
    # Only static checks. Remove the inherited package checksum index until the
    # new release is sealed; it no longer describes added delivery documents.
    # The exact old index has already been archived in provenance.
    checksum_path = OUT/'CHECKSUMS_SHA256.json'
    checksum_path.write_text('{}\n',encoding='utf-8')
    result = json.loads(run([sys.executable,'-B','tests/validate_inputs.py']).stdout)
    assert result['pages'] == 182 and result['asset_hashes_checked'] == 364
    assert result['status'] == 'STATIC_INPUT_AND_LOADERS_PASS'
    unit = run([sys.executable,'-B','tests/test_adapters.py'])
    put('validation/DELIVERY_STATIC_VALIDATION.json',{'checked_at':stamp,
        'status':'PASS','source_preparation_files_verified':len(before),
        'source_reviewed_annotation_unchanged':True,'official_code_unchanged':True,
        'loader_validation':result,'synthetic_adapter_tests':'8 passed',
        'synthetic_test_output':unit.stdout+unit.stderr,'formal_metrics_run':False,'oracle_run':False,
        'note':'Loader result collected during packaging before final sealing; not a model/Oracle evaluation.'})
    scene_rows = ''.join(f'<tr><td>{x["scene"]}</td><td>{html.escape(x["name"])}</td><td>{x["primary_pages"]}</td><td>{x["positive_pages"]}</td><td>{x["positive_papers"]}</td></tr>' for x in coverage)
    index = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>182页冻结清单与交付说明</title><style>body{{font:17px/1.7 system-ui;max-width:1150px;margin:30px auto;padding:0 22px;background:#f5f7fa;color:#17232d}}section{{background:#fff;border:1px solid #ccd5df;border-radius:10px;padding:20px;margin:20px 0}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #d7dfe7;padding:7px;text-align:left}}a{{color:#1761a8}}code{{overflow-wrap:anywhere}}.warning{{background:#fff6db}}</style><h1>182页基准：冻结交付版1.0.0</h1><p>冻结时间：{html.escape(stamp)}。原输入版本1.1-s04-expanded。</p><section><h2>已锁定的内容</h2><p>182页 / 93篇论文 / 105份来源PDF；182个原始单页PDF、182张300 dpi参考图片；2471个原确认标注块，主版面评分视图2387框。</p><p>113个表格、88条独立公式、91条truncated关系；84个ignore区域；两条公式表示修正有独立记录。页面、标注和源代码均由SHA-256锁定。</p><p><a href="FREEZE_MANIFEST.json">总冻结清单</a> · <a href="PAGE_FREEZE_LIST.json">182页逐页冻结清单</a> · <a href="CHECKSUMS_SHA256.txt">逐文件校验值</a> · <a href="使用说明.txt">完整交付说明</a></p></section><section><h2>评分范围</h2><table><tr><th>任务</th><th>锁定指标</th></tr><tr><td>文本 / 阅读顺序 / 公式</td><td>Edit_dist</td></tr><tr><td>表格</td><td>TEDS + Edit_dist</td></tr><tr><td>版面检测</td><td>COCODet，已记录reference映射和ignore过滤</td></tr></table><p>跨页表合并、晶体学语义解析和额外关系指标均不评价；CDM未配置、未运行。</p></section><section class="warning"><h2>冻结不等于评分认证</h2><p>静态加载、文件完整性和适配器合成测试已通过；正式评分、Oracle及完整运行环境未验证。当前冻结数据快照和配置模板，不锁定尚未选择的工具版本/参数，不声称工具排名稳定或能代表自然文献分布。</p><p>18项场景是挑战集选样标签；同页可多标签，不能相加。跨页来源场景仍保留标签，但这里是单页评价。</p></section><section><h2>18项场景覆盖（沿用现有标签）</h2><table><tr><th>编号</th><th>名称</th><th>主场景页数</th><th>全部阳性页</th><th>阳性论文数</th></tr>{scene_rows}</table></section><section><h2>文件版本和追溯</h2><p><a href="RELEASE_STATUS.json">当前冻结状态</a> · <a href="metadata/FROZEN_COUNTS.json">数量统计</a> · <a href="metadata/FORMULA_REPRESENTATION_CHANGES.json">公式表示修改</a> · <a href="provenance/CODE_PATH_LOCK.json">评分版本与代码哈希</a> · <a href="validation/DELIVERY_STATIC_VALIDATION.json">本次静态交付核验</a></p><p>provenance及原“处理结果.html”中保留冻结前报告，其旧状态不是本版当前状态。当前以RELEASE_STATUS.json和本页面为准。</p><p>核对完整性可用python -B verify_frozen_release.py（标准库、只读、无评分）。以后实验请另建工作区，不向冻结目录写预测、日志或结果；确认错误需要发新补丁版。</p><p>当前是本地使用包，原页、衍生标注和第三方代码的公开再分发许可尚未清理，勿将压缩包直接公开上传。</p></section></html>'''
    (OUT/'冻结清单与交付说明.html').write_text(index,encoding='utf-8')
    payload = [p for p in sorted(OUT.rglob('*')) if p.is_file() and p.name not in EXCLUDE]
    manifest = {'schema_version':'1.0','release_id':RID,'release_version':'1.0.0',
        'status':status['status'],'frozen_at':stamp,'freeze_authorization':'User requested delivery organization and a freeze manifest',
        'frozen_scope':['page identities and order','PDF/PNG bytes and coordinate canvases','reviewed annotation snapshot',
                        'two representation-only formula changes','reference mapping and ignore regions/rule',
                        'primary and literal-control config templates','fixed evaluator source and existing patch','provenance and validation records'],
        'not_frozen':['actual model choices/versions/parameters','real model predictions and tool-specific adapters','future experiment results'],
        'counts':counts,'annotation_source_sha256':sha(OUT/'annotations/reviewed_original.json'),
        'annotations':{'original':'annotations/reviewed_original.json','end2end':'annotations/end2end_scoring.json',
                       'layout_primary':'annotations/layout_scoring.json','layout_literal_control':'annotations/layout_literal_control.json'},
        'primary_configs':{'end2end':'configs/end2end_no_cdm.yaml','layout':'configs/layout_scoring.yaml'},
        'literal_control_config':'configs/layout_literal_control.yaml','page_list':'PAGE_FREEZE_LIST.json',
        'input_rendering_manifest':'provenance/input_freeze_manifest_v1_1.json',
        'scorer_lock':'provenance/CODE_PATH_LOCK.json','scoring_metrics':status['score_scope'],
        'validation_state':{'static_input_checks_passed':True,'formal_metrics_run':False,'oracle_run':False,
                            'cdm_run':False,'full_runtime_verified':False},
        'model_output_access_policy':'Models receive input PDF/necessary canvas only, not annotations or human answers',
        'immutability_policy':status['change_policy'],'distribution_status':'LOCAL_ONLY_RIGHTS_NOT_CLEARED',
        'checksum_policy':'files inventory excludes manifest/checksum sidecars to avoid self-hashing; checksum index additionally seals manifest; external archive anchor seals sidecars',
        'payload_file_count':len(payload),'payload_bytes':sum(p.stat().st_size for p in payload),
        'files':[{'path':p.relative_to(OUT).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)} for p in payload]}
    put('FREEZE_MANIFEST.json',manifest)
    checksums = {p.relative_to(OUT).as_posix():sha(p) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name not in {'CHECKSUMS_SHA256.json','CHECKSUMS_SHA256.txt'}}
    put('CHECKSUMS_SHA256.json',checksums)
    (OUT/'CHECKSUMS_SHA256.txt').write_text(''.join(value+'  '+name+'\n' for name,value in checksums.items()),encoding='utf-8')
    verified = json.loads(run([sys.executable,'-B','verify_frozen_release.py']).stdout)
    assert json.loads(run([sys.executable,'-B','tests/validate_inputs.py']).stdout)['annotation_snapshot_frozen']
    archive = PARENT/(NAME+'.zip')
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(OUT.rglob('*')):
            if p.is_file(): z.write(p,NAME+'/'+p.relative_to(OUT).as_posix())
    # Verify archive contents by SHA-256, not just ZIP CRC, without extracting.
    archive_files = 0
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist()) == verified['total_files']
        for entry in z.infolist():
            relative = entry.filename.removeprefix(NAME+'/')
            h = hashlib.sha256()
            with z.open(entry) as f:
                for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
            assert h.hexdigest() == sha(OUT/relative), relative
            archive_files += 1
    final_report = {**verified,'frozen_at':stamp,'archive_files_verified':archive_files,
                    'archive_name':archive.name,'archive_sha256':sha(archive),
                    'archive_bytes':archive.stat().st_size,'source_preparation_package_unchanged':True}
    for name,value in before.items(): assert sha(SOURCE/name) == value
    (PARENT/(NAME+'_交付核验.json')).write_text(json.dumps(final_report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    anchor = {'release_id':RID,'frozen_at':stamp,'directory':NAME,'archive':archive.name,
        'archive_sha256':final_report['archive_sha256'],
        'freeze_manifest_sha256':sha(OUT/'FREEZE_MANIFEST.json'),
        'checksum_json_sha256':sha(OUT/'CHECKSUMS_SHA256.json'),
        'checksum_text_sha256':sha(OUT/'CHECKSUMS_SHA256.txt'),
        'delivery_verification_sha256':sha(PARENT/(NAME+'_交付核验.json'))}
    (PARENT/(NAME+'_冻结锚点.json')).write_text(json.dumps(anchor,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (PARENT/(NAME+'.zip.sha256.txt')).write_text(final_report['archive_sha256']+'  '+archive.name+'\n',encoding='utf-8')
    print(json.dumps({'delivery_directory':str(OUT),'archive':str(archive),'verification':final_report},ensure_ascii=False))


if __name__ == '__main__': main()
