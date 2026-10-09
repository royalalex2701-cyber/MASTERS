"""Six complementary coverage views; read-only frozen inputs; static publication graphics."""
from pathlib import Path
from collections import Counter, defaultdict
import sys,json,html,hashlib,math,textwrap,types
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap,to_rgb
from matplotlib.patches import Rectangle,PathPatch,Patch
from matplotlib.path import Path as MPath
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib import font_manager
from PIL import Image

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
sys.path.append(str(ROOT/'tmp/selection_dependencies'))
from scipy.cluster.hierarchy import linkage,leaves_list,dendrogram
from scipy.spatial.distance import pdist
oldpath=ROOT/'output/pdf/coverage_figures_v1/draw_figures.py'
old=types.ModuleType('shared_figure_styles')
old.__file__=str(oldpath)
# Reuse definitions only, without executing the previous report's authoring code.
exec(compile(oldpath.read_text(encoding='utf-8').split('\nbuilders=')[0],str(oldpath),'exec'),old.__dict__)
D=json.loads((OUT/'coverage_data.json').read_text(encoding='utf-8'))
rows=D['rows']; scenes=D['scenes']; S=[x['scene'] for x in scenes]
ARR=np.array([[int(r[s]) for s in S] for r in rows],dtype=np.uint8)
PALETTE=['#357C85','#6E92B4','#9A7961','#749871','#C59B4D','#946F98','#65A6A2','#AC7C83','#9B9C69','#607C9F','#B2A08D','#688E83','#9B87AA']
INK,GRAY,TEAL,BLUE,PALE=old.INK,old.GRAY,old.TEAL,old.BLUE,old.PALE
plt.rcParams.update({'font.size':8,'svg.fonttype':'none','pdf.fonttype':42,'axes.unicode_minus':False})
pubs=sorted({r['publisher'] for r in rows},key=lambda k:(-sum(r['publisher']==k for r in rows),k))
journals=sorted({r['journal_group'] for r in rows},key=lambda k:(-sum(r['journal_group']==k for r in rows),k))
PC={p:f'P{i+1:02}' for i,p in enumerate(pubs)};JC={j:f'J{i+1:02}' for i,j in enumerate(journals)}
PUBCOL={p:PALETTE[i] for i,p in enumerate(pubs)}
def L(lang,zh,en):return zh if lang=='zh' else en
def figbase(lang,w,h,title,sub):
    plt.rcParams['font.family']='Microsoft YaHei' if lang=='zh' else 'Arial'
    f=plt.figure(figsize=(w,h));f.text(.035,.974,title,fontsize=13,weight='bold',va='top')
    f.text(.035,.938,sub,fontsize=8.5,color=GRAY,va='top');return f
def note(f,t):f.text(.035,.022,t,fontsize=7.7,color=GRAY,va='bottom')
def shortpub(p):return {'American Chemical Society':'ACS','International Union of Crystallography':'IUCr',
    'Society of Fiber Science and Technology, Japan':'SFST Japan','Rockefeller University Press':'Rockefeller UP',
    'Canadian Science Publishing':'Canadian Sci.','The Royal Society':'Royal Society'}.get(p,p)
def names(lang):return [x['name_zh'] if lang=='zh' else old.NAMES[i] for i,x in enumerate(scenes)]
def simple(ax):
    for side in ['top','right','left']:ax.spines[side].set_visible(False)
    ax.tick_params(length=0);ax.set_axisbelow(True)

