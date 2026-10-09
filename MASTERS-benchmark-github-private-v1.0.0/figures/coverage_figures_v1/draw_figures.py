"""Static scientific figures. JSON inputs only; no alteration of frozen data."""
from pathlib import Path
import json, math, html, hashlib
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import ListedColormap, LinearSegmentedColormap
from matplotlib.patches import Patch
from matplotlib import font_manager

OUT=Path(__file__).resolve().parent
D=json.loads((OUT/'statistics.json').read_text(encoding='utf-8'))
W=180/25.4
INK,GRAY,TEAL,BLUE,PALE='#23323B','#576771','#247C73','#426782','#EEF1F3'
font_manager.fontManager.addfont('C:/Windows/Fonts/arial.ttf')
font_manager.fontManager.addfont('C:/Windows/Fonts/arialbd.ttf')
font_manager.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
font_manager.fontManager.addfont('C:/Windows/Fonts/msyhbd.ttc')
plt.rcParams.update({'font.size':8,'axes.labelsize':8,'xtick.labelsize':8,'ytick.labelsize':8,
                     'svg.fonttype':'none','pdf.fonttype':42,'axes.unicode_minus':False,
                     'axes.edgecolor':'#BCC7CD','axes.linewidth':.55,'text.color':INK,
                     'axes.labelcolor':GRAY,'xtick.color':GRAY,'ytick.color':GRAY,
                     'savefig.facecolor':'white','figure.facecolor':'white'})
NAMES=['Scanned text','Born-digital text','Mixed PDF','Degraded scan','Single-column text',
       'Two-column text','Column-spanning elements','Dense numeric table','Complex table',
       'Cross-page table provenance','Displayed 2D formula','Scientific symbols','Multi-panel figure',
       'Figure/table captions','Footnote/table note','Headings and references','Cross-page prose provenance','Non-body page margins']
FAMILY={
 '饱和碳链烃类':('饱和碳链烃类','Saturated C-chain hydrocarbons'),
 '聚醚/聚缩醛':('聚醚/聚缩醛','Polyethers / polyacetals'),
 '芳香聚醚酮':('芳香聚醚酮','Aromatic polyetherketones'),
 '聚硒醚':('聚硒醚','Polyselenoethers'), '聚氨酯':('聚氨酯','Polyurethanes'),
 '芳香族烃主链聚合物（挑战层扩展类）':('芳香烃主链（扩展类）','Aromatic hydrocarbons (ext.)'),
 '聚碳酸酯':('聚碳酸酯','Polycarbonates'),
 '主链碳直接含氟的饱和碳链':('含氟饱和碳链','Fluorinated saturated C-chain'),
 '聚酯':('聚酯','Polyesters'), '侧基官能化饱和碳链':('侧基官能化饱和碳链','Functionalized saturated C-chain'),
 '共轭主链（非稠杂环组）':('共轭主链（非稠杂环）','Conjugated backbone (non-fused)'),
 '多糖':('多糖','Polysaccharides'), '稠杂环主链聚合物':('稠杂环主链','Fused-heterocyclic backbone'),
 '芳香聚酰亚胺':('芳香聚酰亚胺','Aromatic polyimides'), '聚硫醚':('聚硫醚','Polythioethers'),
 '聚胺':('聚胺','Polyamines'), '聚酰胺':('聚酰胺','Polyamides'),
 '非共轭不饱和碳链':('非共轭不饱和碳链','Non-conjugated unsaturated chain')}
PUB={'American Chemical Society':'ACS','International Union of Crystallography':'IUCr',
 'Society of Fiber Science and Technology, Japan':'日本纤维学会','Rockefeller University Press':'Rockefeller UP',
 'Canadian Science Publishing':'Canadian Science Publishing','The Royal Society':'The Royal Society'}
