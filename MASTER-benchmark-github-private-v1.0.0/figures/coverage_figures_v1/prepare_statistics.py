"""Reproducible, read-only census of the frozen selected-page snapshot."""
from pathlib import Path
from collections import Counter, defaultdict
import json, math, hashlib

ROOT=Path(r'D:/ProgramFiles/Desktop/文献检索')
REL=ROOT/'交付文件/polycryst_pdf_benchmark_182_v1.0'
OUT=Path(__file__).resolve().parent
S=[f'S{i:02}' for i in range(1,19)]
def load(rel):return json.loads((REL/rel).read_text(encoding='utf-8-sig'))
rows=load('metadata/selected_pages_input_frozen_snapshot.json')
expected=load('provenance/selection_metrics_v1_1.json')
assets=load('metadata/page_assets.json')
assert len(rows)==182 and len({r['paper_id'] for r in rows})==93
assert {r['selection_id'] for r in rows}=={r['selection_id'] for r in assets}
assert len({r['page_id'] for r in rows})==182
aliases={'Journal of Macromolecular Science, Part B':'Journal of Macromolecular Science Part B'}
fields=['polymer_family','decade','journal','publisher','document_origin','role']
conflicts=[]
paper_map=defaultdict(list)
for r in rows:
    paper_map[r['paper_id']].append(r)
    r['journal_group']=aliases.get(r['journal'],r['journal'])
    assert set(r['all_scene_labels'].split(';'))=={s for s in S if r[s]==1}
    assert all(r[s] in (0,1) for s in S)
    assert r[r['primary_scene']]==1 and r['visual_review_status']=='accepted'
for pid, rr in paper_map.items():
    for f in ['year','polymer_family','journal_group','publisher']:
        vals=sorted({str(r.get(f)) for r in rr})
        if len(vals)!=1:conflicts.append({'paper_id':pid,'field':f,'values':vals})
assert not conflicts,conflicts

def diversity(counts):
    n=sum(counts.values());ps=[v/n for v in counts.values() if v]
    h=-sum(p*math.log(p) for p in ps)
    return {'n':n,'observed_groups':len(ps),'max_share':max(ps),
            'shannon_entropy_nats':h,'effective_groups_expH':math.exp(h),
            'normalized_entropy':h/math.log(len(ps)) if len(ps)>1 else 0.0}

scene=[]
for e in expected['scene_summary']:
    s=e['scene'];pos=[r for r in rows if r[s]==1];pri=[r for r in rows if r['primary_scene']==s]
    assert len(pos)==e['all_positive_pages'] and len(pri)==e['primary_pages']
    assert len({r['paper_id'] for r in pri})==e['independent_papers']
    scene.append({'scene':s,'name_zh':e['name'],'positive_pages':len(pos),
                  'positive_papers':len({r['paper_id'] for r in pos}),
                  'primary_pages':len(pri),'primary_papers':len({r['paper_id'] for r in pri}),
                  'positive_page_share':len(pos)/len(rows)})

distributions={}
for f in fields+['journal_group']:
    page=Counter(str(r.get(f) or 'Unrecorded') for r in rows)
    # Membership counts may overlap when a paper contributes multiple document roles/origins.
    paper={k:len({r['paper_id'] for r in rows if str(r.get(f) or 'Unrecorded')==k}) for k in page}
    exclusive=f not in ['document_origin','role']
    distributions[f]={'pages':dict(page),'paper_memberships':paper,'page_diversity':diversity(page),
                      'paper_diversity':diversity(paper) if exclusive else None,
                      'paper_memberships_exclusive':exclusive}

ordered=sorted(rows,key=lambda r:(r['primary_scene'],int(r['year']),r['paper_id'],r['selection_id']))
cross={}
for field in ['decade','document_origin']:
    cats=sorted({r[field] for r in rows}) if field=='decade' else ['scan','native','mixed','uncertain']
    groups={k:{r['paper_id'] for r in rows if r[field]==k} for k in cats}
    matrix=[[len({r['paper_id'] for r in rows if r[s]==1 and r[field]==k}) for k in cats] for s in S]
    den=[len(groups[k]) for k in cats]
    cross[field]={'categories':cats,'condition_papers':den,'positive_paper_counts':matrix,
                  'within_condition_registered_positive_share':[[v/d for v,d in zip(row,den)] for row in matrix]}

paper_pages=Counter(r['paper_id'] for r in rows)
family_one=[k for k,v in distributions['polymer_family']['paper_memberships'].items() if v==1]
sources=['metadata/selected_pages_input_frozen_snapshot.json','metadata/page_assets.json',
         'provenance/selection_metrics_v1_1.json','RELEASE_STATUS.json']
out={'release_id':load('RELEASE_STATUS.json')['release_id'],
     'source_files':[{'path':str(REL/f),'sha256':hashlib.sha256((REL/f).read_bytes()).hexdigest()} for f in sources],
     'counts':{'pages':182,'papers':93,'source_pdfs':len({r['document_id'] for r in rows}),
               'scenario_types':18,'covered_scenarios':sum(x['positive_pages']>0 for x in scene),
               'registered_positive_page_scene_pairs':sum(x['positive_pages'] for x in scene),
               'year_min':min(r['year'] for r in rows),'year_max':max(r['year'] for r in rows)},
     'scene_summary':scene,'distributions':distributions,'cross_coverage':cross,
     'paper_page_counts':dict(sorted(paper_pages.items())),
     'paper_concentration':diversity(paper_pages),'single_paper_family_labels':family_one,
     'journal_aliases':aliases,'missing_fields':{f:sum(not r.get(f) for r in rows) for f in fields},
     'metadata_conflicts':conflicts,
     'page_scene_matrix':[{'plot_row':i+1,**{k:r[k] for k in ['selection_id','page_id','paper_id','primary_scene','year','document_origin']},
                          'registered_positive':[r[s] for s in S]} for i,r in enumerate(ordered)],
     'interpretation':{'zero':'No registered positive evidence; not a verified negative.',
          'selection':'Purposeful scene-balanced page-level challenge set, not probability sampling.',
          'distributions':'Figure C uses pages (n=182), not proportions of future papers.',
          'paper_memberships':'Unique paper count within each bucket; role/origin memberships can overlap.',
          'cross_cells':'Unique papers per cell; color is count divided by selected papers in that condition.',
          'diversity':'Effective groups exp(-sum p ln p); each field computed separately; not a representativeness score.',
          'families':'Frozen dataset family labels, including a challenge-layer extension; not a universal polymer taxonomy.',
          'metadata_normalization':'One comma-only journal alias for analysis; original frozen files not edited.'}}
(OUT/'statistics.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'counts':out['counts'],'positive_papers':{x['scene']:x['positive_papers'] for x in scene},
                  'max_paper_pages':max(paper_pages.values()),'families_with_one_paper':family_one,
                  'journal_raw_groups':len(distributions['journal']['pages']),
                  'journal_normalized_groups':len(distributions['journal_group']['pages']),
                  'source_diversity':{f:distributions[f]['page_diversity'] for f in ['polymer_family','decade','journal_group','publisher']}},ensure_ascii=False))