def alluvial(lang):
    f=figbase(lang,9.5,10.7,L(lang,'1  文献来源与主场景的联系','1  Source pathways and assigned primary scenarios'),
              L(lang,'年代 → 出版社 → 期刊 → 主场景；每条连接的总量均为182页','Decade → publisher → journal → primary scenario; each transition totals 182 pages'))
    ax=f.add_axes([.065,.25,.86,.63]);ax.set_xlim(-.03,1.13);ax.set_ylim(0,1.03);ax.axis('off')
    fields=['decade','publisher','journal_group','primary_scene'];xx=[0,.30,.65,1.0]
    cats=[sorted({r['decade'] for r in rows}),pubs,journals,S]
    pos={};scale=.70/182;bw=.018
    for i,(field,ks) in enumerate(zip(fields,cats)):
        gap=(.95-.70)/(len(ks)-1); y=.97
        ax.text(xx[i],1.015,L(lang,['年代','出版社','期刊','主场景'][i],['Decade','Publisher','Journal','Primary scene'][i]),fontsize=9,weight='bold',ha='left')
        for k in ks:
            n=sum(r[field]==k for r in rows); h=n*scale;y-=h;pos[i,k]=(y,y+h)
            color=PUBCOL[k] if field=='publisher' else (BLUE if i==0 else TEAL if i==3 else '#7A8E9A')
            ax.add_patch(Rectangle((xx[i],y),bw,h,fc=color,ec='none',zorder=3))
            label=k if field in ['decade','primary_scene'] else PC[k]+' '+shortpub(k) if i==1 else JC[k]
            ax.text(xx[i]+bw+.005,y+h/2,f'{label}  {n}',fontsize=7.1,va='center',ha='left',zorder=4)
            y-=gap
    links_dump=[]
    for i in range(3):
        counts=Counter((r[fields[i]],r[fields[i+1]]) for r in rows)
        offa={k:pos[i,k][0] for k in cats[i]};offb={k:pos[i+1,k][0] for k in cats[i+1]}
        for a in cats[i]:
            for b in cats[i+1]:
                n=counts.get((a,b),0)
                if not n:continue
                y0=offa[a];y1=offb[b];h=n*scale;offa[a]+=h;offb[b]+=h
                x0=xx[i]+bw;x1=xx[i+1];dx=(x1-x0)*.45
                verts=[(x0,y0),(x0+dx,y0),(x1-dx,y1),(x1,y1),(x1,y1+h),(x1-dx,y1+h),(x0+dx,y0+h),(x0,y0+h),(x0,y0)]
                path=MPath(verts,[MPath.MOVETO,MPath.CURVE4,MPath.CURVE4,MPath.CURVE4,MPath.LINETO,MPath.CURVE4,MPath.CURVE4,MPath.CURVE4,MPath.CLOSEPOLY])
                color=PUBCOL[b] if i==0 else PUBCOL[a] if i==1 else PUBCOL[next(r['publisher'] for r in rows if r['journal_group']==a)]
                ax.add_patch(PathPatch(path,fc=color,ec='none',alpha=.27,zorder=1))
                links_dump.append({'transition':i,'source':a,'target':b,'pages':n})
    f.text(.035,.21,L(lang,'期刊代码（完整名称与来源明细见浏览页）','Journal codes (full names and page-level records in browser report)'),fontsize=8.5,weight='bold')
    for i,j in enumerate(journals):
        c=i//9;k=i%9;name=old.JOUR.get(j,j)
        if len(name)>40:name=name[:37]+'...'
        f.text(.035+c*.325,.188-k*.017,f'{JC[j]}  {name}',fontsize=7.1,color=GRAY)
    note(f,L(lang,'主场景是互斥的选取配额标签，不代表该页只有一种场景；连接不表示因果。','Primary scene is one exclusive allocation label per page, not its only scenario. Links are not causal.'))
    return f

def upset_panel(f,lang,bottom,height,indices,topk,title):
    grouped=defaultdict(list)
    for r in rows:grouped[tuple(int(r[S[i]]) for i in indices)].append(r['selection_id'])
    combos=sorted(grouped.items(),key=lambda p:(-len(p[1]),p[0]))
    chosen=combos[:topk];m=len(chosen); covered=sum(len(v) for _,v in chosen)
    left=.32;right=.96; barbot=bottom+height*.70; matbot=bottom+.035; math=height*.55
    a=f.add_axes([left,barbot,right-left,height*.20]);b=f.add_axes([left,matbot,right-left,math])
    a.bar(range(m),[len(v) for _,v in chosen],color=BLUE,width=.7)
    for j,(_,ids) in enumerate(chosen):a.text(j,len(ids)+.15,str(len(ids)),ha='center',fontsize=7)
    a.set_xlim(-.6,m-.4);a.set_ylim(0,max(len(v) for _,v in chosen)*1.28);a.set_xticks([]);simple(a)
    a.set_ylabel(L(lang,'页数','Pages'),fontsize=8)
    b.set_xlim(-.6,m-.4);b.set_ylim(len(indices)-.5,-.5);b.set_xticks(range(m),[str(j+1) for j in range(m)],fontsize=7)
    labels=[S[i]+' '+names(lang)[i]+f' ({int(ARR[:,i].sum())})' for i in indices]
    b.set_yticks(range(len(indices)),labels,fontsize=7.2);simple(b)
    b.spines['bottom'].set_visible(False)
    for j,(bits,ids) in enumerate(chosen):
        b.scatter([j]*len(indices),range(len(indices)),s=12,c='#DDE3E7',zorder=2)
        active=[k for k,v in enumerate(bits) if v]
        if active:
            b.plot([j,j],[min(active),max(active)],color=TEAL,lw=1.1,zorder=3)
            b.scatter([j]*len(active),active,s=17,c=TEAL,zorder=4)
    f.text(.035,bottom+height*.96,title,fontsize=9.5,weight='bold')
    f.text(left,bottom-.006,L(lang,f'前{m}种组合：{covered}/182页；其余{len(combos)-m}种组合见完整数据表',
        f'Top {m} patterns: {covered}/182 pages; {len(combos)-m} others in complete data table'),fontsize=7.5,color=GRAY)
    return [{'bits':list(k),'pages':len(v),'selection_ids':v} for k,v in combos]