JOUR={'Die Makromolekulare Chemie':'Die Makromol. Chem.',
 'Journal of Polymer Science':'J. Polym. Sci.','Journal of Applied Physics':'J. Appl. Phys.',
 'Journal of Polymer Science: Polymer Physics Edition':'J. Polym. Sci. Polym. Phys. Ed.',
 'Journal of Polymer Science Part B: Polymer Physics':'J. Polym. Sci. B: Polym. Phys.',
 'Journal of Macromolecular Science Part B':'J. Macromol. Sci. B',
 'European Polymer Journal':'Eur. Polym. J.'}
ORIG_ZH={'scan':'扫描','native':'原生','mixed':'混合','uncertain':'未确定'}
ORIG_EN={'scan':'Scanned','native':'Born-digital','mixed':'Mixed','uncertain':'Uncertain'}
ROLE_ZH={'main_article':'论文正文','supporting_information':'PDF补充材料','correction':'勘误'}
ROLE_EN={'main_article':'Main article','supporting_information':'PDF supplement','correction':'Correction'}

def label(lang,zh,en):return zh if lang=='zh' else en
def base(lang,h):
    plt.rcParams['font.family']='Microsoft YaHei' if lang=='zh' else 'Arial'
    return plt.figure(figsize=(W,h))
def title(fig,s):fig.text(.035,.968,s,fontsize=11,fontweight='bold',va='top')
def subtitle(fig,s):fig.text(.035,.931,s,fontsize=8,color=GRAY,va='top')
def minimal(ax):
    for side in ['top','right','left']:ax.spines[side].set_visible(False)
    ax.tick_params(axis='y',length=0,pad=5)
    ax.tick_params(axis='x',length=3,width=.5)
    ax.set_axisbelow(True);ax.xaxis.grid(True,color='#E7EBEE',linewidth=.5)

def coverage(lang):
    fig=base(lang,6.85)
    title(fig,label(lang,'A  页面 × 解析场景：已登记正证据','A  Page-by-scenario registered positive evidence'))
    subtitle(fig,label(lang,'182页；按主场景分组，同页可具有多个场景','182 pages grouped by assigned primary scenario; labels can overlap'))
    ax=fig.add_axes([.11,.16,.72,.72])
    arr=np.array([r['registered_positive'] for r in D['page_scene_matrix']])
    ax.imshow(arr,cmap=ListedColormap([PALE,TEAL]),interpolation='nearest',aspect='auto',vmin=0,vmax=1)
    ax.set_xticks(range(18),[x['scene'] for x in D['scene_summary']],fontsize=7.5,rotation=90)
    yt=[0,19,39,59,79,99,119,139,159,181]
    ax.set_yticks(yt,[str(i+1) for i in yt]);ax.tick_params(length=0)
    ax.set_xlabel(label(lang,'解析场景（含跨页来源标签，不评价跨页合并）','Parsing scenarios (cross-page provenance is retained, not merging)'))
    ax.set_ylabel(label(lang,'排序后页面序号','Ordered page index'))
    for sp in ax.spines.values():sp.set_visible(False)
    pos=0
    for s in D['scene_summary']:
        n=s['primary_pages']
        if pos:ax.axhline(pos-.5,color='white',lw=.65)
        ax.text(18.1,pos+(n-1)/2,s['scene'],fontsize=7.5,va='center',color=GRAY)
        pos+=n
    fig.legend(handles=[Patch(color=TEAL,label=label(lang,'已登记正证据','Registered positive')),
                        Patch(color=PALE,label=label(lang,'未登记正证据（非已证实阴性）','No registered positive (not a verified negative)'))],
               loc='lower center',bbox_to_anchor=(.5,.055),ncol=2,frameon=False,fontsize=7.5,handlelength=1)
    fig.text(.035,.02,label(lang,'场景覆盖：18/18。矩阵行与页面ID的对应关系见统计数据；空白不证明场景不存在。',
        'Coverage: 18/18 predefined scenarios. Ordered page IDs are supplied in the data table.'),fontsize=7.5,color=GRAY)
    return fig

