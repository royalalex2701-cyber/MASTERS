"""Descriptive coverage radar and deterministic 2D scene-profile projections."""
from pathlib import Path
from collections import defaultdict
import json,hashlib,html,math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib import font_manager

OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[2]
INPUT=ROOT/'output/pdf/coverage_views_v2/coverage_data.json'
STAT=ROOT/'output/pdf/coverage_figures_v1/statistics.json'
D=json.loads(INPUT.read_text(encoding='utf-8'));BASE=json.loads(STAT.read_text(encoding='utf-8'))
rows=sorted(D['rows'],key=lambda r:r['selection_id']);scene=D['scenes'];S=[x['scene'] for x in scene]
X=np.array([[int(r[s]) for s in S] for r in rows],dtype=float)
assert X.shape==(182,18)
for i,s in enumerate(scene):
    assert int(X[:,i].sum())==s['positive_pages']
    assert len({r['paper_id'] for r in rows if r[s['scene']]==1})==s['positive_papers']
for p in D['source_hashes']:assert hashlib.sha256(Path(p['path']).read_bytes()).hexdigest()==p['sha256']
font_manager.fontManager.addfont('C:/Windows/Fonts/arial.ttf')
font_manager.fontManager.addfont('C:/Windows/Fonts/arialbd.ttf')
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
font_manager.fontManager.addfont('C:/Windows/Fonts/msyhbd.ttc')
TEAL,BLUE,GRAY,INK='#247C73','#426782','#576771','#23323B'
plt.rcParams.update({'font.size':8,'svg.fonttype':'none','pdf.fonttype':42,'axes.unicode_minus':False,
                     'text.color':INK,'axes.labelcolor':GRAY,'xtick.color':GRAY,'ytick.color':GRAY,
                     'savefig.facecolor':'white','figure.facecolor':'white'})
EN=['Scanned text','Born-digital text','Mixed PDF','Degraded scan','Single column','Two columns',
    'Column-spanning element','Dense numeric table','Complex table','Cross-page table provenance',
    'Displayed 2D formula','Scientific symbols','Multi-panel figure','Figure/table caption',
    'Footnote/table note','Headings/references','Cross-page prose provenance','Non-body margins']
def L(lang,zh,en):return zh if lang=='zh' else en
def base(lang,w,h,title,sub):
    plt.rcParams['font.family']='Microsoft YaHei' if lang=='zh' else 'Arial'
    f=plt.figure(figsize=(w,h));f.text(.04,.969,title,fontsize=12.8,weight='bold',va='top')
    f.text(.04,.927,sub,fontsize=8.3,color=GRAY,va='top');return f
def simple(ax):
    for side in ['top','right']:ax.spines[side].set_visible(False)
    for side in ['left','bottom']:ax.spines[side].set_color('#BEC8CD');ax.spines[side].set_linewidth(.6)
    ax.tick_params(length=3,width=.6);ax.set_axisbelow(True)

