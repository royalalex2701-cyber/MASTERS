"""Labeled page-cluster scatter matching the reference style; existing coordinates and labels only."""
from pathlib import Path
import hashlib,json,html
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

OUT=Path(__file__).resolve().parent
SOURCE=OUT/'visual_cluster_statistics.json'
D=json.loads(SOURCE.read_text('utf-8'))
rows=D['pages'];xy=np.array([r['pca_coordinates'] for r in rows]);ids=sorted({r['cluster_id'] for r in rows})
assert len(rows)==182 and ids==['C01','C02']
assert [sum(r['cluster_id']==c for r in rows) for c in ids]==[74,108]
for name in ['arial.ttf','arialbd.ttf','msyh.ttc','msyhbd.ttc']:
    p=Path('C:/Windows/Fonts')/name
    if p.is_file():font_manager.fontManager.addfont(str(p))
available_fonts={f.name for f in font_manager.fontManager.ttflist}
zh_font=next((f for f in ['Microsoft YaHei','Noto Sans CJK SC','Source Han Sans SC','SimHei'] if f in available_fonts),None)
en_font='Arial' if 'Arial' in available_fonts else 'DejaVu Sans'
if zh_font is None: raise RuntimeError('Install Noto Sans CJK SC or another supported Chinese font before bilingual plotting.')
plt.rcParams.update({'font.size':10,'svg.fonttype':'none','pdf.fonttype':42,
                     'axes.unicode_minus':False,'figure.facecolor':'white','savefig.facecolor':'white'})
palette=['#2B7B83','#B38350'];markers=['D','o'];centers=[]
for c in ids:
    p=xy[[r['cluster_id']==c for r in rows]]
    centers.append(p.mean(axis=0))

for lang in ['zh','en']:
    plt.rcParams['font.family']=zh_font if lang=='zh' else en_font
    fig,ax=plt.subplots(figsize=(7.1,7.1))
    fig.subplots_adjust(left=.145,right=.965,bottom=.155,top=.965)
    ax.set_axisbelow(True);ax.grid(color='#ECEFF1',lw=.65)
    for spine in ax.spines.values():spine.set_color('#C9CDD0');spine.set_linewidth(.65)
    ax.tick_params(length=3,width=.6,color='#B8BFC4',labelsize=9)
    for j,c in enumerate(ids):
        index=[r['cluster_id']==c for r in rows]
        ax.scatter(xy[index,0],xy[index,1],s=28,marker=markers[j],color=palette[j],alpha=.56,
                   edgecolors='none',zorder=3)
    xmin,xmax=xy[:,0].min(),xy[:,0].max();ymin,ymax=xy[:,1].min(),xy[:,1].max()
    xrange=xmax-xmin;yrange=ymax-ymin
    ax.set_xlim(xmin-.08*xrange,xmax+.10*xrange)
    ax.set_ylim(ymin-.08*yrange,ymax+.24*yrange)
    # Put labels in whitespace rather than hiding the dense region of dots.
    positions=[(xmin+.77*xrange,ymax+.13*yrange),(xmin+.15*xrange,ymax+.13*yrange)]
    for j,c in enumerate(ids):
        count=sum(r['cluster_id']==c for r in rows)
        text=f'{c} · {count}'+('页' if lang=='zh' else ' pages')
        ax.annotate(text,xy=centers[j],xytext=positions[j],ha='center',va='center',fontsize=11,
                    color=palette[j],weight='bold',zorder=5,
                    bbox={'boxstyle':'round,pad=.22','fc':'white','ec':'none','alpha':.93},
                    arrowprops={'arrowstyle':'-','lw':.85,'color':palette[j],'alpha':.66,
                                'shrinkA':5,'shrinkB':5,'connectionstyle':'arc3,rad=0'})
    shares=D['projection']['variance_shares']
    if lang=='zh':
        ax.set_xlabel(f'视觉主成分1（{shares[0]:.1%}）',labelpad=12,fontsize=10)
        ax.set_ylabel(f'视觉主成分2（{shares[1]:.1%}）',labelpad=12,fontsize=10)
        note='每点一页；颜色为完整图像特征空间的聚类，二维仅用于展示。'
    else:
        ax.set_xlabel(f'Visual PC1 ({shares[0]:.1%})',labelpad=12,fontsize=10)
        ax.set_ylabel(f'Visual PC2 ({shares[1]:.1%})',labelpad=12,fontsize=10)
        note='One dot per page; clusters are computed in the full image-feature space.'
    fig.text(.145,.044,note,fontsize=7.5,color='#6E7880')
    stem=f'visual_cluster_labeled_scatter_{lang}'
    fig.savefig(OUT/f'{stem}.svg');fig.savefig(OUT/f'{stem}.png',dpi=450);plt.close(fig)

summary={'status':'COUNTS_AND_COORDINATES_PASS','pages':182,'clusters':2,'cluster_counts':{'C01':74,'C02':108},
         'input_file':SOURCE.name,'input_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
         'pca_axis_variance_shares':D['projection']['variance_shares'],'projection_changed':False,
         'cluster_assignments_changed':False,'jitter_added':False,
         'label_anchor':'PCA coordinate mean of cluster; label offset to whitespace',
         'silhouette':D['selected_cut']['mean_silhouette'],'visual_review':'PENDING'}
(OUT/'labeled_scatter_validation.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>页面视觉簇散点图</title><style>body{margin:0;background:#f4f6f7;color:#26353d;font:16px/1.65 "Microsoft YaHei",Arial}main{max-width:1100px;margin:auto;padding:25px}section{background:white;border:1px solid #dce4e8;padding:25px;margin:20px 0;border-radius:8px}img{width:100%;max-height:950px;object-fit:contain}a{color:#2b7b83}nav{display:flex;gap:20px;flex-wrap:wrap}.note{background:#fff6e5}</style><main><h1>页面视觉簇散点图</h1><nav><a href="页面视觉聚类说明.html">完整聚类分析与182页原页</a><a href="visual_cluster_labeled_scatter_zh.svg">中文SVG</a><a href="visual_cluster_labeled_scatter_zh.png">中文高清PNG</a><a href="visual_cluster_labeled_scatter_en.svg">English SVG</a><a href="visual_cluster_labeled_scatter_en.png">English PNG</a></nav><section><img src="visual_cluster_labeled_scatter_zh.svg"></section><section class="note"><p>每点一页，颜色和标记形状区分当前主切分的两组：C01有74页，C02有108页。连线指向该组在二维投影中的平均坐标，不是凸包或自然类别边界。</p><p>保持原分析坐标和分组，不加入抖动、不为了美观增加簇数。聚类使用完整564维图像版式特征，PCA二维保留39.8%方差。平均轮廓系数0.173，分组重叠且对方法选择敏感；两个宽泛分组不意味着文献只有两种版式，也不证明代表性或标注准确率。</p></section><section><h2>English version</h2><img src="visual_cluster_labeled_scatter_en.svg"></section></main></html>'''
(OUT/'视觉簇散点图.html').write_text(page,encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