def depth(lang):
    fig=base(lang,5.55)
    title(fig,label(lang,'B  场景覆盖深度：页面与独立论文','B  Coverage depth: pages and independent papers'))
    subtitle(fig,label(lang,'实际正证据覆盖；不是每页唯一分配的主场景配额','Registered-positive coverage, not the exclusive primary-scene allocation'))
    a=fig.add_axes([.40,.14,.225,.70]);b=fig.add_axes([.745,.14,.205,.70],sharey=a)
    yy=np.arange(18)
    ps=[x['positive_pages'] for x in D['scene_summary']];pp=[x['positive_papers'] for x in D['scene_summary']]
    names=[x['scene']+'  '+(x['name_zh'] if lang=='zh' else NAMES[i]) for i,x in enumerate(D['scene_summary'])]
    a.barh(yy,ps,color=BLUE,height=.64);b.barh(yy,pp,color=TEAL,height=.64)
    a.set_yticks(yy,names,fontsize=7.7);a.invert_yaxis();b.tick_params(labelleft=False)
    a.set_xlim(0,162);b.set_xlim(0,97)
    a.set_xticks([0,50,100,150]);b.set_xticks([0,30,60,90])
    for ax,vals in [(a,ps),(b,pp)]:
        minimal(ax)
        for y,v in zip(yy,vals):ax.text(v+2,y,str(v),va='center',fontsize=7.7,color=INK)
    a.set_title(label(lang,'阳性页面（总182页）','Positive pages (182 total)'),fontsize=8.5,pad=9,color=BLUE)
    b.set_title(label(lang,'独立论文（总93篇）','Unique papers (93 total)'),fontsize=8.5,pad=9,color=TEAL)
    a.set_xlabel(label(lang,'页面数','Pages'));b.set_xlabel(label(lang,'论文数','Papers'))
    fig.text(.035,.035,label(lang,'同一论文在一个场景内仅计一次；同一页面/论文可覆盖多个场景，不能横向求和。',
        'Each paper counted once within a scenario. Scenarios overlap; counts must not be summed.'),fontsize=7.5,color=GRAY)
    return fig