def upset(lang):
    f=figbase(lang,9.0,10.2,L(lang,'2  解析场景的共现组合','2  Co-occurring parsing-scenario profiles'),
              L(lang,'上：全部18项场景；下：8项重点困难场景投影','Top: all 18 scenarios; bottom: projection onto 8 demanding scenarios'))
    full=upset_panel(f,lang,.48,.43,list(range(18)),20,L(lang,'完整18位标签组合','Full 18-bit registered-label profiles'))
    focus=upset_panel(f,lang,.08,.34,[3,6,7,8,9,10,12,14],20,L(lang,'重点困难场景组合（其余标签不参与分组）','Demanding-scenario projection (other labels do not define these groups)'))
    D['focused_combinations']=focus
    note(f,L(lang,'深色点=已登记正证据；灰点=未登记正证据，并非证实不存在。组合不是独立论文数。','Dark dots: registered positives; gray dots: no registered evidence, not verified absence. Counts are pages.'))
    return f

Z=linkage(pdist(ARR.astype(bool),metric='jaccard'),method='average',optimal_ordering=True)
order=leaves_list(Z).tolist()
D['cluster_order']=[rows[i]['selection_id'] for i in order]
D['linkage']=Z.tolist()
D['clustering_parameters']={'metric':'Jaccard','linkage':'average','optimal_ordering':True,'rows':'sorted selection_id','input':'18 binary registered scene labels','hard_cluster_number':None}
def clustered(lang):
    f=figbase(lang,8.3,9,L(lang,'3  场景标签相似性的聚类排序矩阵','3  Cluster-ordered scenario-profile matrix'),
              L(lang,'182页；Jaccard距离、平均连接、最优叶序；不是图像视觉聚类','182 pages; Jaccard distance, average linkage, optimal leaf order; not image-embedding clusters'))
    den=f.add_axes([.04,.145,.19,.74]);dendrogram(Z,orientation='left',no_labels=True,ax=den,color_threshold=0,above_threshold_color='#7A8E9A')
    den.invert_yaxis();den.set_xlabel(L(lang,'标签距离','Profile distance'),fontsize=8);simple(den);den.set_yticks([])
    ax=f.add_axes([.24,.145,.53,.74]);ax.imshow(ARR[order],aspect='auto',interpolation='nearest',cmap=ListedColormap([PALE,TEAL]),vmin=0,vmax=1)
    ax.set_xticks(range(18),S,rotation=90,fontsize=8);ax.set_yticks([]);simple(ax)
    decs=sorted({r['decade'] for r in rows});decmap={k:i for i,k in enumerate(decs)}
    for x,field,ks,col,title in [(.785,'decade',decs,plt.colormaps['cividis'].resampled(len(decs)),L(lang,'年代','Decade')),
                 (.827,'publisher',pubs,ListedColormap(PALETTE),L(lang,'出版','Pub.')),
                 (.869,'document_origin',['scan','native','mixed','uncertain'],ListedColormap(['#849CAA','#3E8C80','#BFA875','#BBB5C2']),L(lang,'来源','Origin'))]:
        mp={k:i for i,k in enumerate(ks)};v=np.array([mp[rows[i][field]] for i in order])[:,None]
        bx=f.add_axes([x,.145,.024,.74]);bx.imshow(v,aspect='auto',interpolation='nearest',cmap=col,vmin=0,vmax=len(ks)-1)
        bx.set_xticks([]);bx.set_yticks([]);bx.set_title(title,fontsize=7.2,pad=7)
        for sp in bx.spines.values():sp.set_visible(False)
    f.text(.035,.093,L(lang,'侧条完整颜色对应、页面ID与排序见浏览页。未强行指定簇数。','Side-strip color keys, page IDs and ordering are in the browser report. No hard cluster count imposed.'),fontsize=8,color=GRAY)
    note(f,L(lang,'聚类揭示登记标签的相似与重复；空白不是已核实阴性，也不能证明未来分布的代表性。','Clusters reveal similarity/redundancy of registered profiles; blank cells are not verified negatives.'))
    return f

