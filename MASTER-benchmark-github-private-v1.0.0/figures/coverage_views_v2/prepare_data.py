"""Read-only CSV/JSON census, provenance and comparable-population controls."""
from pathlib import Path
from collections import Counter, defaultdict
import csv, json, hashlib

ROOT=Path(r'D:/ProgramFiles/Desktop/文献检索')
REL=ROOT/'交付文件/polycryst_pdf_benchmark_182_v1.0'
OUT=Path(__file__).resolve().parent
CEN=ROOT/'outputs/pdf_parser_benchmark_v1/expanded_benchmark_v3/scenario_census_v1'
S=[f'S{i:02}' for i in range(1,19)]
def js(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def cv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
paths=[REL/'metadata/selected_pages_input_frozen_snapshot.json', REL/'metadata/page_assets.json',
       ROOT/'output/pdf/coverage_figures_v1/statistics.json',CEN/'page_scenario_matrix_final.csv',CEN/'scenario_summary_final.json']
hashes=[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths]
rows=js(paths[0]); assets=js(paths[1]); previous=js(paths[2]); pool=cv(paths[3])
assert len(rows)==182 and len(pool)==986
assets={r['selection_id']:r for r in assets}
for r in rows:
    r['journal_group']=previous['journal_aliases'].get(r['journal'],r['journal'])
    rp=Path(assets[r['selection_id']]['png_relpath'])
    candidates=[REL/rp,REL/'input'/rp,REL/'images'/rp.name]
    found=[p for p in candidates if p.exists()]
    assert found, (r['selection_id'],str(rp))
    r['png_path']=str(found[0])
pool_map={r['page_id']:r for r in pool}
common=[r for r in rows if r['page_id'] in pool_map]
extra=[r for r in rows if r['page_id'] not in pool_map]
assert len({r['paper_id'] for r in common})==90
patterns=defaultdict(list)
for r in rows:patterns[tuple(int(r[s]) for s in S)].append(r['selection_id'])
combos=[{'bits':list(b),'pages':len(ids),'selection_ids':ids} for b,ids in sorted(patterns.items(),key=lambda x:(-len(x[1]),x[0]))]
cluster_input=sorted(rows,key=lambda r:r['selection_id'])
primary_links=[]
for a,b in [('decade','publisher'),('publisher','journal_group'),('journal_group','primary_scene')]:
    counts=Counter((r[a],r[b]) for r in rows)
    assert sum(counts.values())==182
    primary_links.append({'source_field':a,'target_field':b,'links':[{'source':x,'target':y,'pages':n} for (x,y),n in sorted(counts.items())]})
scene_comp=[]; diffs=[]
for s in S:
    cand=sum(int(r[s]) for r in pool)
    same=sum(int(pool_map[r['page_id']][s]) for r in common)
    refined=sum(int(r[s]) for r in common)
    scene_comp.append({'scene':s,'pool_positive':cand,'selected_same_census_positive':same,
                       'selected_refined_positive':refined,'pool_denominator':986,'selected_denominator':len(common)})
    for r in common:
        if int(r[s])!=int(pool_map[r['page_id']][s]):
            diffs.append({'selection_id':r['selection_id'],'scene':s,'census':int(pool_map[r['page_id']][s]),'frozen':int(r[s])})
comparison={}
for f in ['decade','document_origin','role']:
    def value(r):return str(int(r['year'])//10*10)+'s' if f=='decade' else r[f]
    cp=Counter(value(r) for r in pool)
    sp=Counter(value(pool_map[r['page_id']]) for r in common)
    comparison[f]={'pool':dict(cp),'selected_same_census':dict(sp)}
hierarchy=[]
for pub in sorted({r['publisher'] for r in rows}):
    rr=[r for r in rows if r['publisher']==pub]
    journals=[]
    for j in sorted({r['journal_group'] for r in rr}):
        jr=[r for r in rr if r['journal_group']==j]
        papers=[{'paper_id':p,'pages':sum(r['paper_id']==p for r in jr)} for p in sorted({r['paper_id'] for r in jr})]
        journals.append({'journal':j,'pages':len(jr),'papers':papers})
    hierarchy.append({'publisher':pub,'pages':len(rr),'paper_count':len({r['paper_id'] for r in rr}),'journals':journals})
out={'release_id':previous['release_id'],'source_hashes':hashes,'rows':cluster_input,'scenes':previous['scene_summary'],
     'counts':{'pages':182,'papers':93,'pool_pages':986,'pool_papers':90,'comparable_selected_pages':len(common),
               'additional_pages':len(extra),'additional_papers':len({r['paper_id'] for r in extra}),'exact_patterns':len(combos)},
     'alluvial_links':primary_links,'combinations':combos,'scene_comparison':scene_comp,'metadata_comparison':comparison,
     'label_changes_common_pages':diffs,'extra_selection_ids':[r['selection_id'] for r in extra],'hierarchy':hierarchy,
     'notes':{'zero':'No registered positive; not a verified absence.',
              'alluvial':'One assigned primary scenario per page; 182 pages per transition. Not causal and not all overlapping scenarios.',
              'upset':'Exact registered 18-bit pattern; omitted bits are not verified absences.',
              'comparison':'986-page original pool versus common selected pages using the SAME original census labels. Refined selected labels are separately shown.',
              'clustering':'Average-linkage hierarchical clustering of Jaccard distances between binary scene-label profiles; not an image-embedding visual cluster.',
              'atlas':'Deterministic illustrative examples selected by distinct papers and maximum label diversity; not an unbiased sample or an exhaustive atlas.',
              'treemap':'Area proportional to selected pages; publisher/journal/paper hierarchy. Each paper should have one frozen publisher and journal.'}}
(OUT/'coverage_data.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'counts':out['counts'],'census_to_refined_label_changes':len(diffs),'extra_pages':out['extra_selection_ids']},ensure_ascii=False))