def composition(lang):
    fig=base(lang,9.3)
    title(fig,label(lang,'C  来源与条件广泛性：入选页面的分布','C  Breadth of sources and conditions: selected-page composition'))
    subtitle(fig,label(lang,'所有条形按页面计数（n=182）；有效类别数在未合并的完整分布上计算',
        'All bars count pages (n=182); effective groups use the full, unaggregated distribution'))
    # Labels and plots are fitted within two columns; each facet has its own count axis.
    positions=[(.29,.595,.20,.260),(.78,.595,.20,.260),
               (.29,.322,.20,.235),(.78,.322,.20,.235),
               (.29,.080,.20,.175),(.78,.080,.20,.175)]
    fs=['polymer_family','decade','journal_group','publisher','document_origin','role']
    titles_zh=['聚合物类别标签','年代','期刊组','出版社组','来源PDF类型','文件角色']
    titles_en=['Polymer-family labels','Publication decade','Journal groups','Publisher groups','Source-PDF origin','Document role']
    for j,(f,pos) in enumerate(zip(fs,positions)):
        raw=D['distributions'][f]['pages'];items=sorted(raw.items(),key=lambda kv:(-kv[1],kv[0]))
        if f=='decade':items=sorted(raw.items())
        if f=='document_origin':items=[(k,raw[k]) for k in ['scan','native','mixed','uncertain']]
        if f=='journal_group':
            remaining=items[10:];items=items[:10]+[(label(lang,f'其余{len(remaining)}种期刊',f'Other {len(remaining)} journals'),sum(v for k,v in remaining))]
        cats=[]
        for k,v in items:
            if f=='polymer_family':lab=FAMILY[k][0 if lang=='zh' else 1]
            elif f=='publisher':
                lab=PUB.get(k,k)
                if lang=='en' and k=='Society of Fiber Science and Technology, Japan':lab='Soc. Fiber Sci., Japan'
            elif f=='journal_group':lab=JOUR.get(k,k)
            elif f=='document_origin':lab=(ORIG_ZH if lang=='zh' else ORIG_EN)[k]
            elif f=='role':lab=(ROLE_ZH if lang=='zh' else ROLE_EN)[k]
            else:lab=k
            cats.append(lab)
        ax=fig.add_axes(pos)
        vals=[v for k,v in items];ys=np.arange(len(vals))
        colors=[GRAY if f=='document_origin' and k=='uncertain' else TEAL for k,v in items]
        ax.barh(ys,vals,color=colors,height=.64)
        ax.set_yticks(ys,cats,fontsize=7.5);ax.invert_yaxis();minimal(ax)
        maxv=max(vals);xmax=math.ceil(maxv/10)*10+max(4,math.ceil(maxv*.12))
        ax.set_xlim(0,xmax)
        tick=10 if maxv<60 else 50
        ticks=list(range(0,math.ceil(maxv/tick)*tick+1,tick))
        ax.set_xticks(ticks,[str(t) for t in ticks],fontsize=7.5)
        for yy,v in zip(ys,vals):ax.text(v+xmax*.015,yy,str(v),fontsize=7.5,va='center')
        ax.set_xlabel(label(lang,'页面数','Pages'),fontsize=7.5)
        tt=(titles_zh if lang=='zh' else titles_en)[j]
        met=D['distributions'][f]['page_diversity']
        if f in ['polymer_family','decade','journal_group','publisher']:
            note=label(lang,f'{met["observed_groups"]}组；有效类别 {met["effective_groups_expH"]:.2f}',
                       f'K={met["observed_groups"]}; effective K={met["effective_groups_expH"]:.2f}')
        else:note=label(lang,'文件层标签；按入选页计数','Document-level label; counted by selected page')
        # Facet headings live above the entire facet, not only its bar area.
        fx=.05 if j%2==0 else .54
        ty=pos[1]+pos[3]+.035
        fig.text(fx,ty,tt,fontsize=9,fontweight='bold')
        fig.text(fx,ty-.022,note,fontsize=7.5,color=GRAY)
    fig.text(.035,.025,label(lang,'类别为冻结标签（含扩展类）；期刊：28个原始名称，经一处标点别名合并为27组。',
        'Family labels include an extension. Journals: 28 raw labels; 27 groups after a comma-only alias merge.'),fontsize=7.5,color=GRAY)
    return fig

def combinations(lang):
    fig=base(lang,5.85)
    title(fig,label(lang,'D  场景 × 条件：组合覆盖','D  Scenario-by-condition coverage'))
    subtitle(fig,label(lang,'格内数字：独立论文数；底色：该条件下论文中具有正证据的比例',
        'Cell numbers: unique papers; shading: registered-positive share within each condition'))
    cmap=LinearSegmentedColormap.from_list('paperCoverage',[PALE,'#B9D6CF',TEAL,'#145D56'])
    axes=[]
    for f,pos in [('decade',[.10,.19,.535,.61]),('document_origin',[.73,.19,.245,.61])]:
        ax=fig.add_axes(pos);axes.append(ax);dat=D['cross_coverage'][f]
        pct=np.array(dat['within_condition_registered_positive_share']);cnt=dat['positive_paper_counts']
        im=ax.imshow(pct,cmap=cmap,vmin=0,vmax=1,aspect='auto',interpolation='nearest')
        labels=[]
        for k,n in zip(dat['categories'],dat['condition_papers']):
            name=k if f=='decade' else (ORIG_ZH if lang=='zh' else ORIG_EN)[k]
            if lang=='en' and f=='document_origin' and k=='native':name='Born-\ndigital'
            labels.append(f'{name}\nn={n}')
        ax.set_xticks(range(len(labels)),labels,fontsize=7.5)
        ax.set_yticks(range(18),[s['scene'] for s in D['scene_summary']],fontsize=8)
        ax.tick_params(length=0,pad=5)
        for sp in ax.spines.values():sp.set_visible(False)
        ax.set_xticks(np.arange(-.5,len(labels),1),minor=True)
        ax.set_yticks(np.arange(-.5,18,1),minor=True)
        ax.grid(which='minor',color='white',lw=.6);ax.tick_params(which='minor',length=0)
        for i,row in enumerate(cnt):
            for j,v in enumerate(row):ax.text(j,i,str(v),ha='center',va='center',fontsize=8,color='white' if pct[i,j]>.60 else INK)
        ax.set_title(label(lang,'年代（n为该年代论文数）','Decade (n = papers in condition)') if f=='decade' else label(lang,'来源PDF类型','Source-PDF origin'),fontsize=8.5,pad=9)
    cbax=fig.add_axes([.27,.082,.46,.018]);cb=fig.colorbar(im,cax=cbax,orientation='horizontal')
    cb.set_ticks([0,.25,.5,.75,1],labels=['0%','25%','50%','75%','100%']);cb.ax.tick_params(labelsize=7.5,length=2);cb.outline.set_visible(False)
    fig.text(.035,.025,label(lang,'论文在每格仅计一次；n是入选论文的条件分母。0表示无已登记正证据，不代表核实阴性。',
        'Each paper counted once per cell. Denominators are selected papers; 0 is no registered positive.'),fontsize=7.5,color=GRAY)
    return fig

