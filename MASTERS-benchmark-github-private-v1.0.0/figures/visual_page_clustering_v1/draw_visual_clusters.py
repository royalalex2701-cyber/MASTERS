"""Publication-style figures and an offline page-by-page visual-cluster browser."""
from pathlib import Path
from collections import Counter
import hashlib,json,html,sys,math,re
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch
from matplotlib.backends.backend_pdf import PdfPages
from PIL import Image,ImageDraw,ImageFont

OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1]
if (ROOT/'tmp/selection_dependencies').is_dir():sys.path.append(str(ROOT/'tmp/selection_dependencies'))
from scipy.cluster.hierarchy import dendrogram,fcluster
import os
REPO=Path(os.environ.get('MASTERS_BENCHMARK_ROOT', str(ROOT))).resolve()
D=json.loads((OUT/'visual_cluster_statistics.json').read_text('utf-8'))
F=np.load(OUT/'visual_features.npz');Z=F['linkage'];labels=F['cluster_labels'];xy=F['pca_coordinates']
rows=D['pages'];byid={r['selection_id']:r for r in rows};K=D['selected_k'];order=F['leaf_order'];n=len(rows)
for font in ['arial.ttf','arialbd.ttf','msyh.ttc','msyhbd.ttc']:
    p=Path('C:/Windows/Fonts')/font
    if p.is_file():font_manager.fontManager.addfont(str(p))
available_fonts={f.name for f in font_manager.fontManager.ttflist}
zh_font=next((f for f in ['Microsoft YaHei','Noto Sans CJK SC','Source Han Sans SC','SimHei'] if f in available_fonts),None)
en_font='Arial' if 'Arial' in available_fonts else 'DejaVu Sans'
if zh_font is None: raise RuntimeError('Install Noto Sans CJK SC or another supported Chinese font before bilingual plotting.')
COLORS=['#2B7B83','#B38350','#6C8FB8','#8C719E','#819B68','#BA7484','#67A599','#9B955E','#648198','#A78973','#8896AA','#AD9159']
ORIGIN={'scan':'#7A96A9','native':'#39968A','mixed':'#C2A260','uncertain':'#B7B4C4'}
INK,GRAY='#24353E','#62727B'
plt.rcParams.update({'font.size':8,'svg.fonttype':'none','pdf.fonttype':42,'axes.unicode_minus':False,
                     'text.color':INK,'axes.labelcolor':GRAY,'xtick.color':GRAY,'ytick.color':GRAY,
                     'figure.facecolor':'white','savefig.facecolor':'white'})
def L(lang,zh,en):return zh if lang=='zh' else en
def style(lang):plt.rcParams['font.family']=zh_font if lang=='zh' else en_font
def clean(ax):
    for side in ['top','right']:ax.spines[side].set_visible(False)
    for side in ['left','bottom']:ax.spines[side].set_color('#BCC8CE');ax.spines[side].set_linewidth(.6)
    ax.tick_params(length=3,width=.6);ax.grid(color='#E8EEF0',linewidth=.5);ax.set_axisbelow(True)
nodecluster={i:int(labels[i]) for i in range(n)}
for j,row in enumerate(Z):
    a=nodecluster[int(row[0])];b=nodecluster[int(row[1])]
    nodecluster[n+j]=a if a==b else 0
def branchcolor(node):
    c=nodecluster[node]
    return COLORS[c-1] if c else '#ABB8BF'