def radar(lang):
    f=base(lang,8.7,8.8,L(lang,'7  解析场景覆盖雷达图','7  Radar of parsing-scenario coverage'),
        L(lang,'实线：阳性页数 / 182；虚线：阳性独立论文数 / 93；不计算面积总分',
          'Solid: positive pages / 182; dashed: positive papers / 93; polygon area is not a score'))
    ax=f.add_axes([.18,.29,.64,.59],projection='polar')
    t=np.linspace(0,2*np.pi,18,endpoint=False);tt=np.r_[t,t[0]]
    pa=np.array([r['positive_pages']/182*100 for r in scene]);pp=np.array([r['positive_papers']/93*100 for r in scene])
    ax.set_theta_offset(np.pi/2);ax.set_theta_direction(-1)
    ax.plot(tt,np.r_[pa,pa[0]],color=BLUE,lw=1.7,marker='o',ms=3,label=L(lang,'页面覆盖率','Page coverage'))
    ax.fill(tt,np.r_[pa,pa[0]],color=BLUE,alpha=.09)
    ax.plot(tt,np.r_[pp,pp[0]],color=TEAL,lw=1.6,ls='--',marker='s',ms=2.8,label=L(lang,'论文覆盖率','Paper coverage'))
    ax.set_ylim(0,100);ax.set_yticks([20,40,60,80,100],['20%','40%','60%','80%','100%'],fontsize=7)
    ax.set_rlabel_position(10);ax.set_xticks(t,S,fontsize=8.5);ax.tick_params(axis='x',pad=8)
    ax.grid(color='#D6DEE3',lw=.6);ax.spines['polar'].set_color('#B9C6CC');ax.spines['polar'].set_linewidth(.65)
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.09),ncol=2,frameon=False,fontsize=8.3)
    for i,s in enumerate(scene):
        c=i//6;k=i%6;name=s['name_zh'] if lang=='zh' else EN[i]
        f.text(.04+c*.32,.20-k*.024,s['scene']+'  '+name,fontsize=7.5,color=GRAY)
    f.text(.04,.025,L(lang,'覆盖仅针对预设18项；同一页/论文可覆盖多项。低比例不等于未覆盖，高比例不等于质量更高。',
        'The 18 predefined scenarios overlap. A lower share does not mean absence; a higher share does not mean higher quality.'),fontsize=7.4,color=GRAY)
    return f

def dist_euclidean(a):return np.sqrt(np.maximum(0,((a[:,None,:]-a[None,:,:])**2).sum(2)))
def canon_sign(a,loadings=None):
    a=a.copy()
    for j in range(a.shape[1]):
        ref=loadings[j] if loadings is not None else a[:,j]
        if ref[np.argmax(np.abs(ref))]<0:a[:,j]*=-1
    return a
XC=X-X.mean(0);U,sing,VT=np.linalg.svd(XC,full_matrices=False)
pca=canon_sign(U[:,:2]*sing[:2],VT[:2]);pca_rat=sing**2/(sing**2).sum()
intersection=X@X.T;union=X.sum(1)[:,None]+X.sum(1)[None,:]-intersection
dist=1-intersection/union;np.fill_diagonal(dist,0)
center=np.eye(182)-np.ones((182,182))/182
B=-.5*center@(dist**2)@center
e,v=np.linalg.eigh(B);ix=np.argsort(e)[::-1];e=e[ix];v=v[:,ix]
positive=e[e>1e-10];negative=e[e<-1e-10]
pcoa=canon_sign(v[:,:2]*np.sqrt(e[:2]));pcor=e[:2]/positive.sum()
def distortion(original,coords):
    idx=np.triu_indices(len(coords),1);a=original[idx];b=dist_euclidean(coords)[idx]
    return float(np.sqrt(((b-a)**2).sum()/(a*a).sum()))
metrics={'pca':{'method':'Centered binary-label PCA, SVD; no variance standardization',
                'axis_variance_shares':pca_rat[:2].tolist(),'two_axis_variance_share':float(pca_rat[:2].sum()),
                'two_dimensional_relative_distance_error':distortion(dist_euclidean(X),pca),
                'distance_reference':'Euclidean distance of original 18-bit scene labels'},
         'pcoa':{'method':'Principal coordinates of Jaccard distances; classical metric MDS',
                 'axis_positive_inertia_shares':pcor.tolist(),'two_axis_positive_inertia_share':float(pcor.sum()),
                 'negative_inertia_fraction':float(-negative.sum()/np.abs(e).sum()),
                 'negative_eigenvalue_count':len(negative),'two_dimensional_relative_distance_error':distortion(dist,pcoa),
                 'distance_reference':'Jaccard distance of original 18-bit scene labels'},
         'interpretation':'PCA variance and PCoA positive inertia use different denominators and cannot be compared as the same explained-variance metric.'}