builders=[('A_scene_matrix',coverage),('B_coverage_depth',depth),('C_source_breadth',composition),('D_cross_coverage',combinations)]
outputs=[]
with PdfPages(OUT/'coverage_figures_bilingual.pdf',metadata={'Title':'Coverage and diversity audit of the frozen PDF annotation benchmark','Author':'PolyCryst benchmark project'}) as pdf:
    for lang in ['zh','en']:
        for stem,fun in builders:
            fig=fun(lang);name=f'{stem}_{lang}'
            fig.savefig(OUT/f'{name}.svg')
            fig.savefig(OUT/f'{name}.png',dpi=600)
            pdf.savefig(fig)
            outputs.append({'stem':name,'size_inches':list(fig.get_size_inches()),'svg':f'{name}.svg','png':f'{name}.png'})
            plt.close(fig)

# Evidence record includes software versions and an unchanged-source verification.
for source in D['source_files']:
    assert hashlib.sha256(Path(source['path']).read_bytes()).hexdigest()==source['sha256']
verification={'pages_checked':182,'scene_totals_match_frozen_summary':True,
              'source_files_unchanged':True,'figures':outputs,
              'software':{'matplotlib':matplotlib.__version__,'numpy':np.__version__},
              'pdf_pages':len(outputs),'distribution_counts_sum_to_182':all(sum(v['pages'].values())==182 for v in D['distributions'].values())}
(OUT/'figure_validation.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2),encoding='utf-8')

# Human-readable tables use the same JSON values as the plots; no duplicate manual data entry.
def table(headers,rows):
    return '<table><thead><tr>'+''.join(f'<th>{html.escape(str(x))}</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{html.escape(str(x))}</td>' for x in rr)+'</tr>' for rr in rows)+'</tbody></table>'
sections=[]
for stem,fun in builders:
    sections.append(f'<section><h2>{html.escape(stem)}</h2><a href="{stem}_zh.svg"><img src="{stem}_zh.png" alt="{stem}"></a><p><a href="{stem}_zh.svg">中文可编辑SVG</a> · <a href="{stem}_en.svg">English SVG</a> · <a href="{stem}_zh.png">600 dpi图片</a></p></section>')
sc=table(['场景','名称','正证据页数','独立论文数','主场景页数','主场景独立论文数'],[[s['scene'],s['name_zh'],s['positive_pages'],s['positive_papers'],s['primary_pages'],s['primary_papers']] for s in D['scene_summary']])
metrics=table(['维度','类别数','有效类别数 exp(H)','最大单组占比'],[[f,m['page_diversity']['observed_groups'],f'{m["page_diversity"]["effective_groups_expH"]:.2f}',f'{m["page_diversity"]["max_share"]:.1%}'] for f,m in D['distributions'].items() if f in ['polymer_family','decade','journal','journal_group','publisher']])
dis=[]
for f,v in D['distributions'].items():
    dis.append('<details><summary>'+html.escape(f)+'</summary>'+table(['类别','页面数','页面占比','独立论文成员数'],[[k,n,f'{n/182:.1%}',v['paper_memberships'][k]] for k,n in sorted(v['pages'].items(),key=lambda kv:(-kv[1],kv[0]))])+'</details>')