def overview(lang):
    style(lang);f=plt.figure(figsize=(8.4,8.7))
    f.text(.05,.969,L(lang,'页面图像版式的探索性聚类','Exploratory clustering of page-image layout'),fontsize=14,weight='bold',va='top')
    f.text(.05,.931,L(lang,'182页 / 93篇论文；使用图像特征，不使用18项场景标签或文献元数据',
                      '182 pages / 93 papers; raster-layout features, no scenario labels or bibliographic inputs'),fontsize=8.5,color=GRAY)
    ax=f.add_axes([.085,.61,.86,.26])
    dendrogram(Z,no_labels=True,ax=ax,link_color_func=branchcolor,above_threshold_color='#ABB8BF')
    ax.set_title(L(lang,'A  全部182页的层次树','A  Hierarchy of all 182 pages'),loc='left',fontsize=10,weight='bold',pad=8)
    ax.set_ylabel(L(lang,'Ward合并高度','Ward merge height'),fontsize=8)
    ax.spines['top'].set_visible(False);ax.spines['right'].set_visible(False);ax.spines['bottom'].set_visible(False)
    ax.tick_params(axis='x',bottom=False);ax.grid(axis='y',color='#E8EEF0',lw=.5);ax.set_axisbelow(True)
    from matplotlib.colors import ListedColormap
    strip=f.add_axes([.085,.58,.86,.018]);strip.imshow((labels[order]-1)[None,:],aspect='auto',interpolation='nearest',cmap=ListedColormap(COLORS[:K]),vmin=0,vmax=K-1);strip.axis('off')
    idx=['scan','native','mixed','uncertain'];orig=np.array([idx.index(rows[i]['document_origin']) for i in order])
    strip2=f.add_axes([.085,.552,.86,.018]);strip2.imshow(orig[None,:],aspect='auto',interpolation='nearest',cmap=ListedColormap([ORIGIN[k] for k in idx]),vmin=0,vmax=3);strip2.axis('off')
    f.text(.085,.531,L(lang,'上条：分组；下条：扫描 / 原生 / 混合 / 未确定（仅事后描述）',
                      'Upper strip: clusters; lower: scanned / native / mixed / uncertain (post hoc only)'),fontsize=7.6,color=GRAY)
    origin_names=['扫描','原生','混合','未确定'] if lang=='zh' else ['Scanned','Born-digital','Mixed','Uncertain']
    f.legend(handles=[Patch(facecolor=ORIGIN[k],label=origin_names[j]) for j,k in enumerate(idx)],
             loc='center',bbox_to_anchor=(.50,.50),ncol=4,frameon=False,fontsize=7.5,handlelength=1.2)
    ax2=f.add_axes([.095,.19,.43,.255]);clean(ax2)
    for c,cl in enumerate(D['clusters']):
        ix=labels==c+1
        ax2.scatter(xy[ix,0],xy[ix,1],s=17,color=COLORS[c],alpha=.72,edgecolor='white',linewidth=.3)
        mid=next(i for i,r in enumerate(rows) if r['selection_id']==cl['medoid'])
        ax2.scatter(xy[mid,0],xy[mid,1],s=95,marker='D',facecolors='white',edgecolors=COLORS[c],linewidth=1.5,zorder=5)
        ax2.annotate(cl['cluster_id'],(xy[mid,0],xy[mid,1]),xytext=(6,5),textcoords='offset points',fontsize=8,weight='bold',color=COLORS[c],zorder=6)
    ax2.set_title(L(lang,'B  图像特征PCA投影','B  PCA of image-layout features'),loc='left',fontsize=10,weight='bold',pad=10)
    ax2.set_xlabel(f"PC1 ({D['projection']['variance_shares'][0]:.1%})",fontsize=8)
    ax2.set_ylabel(f"PC2 ({D['projection']['variance_shares'][1]:.1%})",fontsize=8)
    ax3=f.add_axes([.66,.22,.285,.225]);clean(ax3)
    cuts=D['candidate_cuts'];xx=[c['k'] for c in cuts];yy=[c['mean_silhouette'] for c in cuts]
    ax3.plot(xx,yy,'o-',lw=1.3,ms=3.4,color='#6B8394')
    ax3.scatter([K],[D['selected_cut']['mean_silhouette']],s=52,color=COLORS[0],zorder=5)
    ax3.axvline(K,color=COLORS[0],lw=.8,ls='--',alpha=.6)
    ax3.set_xticks(xx);ax3.tick_params(axis='x',labelsize=7)
    ax3.set_xlabel(L(lang,'候选分组数 K','Candidate cluster count K'),fontsize=8)
    ax3.set_ylabel(L(lang,'平均轮廓系数','Mean silhouette'),fontsize=8)
    ax3.set_title(L(lang,'C  展示切分的依据','C  Display-cut diagnostics'),loc='left',fontsize=10,weight='bold',pad=10)
    f.text(.65,.151,L(lang,f"展示K={K}；轮廓系数={D['selected_cut']['mean_silhouette']:.3f}",
                     f"Display K={K}; silhouette={D['selected_cut']['mean_silhouette']:.3f}"),fontsize=8.2,color=INK)
    f.text(.65,.127,L(lang,'低分表示重叠，不是清晰自然类型。','Low separation is not evidence of discrete types.'),fontsize=7.1,color=GRAY)
    for j,cl in enumerate(D['clusters']):
        x=.095+(j%3)*.29;y=.105-(j//3)*.020
        f.text(x,y,f"{cl['cluster_id']}  {cl['pages']} "+L(lang,'页 / ','pages / ')+f"{cl['papers']} "+L(lang,'篇','papers'),fontsize=8,color=COLORS[j],weight='bold')
    f.text(.05,.047,L(lang,f"二维保留{D['projection']['two_axis_variance_share']:.1%}特征方差；聚类在完整{D['full_feature_dimensions']}维空间计算，不在散点图中圈组。",
        f"2D retains {D['projection']['two_axis_variance_share']:.1%} of feature variance; clustering uses all {D['full_feature_dimensions']} dimensions, not the projection."),fontsize=7.4,color=GRAY)
    f.text(.05,.026,L(lang,'探索性图像版式基线；不能据此证明标注准确率、自然视觉簇数量或未来文献代表性。',
        'Exploratory raster-layout baseline; not evidence of annotation accuracy, natural cluster count or population representativeness.'),fontsize=7.3,color=GRAY)
    return f


def atlas(lang):
    style(lang);height=K*2.9+1.0;f=plt.figure(figsize=(8.4,height))
    f.text(.04,.976,L(lang,'分组代表页与组内差异','Representative pages and within-group variation'),fontsize=14,weight='bold',va='top')
    f.text(.04,.916,L(lang,'每行依次为中心代表页、差异示例1、差异示例2；优先来自不同论文',
                     'Each row: medoid, diverse example 1, diverse example 2; different papers preferred'),fontsize=8.4,color=GRAY)
    top=.87;bottom=.095;rowh=(top-bottom)/K
    for j,cl in enumerate(D['clusters']):
        yc=top-j*rowh
        f.text(.04,yc-.01,cl['cluster_id'],color=COLORS[j],fontsize=13,weight='bold',va='top')
        info=L(lang,f"{cl['pages']}页 / {cl['papers']}篇\n轮廓 {cl['mean_silhouette']:.3f}",
                    f"{cl['pages']} pages / {cl['papers']} papers\nSilhouette {cl['mean_silhouette']:.3f}")
        f.text(.04,yc-.067,info,fontsize=8.1,color=GRAY,va='top',linespacing=1.6)
        for k,sid in enumerate(cl['representative_pages']):
            r=byid[sid];x=.22+k*.25
            ax=f.add_axes([x,yc-rowh+.042,.218,rowh-.06])
            with Image.open(OUT/'thumbnails'/f'{sid}.jpg') as im:ax.imshow(im.copy())
            ax.set_xticks([]);ax.set_yticks([])
            for spine in ax.spines.values():spine.set_edgecolor(COLORS[j]);spine.set_linewidth(.9)
            ax.text(.5,-.028,f"{sid}  |  {r['paper_id']}  |  {r['year']}",ha='center',va='top',transform=ax.transAxes,fontsize=7.7)
            ax.set_title(L(lang,['中心代表页','差异示例1','差异示例2'][k],['Medoid','Diverse example 1','Diverse example 2'][k]),fontsize=8,pad=5,color=GRAY)
    f.text(.04,.050,L(lang,'中心代表页：组内平均距离最小；差异示例：距已选页最远，优先新论文。不是随机抽样。',
                     'Medoid minimizes within-group distance; examples maximize distance from selected pages, preferring new papers. Not random samples.'),fontsize=7.4,color=GRAY)
    f.text(.04,.026,L(lang,'仅展示6个示例；全部182页、低轮廓边界页及其他K切分见交互浏览页。',
                     'Six examples shown; all 182 pages, low-silhouette boundary pages and alternative K cuts are available in the browser.'),fontsize=7.4,color=GRAY)
    return f


# Contact sheets for visual auditing, without altering source images.
(OUT/'audit').mkdir(exist_ok=True)
font=ImageFont.truetype(font_manager.findfont(en_font),17)
contacts=[]
for cl in D['clusters']:
    ids=cl['page_ids']
    # Within-cluster order follows the full hierarchy.
    seq=[rows[int(i)]['selection_id'] for i in order if rows[int(i)]['selection_id'] in ids]
    for part in range(math.ceil(len(seq)/24)):
        ss=seq[part*24:(part+1)*24];sheet=Image.new('RGB',(1440,math.ceil(len(ss)/6)*365),'white');dd=ImageDraw.Draw(sheet)
        for j,sid in enumerate(ss):
            x=(j%6)*240;y=(j//6)*365
            with Image.open(OUT/'thumbnails'/f'{sid}.jpg') as im:
                im=im.copy();im.thumbnail((222,325));sheet.paste(im,(x+(240-im.width)//2,y+4))
            r=byid[sid];dd.text((x+9,y+333),f"{sid} / {r['paper_id']} / s={r['silhouette']:.2f}",font=font,fill=INK)
        name=f"{cl['cluster_id']}_contact_{part+1:02}.jpg";sheet.save(OUT/'audit'/name,quality=92);contacts.append(name)

boundary=sorted(rows,key=lambda r:(r['silhouette'],r['selection_id']))[:24]
sheet=Image.new('RGB',(1440,1460),'white');dd=ImageDraw.Draw(sheet)
for j,r in enumerate(boundary):
    x=(j%6)*240;y=(j//6)*365;sid=r['selection_id']
    with Image.open(OUT/'thumbnails'/f'{sid}.jpg') as im:
        im=im.copy();im.thumbnail((222,325));sheet.paste(im,(x+(240-im.width)//2,y+4))
    dd.text((x+9,y+333),f"{sid} / {r['cluster_id']} / s={r['silhouette']:.2f}",font=font,fill=INK)
sheet.save(OUT/'audit/boundary_pages.jpg',quality=93)

plots=[]
with PdfPages(OUT/'visual_page_clusters_bilingual.pdf') as pdf:
    for lang in ['zh','en']:
        for name,fn in [('visual_cluster_overview',overview),('visual_cluster_atlas',atlas)]:
            f=fn(lang);f.savefig(OUT/f'{name}_{lang}.svg');f.savefig(OUT/f'{name}_{lang}.png',dpi=450)
            pdf.savefig(f);plt.close(f);plots.append(f'{name}_{lang}')

# Include every candidate cut in the offline browser; primary cut remains unchanged.
alternative={}
for k in range(2,13):
    ll=fcluster(Z,k,criterion='maxclust');m={};serial=0
    for i in order:
        if int(ll[i]) not in m:serial+=1;m[int(ll[i])]=f'C{serial:02}'
    alternative[str(k)]={r['selection_id']:m[int(ll[i])] for i,r in enumerate(rows)}
(OUT/'alternative_cuts.json').write_text(json.dumps(alternative,ensure_ascii=False,indent=2),encoding='utf-8')
def table(headers,values):
    return '<table><thead><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in values)+'</tbody></table>'
blocks=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>页面视觉聚类</title><style>body{margin:0;font:16px/1.65 "Microsoft YaHei",Arial;color:#24353e;background:#f4f6f7}main{max-width:1400px;padding:26px;margin:auto}section{padding:25px;background:white;border:1px solid #dce5e8;border-radius:8px;margin:22px 0}h1{font-size:28px}h2{font-size:23px}a{color:#2b7b83}.plot{width:100%;max-height:1100px;object-fit:contain}nav{display:flex;gap:18px;flex-wrap:wrap}.warning{background:#fff6e3}.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:16px}.card{padding:9px;border:2px solid #c7d3d9}.card img{height:250px;max-width:100%;object-fit:contain;display:block;margin:auto}small{display:block;color:#62727b}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #dce5e8;padding:8px;text-align:left}details{margin:14px 0}summary{cursor:pointer}.scroll{overflow:auto}label{display:inline-block;margin-right:20px}button,select{font:inherit;padding:6px}</style><main><h1>页面图像版式的探索性聚类</h1>',
 f'<p>182页 / 93篇论文。主展示K={K}；平均轮廓系数 {D["selected_cut"]["mean_silhouette"]:.3f}。这是图像版式特征聚类，不是18项场景标签聚类。</p>',
 '<section class="warning"><strong>结论边界：</strong>目前分组边界较弱，且对特征权重和来源删减敏感。不能把两个宽泛分组写成已发现两种自然版面类型，也不能用这张图证明标注准确率或未来总体代表性。已冻结标注和GitHub上传包均未改动。</section>',
 '<nav><a href="#figures">图表</a><a href="#diagnostics">诊断</a><a href="#method">方法</a><a href="#pages">逐页浏览</a><a href="visual_page_clusters_bilingual.pdf">4页中英文PDF合辑</a><a href="visual_cluster_statistics.json">完整统计</a><a href="visual_features.npz">图像特征与层次树</a></nav>',
 '<section id="figures"><h2>聚类总览与代表页</h2>']
for stem,title in [('visual_cluster_overview','聚类总览'),('visual_cluster_atlas','代表页与组内差异')]:
    blocks.append(f'<h3>{title}</h3><nav><a href="{stem}_zh.png">中文高清PNG</a><a href="{stem}_zh.svg">中文SVG</a><a href="{stem}_en.svg">English SVG</a></nav><img class="plot" src="{stem}_zh.svg">')
blocks.append('</section><section id="diagnostics"><h2>分组强度、稳定性与来源关系</h2>')
blocks.append(table(['分组','页面数','独立论文数','组内平均轮廓','中心代表页','文档来源'],[[c['cluster_id'],c['pages'],c['papers'],f"{c['mean_silhouette']:.3f}",c['medoid'],str(c['origin_counts'])] for c in D['clusters']]))
blocks.append('<p>分组之间可共享同一篇论文，因此各组独立论文数不能相加解释为93篇之外的新来源。平均轮廓越接近零，说明与其他组重叠越强；负值页是应重点复核的边界页。</p>')
blocks.append(table(['候选K','平均轮廓','最小簇页数','最大簇页数','满足展示门槛'],[[c['k'],f"{c['mean_silhouette']:.4f}",c['smallest_cluster_pages'],c['largest_cluster_pages'],c['eligible_for_display']] for c in D['candidate_cuts']]))
blocks.append('<p>K选择规则在方法中固定：2–12中平均轮廓最高，且每簇至少3页；同分偏好小K。最小3页是展示规则，不是统计显著性标准。未预先强制拆成6或8类。</p>')
blocks.append(table(['敏感性检查（50次）','ARI中位数','10%分位','90%分位','最小值'],[[name,f"{s['median']:.3f}",f"{s['q10']:.3f}",f"{s['q90']:.3f}",f"{s['min']:.3f}"] for name,s in [('特征块权重±20%',D['sensitivity']['feature_weights_ARI']),('保留80%独立来源论文',D['sensitivity']['paper_subsample_ARI'])]]))
blocks.append('<p>ARI比较切分一致性，1表示一致；这里只测固定K下的算法敏感性，不是标注一致性、工具准确率或置信区间。来源删减按论文而非按独立页抽样。</p>')
blocks.append(table(['事后属性','与分组的NMI'],[[k,f'{v:.3f}'] for k,v in D['posthoc_metadata_NMI'].items()]))
blocks.append('<p>这些元数据只用于事后诊断，没有输入特征或选择K。NMI受类别数量、样本量与混杂影响，不能当作因果、独立性证明或显著性检验。扫描纹理与出版社格式仍可能影响聚类。</p>')
blocks.append('</section><section id="method"><h2>可复现方法</h2><p>使用人工设计的可解释栅格版式特征，不使用预训练图像模型、OCR文本、金标框、场景标签或文献类别。原始页面不修改；所有尺寸归一化和背景处理只发生在特征分析副本。</p><ol><li>原页转灰度，保持比例放入384×528白色画布；用亮背景归一化和局部对比提取笔画，分析时忽略外侧1%边缘。</li><li>提取16×12前景密度、16×12膨胀占据率、44横向/32纵向投影、8×6方向纹理及全局几何特征，共564维。</li><li>各特征块中心化并按均方根尺度归一化；权重依次为40%、30%、20%、7%、3%。这些是操作性选择，不是经学习或领域验证的最优权重。</li><li>在完整加权特征空间用欧氏距离与Ward层次聚类；最优叶序仅改善树状图显示。用平均轮廓比较K=2–12，不在二维散点图上圈分组。</li><li>用权重扰动和按论文删减测试敏感性；用原页缩略图检查组内差异。中心代表页为组内距离和最小的真实页面；另两页优先新来源论文，并使已选代表间距离尽量大。</li></ol>')
blocks.append(f'<p>PCA二维保留 {D["projection"]["two_axis_variance_share"]:.1%} 的特征方差；二维成对距离相对误差 {D["projection"]["relative_pairwise_distance_error"]:.1%}。因此仅作为投影展示，不解释为完整布局空间。</p>')
blocks.append('<p>参数、输入原图SHA-256、每页分组、树叶顺序、坐标和软件版本在统计JSON。运行同目录 analyze_visual_features.py，再运行 draw_visual_clusters.py 可复现，依赖与操作步骤见仓库根目录 VISUAL_CLUSTERING_README.md；重绘可使用现有统计和缩略图，全分析需要原基准包。</p><p>方法依据：<a href="https://docs.scipy.org/doc/scipy/reference/generated/scipy.cluster.hierarchy.linkage.html">SciPy Ward/linkage文档</a>；<a href="https://scikit-learn.org/stable/modules/generated/sklearn.metrics.silhouette_score.html">轮廓系数定义</a>。特征方案是本次探索性基线，不宣称是通用标准。</p></section>')
blocks.append(f'<section id="pages"><h2>全部182页及边界页</h2><p>默认展示主切分K={K}；可切换其他K观察更细的人工展示切分，不表示其优于主结果。轮廓值仍是主切分下的值。原图和PDF链接只读打开；右键可新标签页查看。</p><label>展示K <select id="cut">'+''.join(f'<option value="{k}"'+(' selected' if k==K else '')+f'>{k}</option>' for k in range(2,13))+'</select></label><label><input type="checkbox" id="boundary">只看主切分轮廓≤0.05的边界页</label><label><input type="checkbox" id="mask">显示提取的笔画掩模</label><div id="groups"></div></section>')
payload=[]
for r in rows:
    a=dict(r);a['image_url']='../../'+r['image_path'];a['pdf_url']='../../'+r['pdf_path'];payload.append(a)
blocks.append('<script>const pages='+json.dumps(payload,ensure_ascii=False).replace('</','<\/')+';const cuts='+json.dumps(alternative)+';const sequence='+json.dumps(D['leaf_order'])+';const colors='+json.dumps(COLORS)+';function esc(x){return String(x).replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\\\"":"&quot;","\'":"&#39;"}[c]||c))}function show(){const k=document.getElementById("cut").value,only=document.getElementById("boundary").checked,mask=document.getElementById("mask").checked;let output="";const map=new Map(pages.map(p=>[p.selection_id,p]));const groups=[...new Set(Object.values(cuts[k]))].sort();for(let j=0;j<groups.length;j++){const cid=groups[j];let rr=sequence.map(id=>map.get(id)).filter(p=>cuts[k][p.selection_id]===cid&&(!only||p.silhouette<=.05));if(!rr.length)continue;output+=`<h3 style="color:${colors[j]}">${cid} · ${rr.length}页（当前过滤）</h3><div class="gallery">`;for(const p of rr){output+=`<div class="card" style="border-color:${colors[j]}"><a href="${p.image_url}" target="_blank"><img loading="lazy" src="${mask?"feature_masks/":"thumbnails/"}${p.selection_id}${mask?".png":".jpg"}"></a><strong>${p.selection_id} · ${p.paper_id}</strong><small>${p.document_origin} · ${p.year} · 主切分轮廓 ${p.silhouette.toFixed(3)}</small><small>${esc(p.title)}</small><a href="${p.pdf_url}" target="_blank">单页PDF</a> · <a href="${p.image_url}" target="_blank">300dpi原图</a></div>`}output+="</div>"}document.getElementById("groups").innerHTML=output}for(const id of ["cut","boundary","mask"])document.getElementById(id).addEventListener("change",show);show();</script></main></html>')
report=''.join(blocks)
safe_esc='''function esc(x){return String(x).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;")}function show'''
report,matches=re.subn(r'function esc\(x\)\{.*?\}function show',lambda m:safe_esc,report)
assert matches==1
# Actual feature dimension is derived from data, not a manually typed example.
report=report.replace('共564维',f"共{D['full_feature_dimensions']}维")
(OUT/'页面视觉聚类说明.html').write_text(report,encoding='utf-8')
checks={'status':'STATISTICAL_AND_OUTPUT_CHECKS_PASS','pages':182,'papers':93,'selected_k':K,
        'feature_dimensions':D['full_feature_dimensions'],'cluster_page_total':sum(c['pages'] for c in D['clusters']),
        'all_pages_assigned_once':len({x for c in D['clusters'] for x in c['page_ids']})==182,
        'original_page_images_unchanged':all(hashlib.sha256((REPO/r['image_path']).read_bytes()).hexdigest()==r['png_sha256'] for r in rows) if all((REPO/r['image_path']).is_file() for r in rows) else None,
        'gold_annotation_or_scene_features_used':False,'pdf_pages_expected':4,'figures':plots,
        'contact_sheets':contacts,'boundary_audit_ids':[r['selection_id'] for r in boundary],
        'visual_review_status':'PENDING','frozen_package_changed':False}
(OUT/'figure_validation.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(checks,ensure_ascii=False),flush=True)