patterns=defaultdict(list)
for i,r in enumerate(rows):patterns[tuple(X[i].astype(int))].append(i)
groups=[]
for b,ids in sorted(patterns.items()):
    origins=sorted({rows[i]['document_origin'] for i in ids});o=origins[0] if len(origins)==1 else 'multiple'
    assert np.max(np.abs(pca[ids]-pca[ids[0]]))<1e-8
    assert np.max(np.abs(pcoa[ids]-pcoa[ids[0]]))<1e-8
    groups.append({'bits':list(b),'pages':len(ids),'selection_ids':[rows[i]['selection_id'] for i in ids],
                   'paper_ids':sorted({rows[i]['paper_id'] for i in ids}),'document_origins':origins,'origin_group':o,
                   'pca':pca[ids[0]].tolist(),'pcoa':pcoa[ids[0]].tolist()})
COLORS={'scan':'#426782','native':'#247C73','mixed':'#BE9752','uncertain':'#9E8BAC','multiple':'#A7ADB4'}
ORIG_ZH={'scan':'扫描来源','native':'原生来源','mixed':'混合来源','uncertain':'来源未确定','multiple':'同一构型含多种来源'}
ORIG_EN={'scan':'Scanned origin','native':'Born-digital origin','mixed':'Mixed origin','uncertain':'Uncertain origin','multiple':'Profile with multiple origins'}
def projection(lang):
    f=base(lang,10.0,7.0,L(lang,'8  页面场景构型的二维降维','8  Two-dimensional projection of page scenario profiles'),
        L(lang,'182页合并为136种相同标签构型；气泡面积表示页数；不加抖动、不画簇边界',
          '182 pages collapsed into 136 exact label profiles; bubble area represents page count; no jitter or cluster boundaries'))
    for k,method in enumerate(['pca','pcoa']):
        ax=f.add_axes([.075+k*.47,.29,.40,.54]);simple(ax)
        for o in COLORS:
            gs=[g for g in groups if g['origin_group']==o]
            if not gs:continue
            xy=np.array([g[method] for g in gs]);sizes=[g['pages']*36 for g in gs]
            ax.scatter(xy[:,0],xy[:,1],s=sizes,c=COLORS[o],alpha=.80,edgecolors='white',linewidths=.65,zorder=3)
        ax.axhline(0,color='#E3E8EB',lw=.6);ax.axvline(0,color='#E3E8EB',lw=.6)
        ax.set_aspect('equal',adjustable='datalim');ax.margins(.10)
        if method=='pca':
            ax.set_title(L(lang,f'PCA：两维方差占比 {pca_rat[:2].sum():.1%}',f'PCA: two-axis variance {pca_rat[:2].sum():.1%}'),fontsize=9.5,loc='left')
            ax.set_xlabel(f'PC1 ({pca_rat[0]:.1%})');ax.set_ylabel(f'PC2 ({pca_rat[1]:.1%})')
        else:
            ax.set_title(L(lang,f'PCoA：两维正惯量占比 {pcor.sum():.1%}',f'PCoA: two-axis positive inertia {pcor.sum():.1%}'),fontsize=9.5,loc='left')
            ax.set_xlabel(f'PCo1 ({pcor[0]:.1%})');ax.set_ylabel(f'PCo2 ({pcor[1]:.1%})')
    handles=[Line2D([],[],ls='',marker='o',ms=6,color=COLORS[o],label=(ORIG_ZH if lang=='zh' else ORIG_EN)[o]) for o in COLORS]
    f.legend(handles=handles,loc='lower center',bbox_to_anchor=(.50,.18),ncol=3,frameon=False,fontsize=8)
    sizes=[plt.scatter([],[],s=n*36,c='#BFC8CD',edgecolors='white',label=f'{n} '+L(lang,'页','page' if n==1 else 'pages')) for n in [1,3,6]]
    f.legend(handles=sizes,loc='lower center',bbox_to_anchor=(.50,.10),ncol=3,frameon=False,fontsize=8)
    f.text(.04,.067,L(lang,f'PCoA负惯量占比 {metrics["pcoa"]["negative_inertia_fraction"]:.1%}；二维Jaccard距离相对误差 {metrics["pcoa"]["two_dimensional_relative_distance_error"]:.1%}。',
        f'PCoA negative inertia {metrics["pcoa"]["negative_inertia_fraction"]:.1%}; relative 2D Jaccard-distance error {metrics["pcoa"]["two_dimensional_relative_distance_error"]:.1%}.'),fontsize=8,color=GRAY)
    f.text(.04,.024,L(lang,'仅基于18位场景标签，不是页面图像嵌入；图上邻近或分离不能证明真实视觉簇或未来总体代表性。',
        'Based only on 18 scene labels, not page-image embeddings. Proximity/separation does not establish visual clusters or future representativeness.'),fontsize=7.7,color=GRAY)
    return f

