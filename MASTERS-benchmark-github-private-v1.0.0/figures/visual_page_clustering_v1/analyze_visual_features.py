"""Deterministic, handcrafted raster-layout clustering; no OCR, gold labels or learned embeddings."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import math
import sys
import numpy as np
from PIL import Image, ImageOps, __version__ as pillow_version

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
if (ROOT/'tmp/selection_dependencies').is_dir():
    sys.path.append(str(ROOT/'tmp/selection_dependencies'))
import scipy
from scipy import ndimage
from scipy.cluster.hierarchy import linkage,fcluster,leaves_list
from scipy.spatial.distance import pdist,squareform
import os
REPO=Path(os.environ.get('MASTERS_BENCHMARK_ROOT', str(ROOT))).resolve()
ROWS=json.loads((REPO/'metadata/pages.json').read_text('utf-8'))
ROWS=sorted(ROWS,key=lambda r:r['selection_id'])
assert len(ROWS)==182

PARAMS={'canvas_width':384,'canvas_height':528,'foreground_local_sigma':4.0,
        'foreground_local_contrast':0.04,'foreground_absolute_dark':0.28,'outer_edge_fraction':0.01,
        'density_grid':[16,12],'occupancy_grid':[16,12],'texture_grid':[8,6],
        'dilation_kernel':[3,7],'projection_bins':[44,32],
        'block_weights':{'density':0.40,'occupancy':0.30,'projections':0.20,'texture':0.07,'global':0.03},
        'candidate_cuts':list(range(2,13)),'minimum_display_cluster_pages':3,
        'cut_rule':'Maximum mean Euclidean silhouette among K=2..12 with >=3 pages per cluster; tie prefers smaller K',
        'clustering':'Ward linkage, full weighted feature space; optimal leaf ordering for display only',
        'random_seed':20261009,'sensitivity_runs':50,
        'feature_weight_perturbation':'Independent multipliers Uniform(0.8,1.2), renormalized',
        'source_subsampling':'80% of distinct papers, fixed selected K; ARI restricted to retained pages',
        'learned_image_embedding':False,'ocr_used':False,'gold_annotations_or_scene_labels_used':False,
        'metadata_in_clustering_or_cut_selection':False}


def js(name,obj):
    (OUT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def grid(a,h,w):
    ys=np.linspace(0,a.shape[0],h+1,dtype=int);xs=np.linspace(0,a.shape[1],w+1,dtype=int)
    return np.array([a[ys[i]:ys[i+1],xs[j]:xs[j+1]].mean() for i in range(h) for j in range(w)])


def bins(a,n):
    edges=np.linspace(0,len(a),n+1,dtype=int)
    return np.array([a[edges[i]:edges[i+1]].mean() for i in range(n)])


def features(path):
    with Image.open(path) as im:
        width,height=im.size
        gray=ImageOps.contain(im.convert('L'),(384,528),method=Image.Resampling.LANCZOS)
        canvas=Image.new('L',(384,528),255)
        canvas.paste(gray,((384-gray.width)//2,(528-gray.height)//2))
        g=np.asarray(canvas,dtype=np.float64)/255
    g=np.clip(g/max(float(np.quantile(g,.90)),.5),0,1)
    bg=ndimage.gaussian_filter(g,sigma=4)
    ink=((bg-g)>.04)|(g<.28)
    eh=max(1,round(g.shape[0]*.01));ew=max(1,round(g.shape[1]*.01))
    ink[:eh]=False;ink[-eh:]=False;ink[:,:ew]=False;ink[:,-ew:]=False
    occ=ndimage.binary_dilation(ink,structure=np.ones((3,7),dtype=bool))
    den=np.sqrt(grid(ink.astype(float),16,12))
    occupation=grid(occ.astype(float),16,12)
    projections=np.sqrt(np.r_[bins(ink.mean(axis=1),44),bins(ink.mean(axis=0),32)])
    # Binary directional transitions characterize text-like strokes vs broad graphical areas.
    dx=np.abs(np.diff(ink.astype(float),axis=1,prepend=0))
    dy=np.abs(np.diff(ink.astype(float),axis=0,prepend=0))
    texture=np.sqrt(np.r_[grid(dx,8,6),grid(dy,8,6)])
    ys,xs=np.where(ink)
    if len(xs):
        box=np.r_[np.quantile(xs,[.02,.98])/384,np.quantile(ys,[.02,.98])/528]
    else:box=np.zeros(4)
    global_feats=np.r_[math.log(width/height),ink.mean(),occ.mean(),box,
                       abs(ink[:,:192].mean()-ink[:,192:].mean())]
    return {'density':den,'occupancy':occupation,'projections':projections,
            'texture':texture,'global':global_feats},ink


def silhouette(D,labels):
    ids=sorted(set(labels));scores=np.zeros(len(labels))
    for c in ids:
        index=np.flatnonzero(labels==c)
        if len(index)<2:continue
        a=D[np.ix_(index,index)].sum(axis=1)/(len(index)-1)
        b=np.min(np.stack([D[np.ix_(index,np.flatnonzero(labels==d))].mean(axis=1) for d in ids if d!=c]),axis=0)
        scores[index]=(b-a)/np.maximum(np.maximum(a,b),1e-12)
    return float(scores.mean()),scores


def ari(a,b):
    ua,ia=np.unique(a,return_inverse=True);ub,ib=np.unique(b,return_inverse=True)
    tab=np.zeros((len(ua),len(ub)),dtype=int);np.add.at(tab,(ia,ib),1)
    comb=lambda x:np.sum(x*(x-1)/2)
    total=len(a)*(len(a)-1)/2
    cells=comb(tab);aa=comb(tab.sum(axis=1));bb=comb(tab.sum(axis=0))
    expected=aa*bb/max(total,1);den=.5*(aa+bb)-expected
    return 1.0 if abs(den)<1e-12 else float((cells-expected)/den)


def nmi(a,b):
    _,ia=np.unique(a,return_inverse=True);_,ib=np.unique(b,return_inverse=True)
    t=np.zeros((ia.max()+1,ib.max()+1));np.add.at(t,(ia,ib),1);t/=len(a)
    pa=t.sum(axis=1);pb=t.sum(axis=0);prod=pa[:,None]*pb
    mi=np.sum(t[t>0]*np.log(t[t>0]/prod[t>0]))
    ha=-np.sum(pa[pa>0]*np.log(pa[pa>0]));hb=-np.sum(pb[pb>0]*np.log(pb[pb>0]))
    return float(mi/np.sqrt(ha*hb)) if ha*hb else 0.0


raw={k:[] for k in PARAMS['block_weights']}
inputs=[]
(OUT/'thumbnails').mkdir(parents=True,exist_ok=True)
(OUT/'feature_masks').mkdir(parents=True,exist_ok=True)
for i,r in enumerate(ROWS):
    p=REPO/r['image_path'];assert digest(p)==r['png_sha256']
    blocks,mask=features(p)
    for k,v in blocks.items():raw[k].append(v)
    inputs.append({'selection_id':r['selection_id'],'package_image_path':r['image_path'],'png_sha256':r['png_sha256']})
    with Image.open(p) as im:
        thumb=im.convert('RGB');thumb.thumbnail((430,620),Image.Resampling.LANCZOS)
        thumb.save(OUT/'thumbnails'/f'{r["selection_id"]}.jpg',quality=91)
    Image.fromarray(np.uint8(255*(1-mask))).save(OUT/'feature_masks'/f'{r["selection_id"]}.png')
    if (i+1)%40==0:print(f'Image features: {i+1}/182',flush=True)
norm={};scales={};sizes={};weights=PARAMS['block_weights']
for k,v in raw.items():
    a=np.array(v);a-=a.mean(axis=0)
    scale=float(np.sqrt(np.mean(np.sum(a*a,axis=1))))
    norm[k]=a/max(scale,1e-12);scales[k]=scale;sizes[k]=a.shape[1]
X=np.concatenate([norm[k]*np.sqrt(weights[k]) for k in weights],axis=1)
assert np.isfinite(X).all()
D=squareform(pdist(X,'euclidean'))
Z=linkage(X,method='ward',metric='euclidean',optimal_ordering=True)
order=leaves_list(Z).astype(int)
cuts=[]
for k in PARAMS['candidate_cuts']:
    labels=fcluster(Z,k,criterion='maxclust')
    avg,ss=silhouette(D,labels)
    counts=Counter(int(x) for x in labels)
    cuts.append({'k':k,'actual_clusters':len(counts),'mean_silhouette':avg,
                 'smallest_cluster_pages':min(counts.values()),'largest_cluster_pages':max(counts.values()),
                 'eligible_for_display':len(counts)==k and min(counts.values())>=3})
eligible=[c for c in cuts if c['eligible_for_display']]
assert eligible,'No eligible cut; report tree without a cluster-count claim'
best=max(eligible,key=lambda c:(c['mean_silhouette'],-c['k']))
K=best['k'];initial=fcluster(Z,K,criterion='maxclust')
cid_order=[]
for i in order:
    c=int(initial[i])
    if c not in cid_order:cid_order.append(c)
mapping={c:j+1 for j,c in enumerate(cid_order)}
labels=np.array([mapping[int(c)] for c in initial],dtype=int)
avg,ss=silhouette(D,labels)
U,s,V=np.linalg.svd(X-X.mean(axis=0),full_matrices=False)
for j in range(2):
    pivot=np.argmax(np.abs(V[j]))
    if V[j,pivot]<0:U[:,j]*=-1;V[j]*=-1
xy=U[:,:2]*s[:2];var=s[:2]**2/(s*s).sum()
projected=squareform(pdist(xy))
projection_error=float(np.sqrt(np.sum((projected-D)**2)/np.sum(D**2)))
clusters=[]
for c in range(1,K+1):
    ix=np.flatnonzero(labels==c)
    medoid=int(ix[np.argmin(D[np.ix_(ix,ix)].sum(axis=1))])
    # Representative medoid plus maximal-distance examples from new source papers.
    chosen=[medoid];used={ROWS[medoid]['paper_id']}
    while len(chosen)<min(3,len(ix)):
        pool=[int(j) for j in ix if int(j) not in chosen and ROWS[int(j)]['paper_id'] not in used]
        if not pool:pool=[int(j) for j in ix if int(j) not in chosen]
        if not pool:break
        cand=max(pool,key=lambda j:(min(D[j,x] for x in chosen),-j))
        chosen.append(cand);used.add(ROWS[cand]['paper_id'])
    clusters.append({'cluster_id':f'C{c:02}','pages':len(ix),'papers':len({ROWS[i]['paper_id'] for i in ix}),
                     'medoid':ROWS[medoid]['selection_id'],'representative_pages':[ROWS[i]['selection_id'] for i in chosen],
                     'mean_silhouette':float(ss[ix].mean()),'page_ids':[ROWS[i]['selection_id'] for i in ix],
                     'origin_counts':dict(Counter(ROWS[i]['document_origin'] for i in ix)),
                     'journal_counts':dict(Counter(ROWS[i]['journal'] for i in ix)),
                     'primary_scene_counts':dict(Counter(ROWS[i]['primary_scene'] for i in ix))})
rng=np.random.default_rng(PARAMS['random_seed']);perturbed=[];subsampled=[]
paperids=sorted({r['paper_id'] for r in ROWS})
for run in range(50):
    w=np.array(list(weights.values()))*rng.uniform(.8,1.2,len(weights));w/=w.sum()
    xx=np.concatenate([norm[k]*np.sqrt(w[j]) for j,k in enumerate(weights)],axis=1)
    zz=linkage(xx,method='ward');ll=fcluster(zz,K,criterion='maxclust')
    perturbed.append(ari(labels,ll))
    retained=set(rng.choice(paperids,size=round(.8*len(paperids)),replace=False))
    ix=np.array([i for i,r in enumerate(ROWS) if r['paper_id'] in retained])
    sub=fcluster(linkage(X[ix],method='ward'),K,criterion='maxclust')
    subsampled.append(ari(labels[ix],sub))
summary=lambda x:{'median':float(np.median(x)),'min':float(min(x)),
                  'q10':float(np.quantile(x,.1)),'q90':float(np.quantile(x,.9)),'max':float(max(x)),'runs':len(x)}
associations={key:nmi(labels,[str(r[key]) for r in ROWS]) for key in ['document_origin','journal','publisher','polymer_family','decade']}
pages=[]
for i,r in enumerate(ROWS):
    pages.append({'selection_id':r['selection_id'],'paper_id':r['paper_id'],'document_id':r['document_id'],
                  'cluster_id':f'C{labels[i]:02}','silhouette':float(ss[i]),'pca_coordinates':xy[i].tolist(),
                  'document_origin':r['document_origin'],'year':r['year'],'title':r['title'],
                  'all_scene_labels':r['all_scene_labels'],'image_path':r['image_path'],'pdf_path':r['pdf_path'],
                  'png_sha256':r['png_sha256']})
result={'method_version':'raster-layout-v1','n_pages':182,'n_papers':93,'parameters':PARAMS,
        'feature_block_dimensions':sizes,'feature_block_rms_scales':scales,'full_feature_dimensions':X.shape[1],
        'selected_k':K,'selected_cut':best,'candidate_cuts':cuts,'clusters':clusters,'pages':pages,
        'leaf_order':[ROWS[i]['selection_id'] for i in order],
        'projection':{'method':'PCA of weighted full raster-layout features; not input for clustering',
                      'variance_shares':var.tolist(),'two_axis_variance_share':float(var.sum()),
                      'relative_pairwise_distance_error':projection_error},
        'sensitivity':{'feature_weights_ARI':summary(perturbed),'paper_subsample_ARI':summary(subsampled),
                       'feature_weights_runs':perturbed,'paper_subsample_runs':subsampled,
                       'interpretation':'Sensitivity at fixed selected K, not annotation reliability or statistical confidence intervals'},
        'posthoc_metadata_NMI':associations,'input_images':inputs,
        'software':{'python':sys.version.split()[0],'numpy':np.__version__,'scipy':scipy.__version__,'Pillow':pillow_version},
        'limits':['Handcrafted image-layout features, not a pretrained visual-semantic embedding',
                  'Feature definition, weights and candidate K range are operational choices',
                  'No claim that chosen K equals the number of natural layout types',
                  'Low silhouettes and sensitivity indicate overlapping or unstable partitions',
                  'Scan texture, table density and source formatting may still influence grouping',
                  'No annotation-accuracy or population-representativeness claim'],
        'references':[{'title':'SciPy linkage documentation','url':'https://docs.scipy.org/doc/scipy/reference/generated/scipy.cluster.hierarchy.linkage.html'},
                      {'title':'Silhouette definition','url':'https://scikit-learn.org/stable/modules/generated/sklearn.metrics.silhouette_score.html'}]}
np.savez_compressed(OUT/'visual_features.npz',features=X,linkage=Z,cluster_labels=labels,
                    pca_coordinates=xy,leaf_order=order,selection_ids=np.array([r['selection_id'] for r in ROWS]))
js('visual_cluster_statistics.json',result)
print(json.dumps({'selected_k':K,'silhouette':avg,'cluster_sizes':[c['pages'] for c in clusters],
                  'cluster_papers':[c['papers'] for c in clusters],'pca_variance':float(var.sum()),
                  'weight_ARI':summary(perturbed),'paper_ARI':summary(subsampled),'posthoc_NMI':associations},ensure_ascii=False),flush=True)