ATLAS_SCENES=['S01','S02','S04','S06','S08','S09','S11','S13']
atlas=[];used=set();usedpapers=set()
for s in ATLAS_SCENES:
    group=[];candidates=[r for r in rows if r[s]==1]
    for _ in range(3):
        available=[r for r in candidates if r['selection_id'] not in used and r['paper_id'] not in {p['paper_id'] for p in group}]
        assert available
        def criterion(r):
            a=np.array([int(r[t]) for t in S],bool)
            if not group:d=0
            else:
                d=min(1-np.logical_and(a,np.array([int(p[t]) for t in S],bool)).sum()/np.logical_or(a,np.array([int(p[t]) for t in S],bool)).sum() for p in group)
            return (-int(r['paper_id'] not in usedpapers),-d,r['selection_id'])
        chosen=min(available,key=criterion);group.append(chosen);used.add(chosen['selection_id']);usedpapers.add(chosen['paper_id'])
    atlas.append({'scene':s,'pages':[r['selection_id'] for r in group]})
D['atlas_groups']=atlas
for r in rows:
    im=Image.open(r['png_path']).convert('RGB');im.thumbnail((340,480),Image.Resampling.LANCZOS)
    (OUT/'thumbnails').mkdir(exist_ok=True);im.save(OUT/'thumbnails'/f"{r['selection_id']}.jpg",quality=88)
def page_atlas(lang):
    f=figbase(lang,9.1,11.0,L(lang,'4  真实页面的版面缩略图图谱','4  Atlas of real selected-page layouts'),
              L(lang,'8种场景 × 3页示例；每组来自不同论文；原图可在浏览页放大','8 scenarios × 3 examples from distinct papers within each group; full images linked in browser'))
    for g,entry in enumerate(atlas):
        rr=g//2;cc=g%2;x=.035+cc*.495;y=.895-rr*.205
        s=entry['scene'];idx=S.index(s)
        f.text(x,y,s+'  '+names(lang)[idx],fontsize=9.1,weight='bold',va='top')
        for k,pid in enumerate(entry['pages']):
            r=next(r for r in rows if r['selection_id']==pid)
            ax=f.add_axes([x+k*.153,y-.16,.14,.142]);im=Image.open(OUT/'thumbnails'/f'{pid}.jpg')
            ax.imshow(im);ax.set_xticks([]);ax.set_yticks([])
            for sp in ax.spines.values():sp.set_color('#D6DEE3');sp.set_linewidth(.45)
            f.text(x+k*.153,y-.174,f"{pid}  {r['paper_id']}  {r['year']}",fontsize=7.3,color=GRAY)
    note(f,L(lang,'示例按不同论文及标签差异确定性选择，用于直观展示，不是随机样本或完整覆盖证明。','Examples selected deterministically for distinct papers and profile diversity; illustrative, not a random sample.'))
    return f