with PdfPages(OUT/'radar_projection_bilingual.pdf') as pdf:
    for lang in ['zh','en']:
        for stem,fn in [('7_scene_radar',radar),('8_2d_projection',projection)]:
            f=fn(lang);f.savefig(OUT/f'{stem}_{lang}.png',dpi=450);f.savefig(OUT/f'{stem}_{lang}.svg')
            f.savefig(OUT/f'{stem}_{lang}_preview.jpg',dpi=140);pdf.savefig(f);plt.close(f)
payload={'source_path':str(INPUT),'source_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),
         'pages':182,'unique_profiles':len(groups),'scene_order':S,'radar_values':[{'scene':s['scene'],'positive_pages':s['positive_pages'],
          'positive_papers':s['positive_papers'],'page_share':s['positive_pages']/182,'paper_share':s['positive_papers']/93} for s in scene],
         'projection_metrics':metrics,'profile_coordinates':groups,
         'page_coordinates':[{'selection_id':r['selection_id'],'paper_id':r['paper_id'],'document_origin':r['document_origin'],
                              'pca':pca[i].tolist(),'pcoa':pcoa[i].tolist(),'scene_labels':r['all_scene_labels']} for i,r in enumerate(rows)],
         'reproducibility':{'randomness':None,'jitter':False,'sign_convention':'Largest absolute loading/coordinate on each axis positive',
             'pca_centering':True,'pca_feature_scaling':False,'pcoa_distance':'Jaccard','eigen_tolerance':1e-10,
             'duplicate_handling':'Compute with all 182 pages; collapse identical 18-bit profiles only for display',
             'software':{'numpy':np.__version__,'matplotlib':matplotlib.__version__}},
         'limits':['Descriptive projections, not inferred clusters','No overall quality or representativeness score',
                   'Absence of registered positive evidence is not a verified absence','PCoA positive-inertia shares are not PCA variance shares']}
def default(o):
    if isinstance(o,np.generic):return o.item()
    raise TypeError(type(o).__name__)