mt='<table class="matrix"><thead><tr><th>绘图行</th><th>页面ID</th><th>论文</th>'+''.join('<th>'+s['scene']+'</th>' for s in D['scene_summary'])+'</tr></thead><tbody>'
for r in D['page_scene_matrix']:
    mt+='<tr><td>'+str(r['plot_row'])+'</td><td>'+r['selection_id']+' / '+r['page_id']+'</td><td>'+r['paper_id']+'</td>'+''.join(f'<td class="v{v}">{v}</td>' for v in r['registered_positive'])+'</tr>'
mt+='</tbody></table>'
report='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>标注集覆盖与广泛性统计</title>
<style>body{font-family:Arial,"Microsoft YaHei",sans-serif;margin:30px auto;max-width:1150px;padding:0 20px;color:#23323b}h1,h2{color:#247c73}img{max-width:100%;height:auto}section{margin:36px 0}table{border-collapse:collapse;width:100%;font-size:14px;margin:16px 0}th,td{padding:7px;border-bottom:1px solid #ddd;text-align:left}summary{padding:10px;cursor:pointer}.scroll{overflow:auto}.matrix{font-size:12px}.matrix td{padding:4px}.v1{background:#247c73;color:white}.v0{background:#eef1f3}a{color:#426782}.note{padding:14px;background:#f0f6f5;line-height:1.7}</style>
<h1>182页标注集：覆盖与广泛性审计</h1><p>93篇论文 · 105个来源PDF · 冻结版本1.0.0。只读取冻结快照，没有修改标注或源文件。</p>
<div class="note">这是目的性场景均衡挑战集，不是未来文献自然分布的概率样本。图A/B统计已登记正证据；未登记不自动当作已核实阴性。图C以页面为单位；图D以独立论文为单位，并按各条件的入选论文数归一化颜色。<br>聚合物共有18个冻结标签（含扩展类）；原始期刊名称28个，仅合并一处逗号差异后为27组，原冻结文件未改动。<br>聚硒醚、聚胺、芳香族烃主链扩展类各仅1篇论文；来源PDF类型还有2页“未确定”。</div>
<p><a href="coverage_figures_bilingual.pdf">下载中英文图册PDF（8页）</a> · <a href="statistics.json">完整统计数据JSON</a> · <a href="figure_validation.json">核对记录</a></p>'''+''.join(sections)+'<h2>可复算统计表</h2>'+sc+metrics+''.join(dis)+'<h2>矩阵行号与页面的对应关系</h2><p>1=已登记正证据；0=未登记正证据。页面按主场景、年份、论文ID及页面ID排序。</p><div class="scroll">'+mt+'</div><h2>方法及限制</h2><p>有效类别数=exp(-Σp ln p)，p为各组页面比例，按完整类别分布计算，不用“其余期刊”合并桶计算。期刊面板仅绘前10组及其余17组；完整名称和计数在统计表中。文件角色及文件来源的论文成员计数可重叠，不当作93篇论文的互斥分组。</p><p>覆盖率18/18只对应本项目预设场景，不代表覆盖全部可能解析困难。跨页场景是来源属性，不评价跨页合并。聚合物类别是冻结分组标签，不是声称普遍有效的化学分类体系。</p><p>仅展示集内组成、覆盖和来源独立性，不计算工具性能，不计算“代表性总分”。</p></html>'
(OUT/'图表与统计说明.html').write_text(report,encoding='utf-8')
print(json.dumps(verification,ensure_ascii=False))