def comparison(lang):
    n=D['counts']['comparable_selected_pages'];f=figbase(lang,9.2,10.2,L(lang,'5  候选语料库与选入页的构成对照','5  Original candidate pool versus selected-page composition'),
        L(lang,f'同一清点口径：986页候选库 vs 其中选入的{n}页（共同90篇）；补检3页单列',
          f'Same census: 986 candidate pages vs {n} selected pages from the same 90 papers; 3 added pages separate'))
    ax=f.add_axes([.36,.38,.59,.5]);yy=np.arange(18)
    cp=np.array([r['pool_positive']/986*100 for r in D['scene_comparison']]);sp=np.array([r['selected_same_census_positive']/n*100 for r in D['scene_comparison']])
    ax.hlines(yy,np.minimum(cp,sp),np.maximum(cp,sp),color='#CBD3D8',lw=1.2)
    ax.scatter(cp,yy,c='#8A959E',s=24,label=L(lang,'原始候选库','Original pool'),zorder=3)
    ax.scatter(sp,yy,c=TEAL,s=24,label=L(lang,'其中选入页','Selected from pool'),zorder=4)
    ax.set_yticks(yy,[s+' '+names(lang)[i] for i,s in enumerate(S)],fontsize=8);ax.invert_yaxis();ax.set_xlim(0,100)
    ax.set_xlabel(L(lang,'已登记正证据页面占比（%）','Registered-positive page share (%)'));simple(ax);ax.xaxis.grid(True,color='#E7EBEE',lw=.5)
    ax.legend(loc='upper right',fontsize=8,frameon=False)
    for k,(field,title) in enumerate([('decade',L(lang,'年代','Decade')),('document_origin',L(lang,'PDF文档来源','PDF origin')),('role',L(lang,'文档角色','Document role'))]):
        bx=f.add_axes([.055+k*.32,.12,.275,.19]);dat=D['metadata_comparison'][field];ks=sorted(dat['pool'])
        a=[dat['pool'].get(c,0)/986*100 for c in ks];b=[dat['selected_same_census'].get(c,0)/n*100 for c in ks]
        yy=np.arange(len(ks));bx.barh(yy-.15,a,height=.27,color='#AAB4BC');bx.barh(yy+.15,b,height=.27,color=TEAL)
        labs=[old.ORIG_ZH.get(c,c) if lang=='zh' else old.ORIG_EN.get(c,c) for c in ks] if field=='document_origin' else [old.ROLE_ZH.get(c,c) if lang=='zh' else old.ROLE_EN.get(c,c) for c in ks] if field=='role' else ks
        bx.set_yticks(yy,labs,fontsize=7.2);bx.invert_yaxis();bx.set_xlim(0,100 if field=='role' else 80 if field=='document_origin' else 40);simple(bx)
        bx.set_title(title,fontsize=9,loc='left');bx.set_xlabel('%',fontsize=8)
    f.text(.035,.057,L(lang,'共同179页的18项标签与候选库清点一致；新增T0181/T0182/T0184为后续补检，不混入上述比较。',
        'All 18 labels agree for the 179 common pages. Added T0181/T0182/T0184 are excluded from this comparison.'),fontsize=7.4,color=GRAY)
    note(f,L(lang,'对照揭示有目的的挑战场景富集，而非要求匹配候选库或未来文献的自然比例。','Comparison describes deliberate challenge enrichment, not a requirement to match natural or future proportions.'))
    return f

def squarify(vals,x,y,w,h):
    vals=list(vals);rects=[];remaining=sum(vals);area=w*h;vs=[v*area/remaining for v in vals]
    def worst(row,side):
        a=sum(row);return max(side*side*max(row)/(a*a),a*a/(side*side*min(row)))
    while vs:
        side=min(w,h);row=[vs.pop(0)]
        while vs and worst(row+[vs[0]],side)<=worst(row,side):row.append(vs.pop(0))
        area_row=sum(row)
        if w>=h:
            dx=area_row/h;yy=y
            for v in row:dy=v/dx;rects.append((x,yy,dx,dy));yy+=dy
            x+=dx;w-=dx
        else:
            dy=area_row/w;xx=x
            for v in row:dx=v/dy;rects.append((xx,y,dx,dy));xx+=dx
            y+=dy;h-=dy
    return rects