(OUT/'projection_statistics.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=default),encoding='utf-8')
def table(headers,rr):return '<table><thead><tr>'+''.join('<th>'+html.escape(str(t))+'</th>' for t in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(t))+'</td>' for t in r)+'</tr>' for r in rr)+'</tbody></table>'
report='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>雷达图与二维降维图</title><style>body{font:16px/1.7 "Microsoft YaHei",Arial;color:#23323b;background:#f4f6f7;margin:0}main{max-width:1320px;margin:auto;padding:28px}section{margin:25px 0;padding:25px;background:white;border:1px solid #dce4e8;border-radius:8px}img{width:100%}a{color:#247c73}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:8px;border-bottom:1px solid #dce4e8;text-align:left}.scroll{max-height:600px;overflow:auto}h1{font-size:28px}h2{font-size:23px}.links{display:flex;gap:20px;flex-wrap:wrap}</style><main><h1>覆盖的补充呈现：雷达图与二维降维图</h1><p><a href="../coverage_views_v2/覆盖广泛性六图说明.html">返回此前六图</a> · <a href="radar_projection_bilingual.pdf">中英文4页PDF合辑</a> · <a href="projection_statistics.json">坐标、统计与复现参数</a></p><p>182页 / 93篇论文 / 18项场景。两图只呈现集内覆盖和构型，不评价标注准确率，不计算代表性综合分数。冻结数据未修改。</p>'''
for stem,t,desc in [('7_scene_radar','7. 雷达图','固定S01-S18顺序。页面覆盖率以182页为分母；论文覆盖率以93篇独立论文为分母。同一页/论文可以覆盖多项。雷达多边形的面积依赖轴顺序，不用于比较质量；曲线只表示场景出现比例，并非各场景是否达到验收门槛。'),
    ('8_2d_projection','8. 二维降维散点图','左图是中心化二进制场景标签的PCA，不按每个特征方差标准化；右图是Jaccard距离的PCoA（经典度量MDS）。计算保留182页的原有权重，绘图才将相同标签构型合并为136个气泡。面积表示页数，颜色表示文档来源；若同一构型跨来源则标灰色。没有随机种子需求、不添加抖动、不预设簇。不同方法的轴意义和占比分母不同，不能把两组百分比当同一种解释率比较。')]:
    report+=f'<section><h2>{t}</h2><p>{desc}</p><div class="links"><a href="{stem}_zh.png">中文高清PNG</a><a href="{stem}_zh.svg">中文SVG</a><a href="{stem}_en.png">English PNG</a><a href="{stem}_en.svg">English SVG</a></div><img src="{stem}_zh.svg"></section>'
report+='<section><h2>降维保真程度</h2>'+table(['项目','PCA','PCoA'],[
 ['二维占比',f'{pca_rat[:2].sum():.2%} 原始方差',f'{pcor.sum():.2%} 正特征值惯量'],
 ['原始距离','18位标签欧氏距离','18位标签Jaccard距离'],
 ['二维相对距离误差',f'{metrics["pca"]["two_dimensional_relative_distance_error"]:.2%}',f'{metrics["pcoa"]["two_dimensional_relative_distance_error"]:.2%}'],
 ['负惯量占比','不适用',f'{metrics["pcoa"]["negative_inertia_fraction"]:.2%}']])+ '<p>二维相对距离误差=√[Σ(d二维-d原始)²/Σd原始²]，采用全部182页的成对距离。PCA方差占比是原始欧氏特征空间的投影信息；PCoA正惯量占比排除了负特征值，因此不等同于原始Jaccard距离的无损解释率。图中看似分开的点未必在原空间同样分开，也不代表自然视觉簇。</p></section>'
report+='<section><h2>雷达图完整数值</h2>'+table(['场景','名称','阳性页数 / 182','页覆盖率','阳性论文 / 93','论文覆盖率'],[[s['scene'],s['name_zh'],s['positive_pages'],f"{s['positive_pages']/182:.2%}",s['positive_papers'],f"{s['positive_papers']/93:.2%}"] for s in scene])+'</section>'
report+='<section><h2>全部136个气泡构型</h2><div class="scroll">'+table(['场景标签','页数','页面ID','来源分组','PCA坐标','PCoA坐标'],[[';'.join(s for s,b in zip(S,g['bits']) if b),g['pages'],', '.join(g['selection_ids']),ORIG_ZH[g['origin_group']],', '.join(f'{v:.5f}' for v in g['pca']),', '.join(f'{v:.5f}' for v in g['pcoa'])] for g in groups])+'</div></section></main></html>'
(OUT/'雷达图与二维降维说明.html').write_text(report,encoding='utf-8')
assert sum(g['pages'] for g in groups)==182 and len(groups)==136
for p in D['source_hashes']:assert hashlib.sha256(Path(p['path']).read_bytes()).hexdigest()==p['sha256']
validation={'status':'STATISTICAL_CHECKS_PASS','pages':182,'profiles':136,'pdf_pages_expected':4,
 'duplicate_profiles_coincide_verified':True,'radar_counts_match_frozen_summary':True,'original_inputs_unchanged':True,
 'jitter_used':False,'metrics':metrics}
(OUT/'figure_validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(metrics,ensure_ascii=False))