def treemap(lang):
    f=figbase(lang,9.2,8.8,L(lang,'6  出版社、期刊与论文的来源层级','6  Publisher, journal and paper source hierarchy'),
        L(lang,'外框=出版社；中框=期刊；最小矩形=论文；面积与选入页数成正比','Outer: publisher; inner: journal; smallest: paper; area proportional to selected pages'))
    ax=f.add_axes([.035,.23,.93,.66]);ax.set_xlim(0,100);ax.set_ylim(0,74);ax.axis('off')
    hs=sorted(D['hierarchy'],key=lambda p:(-p['pages'],p['publisher']))
    rectangles=squarify([p['pages'] for p in hs],0,0,100,74);dump=[]
    for p,(x,y,w,h) in zip(hs,rectangles):
        js=sorted(p['journals'],key=lambda j:(-j['pages'],j['journal']));color=PUBCOL[p['publisher']]
        jrs=squarify([j['pages'] for j in js],x,y,w,h)
        for j,(jx,jy,jw,jh) in zip(js,jrs):
            prs=squarify([a['pages'] for a in j['papers']],jx,jy,jw,jh)
            for a,(px,py,pw,ph) in zip(j['papers'],prs):
                rgb=np.array(to_rgb(color));rgb=rgb*.62+np.ones(3)*.38
                tile=Rectangle((px,py),pw,ph,fc=rgb,ec='white',lw=.5)
                ax.add_patch(tile)
                rotation=90 if pw<4 else 0
                tx=ax.text(px+pw/2,py+ph/2,a['paper_id']+f"\n{a['pages']}",fontsize=6.8,ha='center',va='center',color=INK,rotation=rotation,clip_on=True)
                tx.set_clip_path(tile)
                dump.append({'publisher':p['publisher'],'journal':j['journal'],**a,'rectangle':[px,py,pw,ph]})
            ax.add_patch(Rectangle((jx,jy),jw,jh,fc='none',ec=color,lw=1.1))
            ax.text(jx+.3,jy+jh-.45,JC[j['journal']],fontsize=7.5,va='top',weight='bold',color=INK,rotation=90 if jw<5 else 0,bbox={'facecolor':'white','edgecolor':'none','pad':1.2,'alpha':.92})
        ax.add_patch(Rectangle((x,y),w,h,fc='none',ec=INK,lw=1.5))
        ax.text(x+.5,y+.5,PC[p['publisher']],fontsize=8.5,weight='bold',va='bottom',bbox={'facecolor':'white','edgecolor':'none','pad':1.5})
    for i,p in enumerate(pubs):
        xx=.035+(i//7)*.47;yy=.188-(i%7)*.018
        f.text(xx,yy,f'{PC[p]}  {shortpub(p)}',fontsize=8,color=PUBCOL[p])
        f.text(xx+.325,yy,f"{sum(r['publisher']==p for r in rows)} / {len({r['paper_id'] for r in rows if r['publisher']==p})}",fontsize=8,color=GRAY)
    f.text(.77,.215,L(lang,'页数 / 论文数','Pages / papers'),fontsize=8,color=GRAY)
    note(f,L(lang,'27个规范化期刊组、13个出版社组、93篇论文；期刊完整名称及矩形数据见浏览页。','27 normalized journal groups, 13 publisher groups, 93 papers. Full names and tile data in browser report.'))
    D['treemap_rectangles']=dump
    return f

FUNCS=[('1_source_alluvial',alluvial),('2_scenario_upset',upset),('3_clustered_matrix',clustered),('4_layout_atlas',page_atlas),('5_pool_comparison',comparison),('6_source_treemap',treemap)]
with PdfPages(OUT/'coverage_views_bilingual.pdf') as pdf:
    for lang in ['zh','en']:
        for name,fn in FUNCS:
            f=fn(lang);f.savefig(OUT/f'{name}_{lang}.svg');f.savefig(OUT/f'{name}_{lang}.png',dpi=450)
            f.savefig(OUT/f'{name}_{lang}_preview.jpg',dpi=140);pdf.savefig(f);plt.close(f)
D['publisher_codes']=PC;D['journal_codes']=JC;D['publisher_colors']=PUBCOL
(OUT/'coverage_data.json').write_text(json.dumps(D,ensure_ascii=False,indent=2),encoding='utf-8')

titles=['来源与主场景联系','场景共现组合','聚类排序覆盖矩阵','真实版面缩略图','候选库与选入页对照','来源层级矩形树图']
descriptions=[
 '每条连接均计182页，最后一列只使用每页唯一的主场景分配，避免把多个附加场景重复计入。出版社和期刊以冻结元数据为准；完整路径不表达因果。',
 '上图为完整18项登记标签的精确组合，下图只在8项重点困难场景内分组。为保持清晰各显示最多20种组合，完整136种组合在下表，不丢弃其余页面。灰点表示没有登记正证据，不代表已证实阴性。',
 '这是基于18位场景标签的聚类，不是基于页面图像的视觉聚类。Jaccard距离、平均连接、最优叶序；不预设或宣传“多少个自然视觉簇”。行对应和完整侧条颜色键见下。',
 '每组3页来自不同论文。以不同论文优先、组内登记标签差异最大优先、selection_id破同分，确定性选择24个展示示例。并非随机抽样，也不能单靠24个缩略图证明全体覆盖。点击可看300dpi原图；下方另有全部182页。',
 '原始库90篇986页；其中179页被选入，覆盖这90篇。两组采用同一候选库清点口径，且179页所有标签与冻结标签一致。后补3篇各1页仅列出而不混进此对照。百分比是各自页数分母，不是未来文献的自然概率。',
 '面积计选入页数而不是论文数。出版社、期刊、论文三层均不重复归属；保留原始年代期刊名，仅合并已核对的逗号别名。框内论文ID及数字分别代表来源论文及贡献页数，来源分组表另同时报告独立论文数。']
def table(headers,rs):return '<table><thead><tr>'+''.join('<th>'+html.escape(str(x))+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>' for row in rs)+'</tbody></table>'
def thumb(r):
    return f'<a class="thumb" href="{html.escape(Path(r["png_path"]).as_uri())}" target="_blank"><img loading="lazy" src="thumbnails/{r["selection_id"]}.jpg"><span>{r["selection_id"]} · {r["paper_id"]} · {r["year"]}</span><small>{html.escape(r["all_scene_labels"])}</small></a>'
parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>覆盖广泛性的六种呈现</title><style>body{margin:0;background:#f4f6f7;color:#23323b;font:16px/1.65 "Microsoft YaHei",Arial}main{max-width:1350px;margin:auto;padding:28px}h1{font-size:27px}h2{font-size:22px}nav{display:flex;gap:12px;flex-wrap:wrap}a{color:#247c73}section{background:white;margin:24px 0;padding:25px;border:1px solid #dce4e8;border-radius:8px}.plot{width:100%;display:block;background:white}.links{display:flex;gap:20px;flex-wrap:wrap}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:7px;border-bottom:1px solid #e1e7ea;text-align:left}th{position:sticky;top:0;background:#edf2f3}.scroll{max-height:600px;overflow:auto}.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:15px}.thumb{display:flex;flex-direction:column;text-decoration:none;border:1px solid #dce4e8;padding:8px}.thumb img{height:250px;object-fit:contain;max-width:100%}.thumb small{font-size:11px}details{margin:16px 0}summary{cursor:pointer}p{max-width:1050px}.key{display:inline-block;width:14px;height:14px;margin-right:7px}</style><main><h1>覆盖广泛性的六种呈现</h1><p>冻结集：182页 / 93篇论文 / 18项预设场景。以下图只描述来源、覆盖与选取行为，不宣称标注准确率或未来总体代表性。原始冻结文件未修改。</p><nav>']
parts+=['<a href="#f'+str(i+1)+'">'+str(i+1)+' '+t+'</a>' for i,t in enumerate(titles)]
parts+=['</nav><p><a href="coverage_views_bilingual.pdf">下载中英文12页PDF合辑</a> · <a href="coverage_data.json">完整统计、排序、组合、来源与输入校验值</a> · <a href="../coverage_figures_v1/图表与统计说明.html">此前四张覆盖图</a></p>']
for i,(name,fn) in enumerate(FUNCS):
    parts.append(f'<section id="f{i+1}"><h2>{i+1}. {titles[i]}</h2><p>{descriptions[i]}</p><div class="links"><a href="{name}_zh.png">中文高清PNG</a><a href="{name}_zh.svg">中文SVG</a><a href="{name}_en.png">English PNG</a><a href="{name}_en.svg">English SVG</a></div><img class="plot" src="{name}_zh.svg"></section>')
parts.append('<section><h2>出版社与期刊代码</h2>'+table(['出版社代码','冻结出版社分组','页数','独立论文数'],[[PC[p],p,sum(r['publisher']==p for r in rows),len({r['paper_id'] for r in rows if r['publisher']==p})] for p in pubs])+table(['期刊代码','完整期刊名','页数','独立论文数'],[[JC[j],j,sum(r['journal_group']==j for r in rows),len({r['paper_id'] for r in rows if r['journal_group']==j})] for j in journals])+'</section>')
parts.append('<section><h2>聚类侧条颜色与页面顺序</h2><p>出版社颜色沿用来源图；年代采用cividis连续色阶由1940s至2020s。文档来源：扫描=#849CAA，原生=#3E8C80，混合=#BFA875，未确定=#BBB5C2。侧条不是用于计算聚类的变量。</p>')
parts.append('<div class="scroll">'+table(['顺序','页面ID','论文','年代','出版社代码','来源','场景'],[[k+1,rows[i]['selection_id'],rows[i]['paper_id'],rows[i]['decade'],PC[rows[i]['publisher']],rows[i]['document_origin'],rows[i]['all_scene_labels']] for k,i in enumerate(order)])+'</div></section>')
parts.append('<section><h2>全部136种登记标签组合</h2><div class="scroll">'+table(['组合排名','已登记场景','页数','页面ID'],[[i+1,';'.join(s for s,v in zip(S,c['bits']) if v),c['pages'],', '.join(c['selection_ids'])] for i,c in enumerate(D['combinations'])])+'</div></section>')
parts.append('<section><h2>对照图明细与补检页</h2>'+table(['场景','候选库阳性页 / 986','选入阳性页 / 179'],[[r['scene'],r['pool_positive'],r['selected_same_census_positive']] for r in D['scene_comparison']])+table(['补检页面','论文','年份','原始标签'],[[r['selection_id'],r['paper_id'],r['year'],r['all_scene_labels']] for r in rows if r['selection_id'] in D['extra_selection_ids']])+'</section>')
parts.append('<section><h2>缩略图图谱的24页示例</h2>')
for g in atlas:
    parts.append('<h3>'+g['scene']+' '+names('zh')[S.index(g['scene'])]+'</h3><div class="gallery">'+''.join(thumb(next(r for r in rows if r['selection_id']==pid)) for pid in g['pages'])+'</div>')
parts.append('</section><section><h2>全部182页真实页面</h2><p>按聚类后的场景标签相似性排序。点击缩略图在新标签页查看原始300dpi页面。</p><div class="gallery">'+''.join(thumb(rows[i]) for i in order)+'</div></section>')
parts.append('<section><h2>统计方法与复现</h2><p>输入路径和SHA256在coverage_data.json。图表由同目录prepare_data.py及draw_views.py生成。所有计数可从逐页冻结字段与候选库CSV重算；聚类顺序、链接表、树图矩形和缩略图选择ID均保存。场景定义沿用已冻结18项，不新增类别、不改变纳入标准。</p><p>原始候选库是规则清点加复杂场景复核，并不是逐元素金标。出版社是冻结的分析分组，不额外推断历史法律实体。聚类不证明真实版面视觉簇的数量。缩略图仅供展示；公开发布原始PDF/页面图像仍需处理版权。</p></section></main></html>')
(OUT/'覆盖广泛性六图说明.html').write_text(''.join(parts),encoding='utf-8')
changed=[p for p in D['source_hashes'] if hashlib.sha256(Path(p['path']).read_bytes()).hexdigest()!=p['sha256']]
assert not changed
assert sum(x['pages'] for x in D['combinations'])==182
assert sorted(D['cluster_order'])==sorted(r['selection_id'] for r in rows)
assert len(D['treemap_rectangles'])==93 and sum(x['pages'] for x in D['treemap_rectangles'])==182
areas=[(x['rectangle'][2]*x['rectangle'][3])/x['pages'] for x in D['treemap_rectangles']]
assert max(areas)-min(areas)<1e-8
validation={'status':'STATISTICAL_CHECKS_PASS','six_views':6,'languages':['zh','en'],'pdf_pages':12,
            'counts':D['counts'],'all_input_hashes_unchanged':True,'alluvial_transition_totals':[sum(x['pages'] for x in q['links']) for q in D['alluvial_links']],
            'upset_full_total':182,'cluster_order_unique_pages':182,'atlas_example_pages':len(used),
            'treemap_paper_tiles':93,'treemap_page_proportional_area_verified':True,'common_page_label_changes':len(D['label_changes_common_pages'])}
(OUT/'figure_validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(validation,ensure_ascii=False))
