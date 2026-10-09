from pathlib import Path
import json
from xml.sax.saxutils import escape
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import toColor as HexColor

OUT = Path(__file__).resolve().parent
W,H = 510.23622,205
INK,GRAY,BLUE,TEAL = '#24323B','#576771','#426782','#247C73'
pdfmetrics.registerFont(TTFont('Arial','C:/Windows/Fonts/arial.ttf'))
pdfmetrics.registerFont(TTFont('ArialBold','C:/Windows/Fonts/arialbd.ttf'))
pdfmetrics.registerFont(TTFont('YaHei','C:/Windows/Fonts/msyh.ttc',subfontIndex=0))
pdfmetrics.registerFont(TTFont('YaHeiBold','C:/Windows/Fonts/msyhbd.ttc',subfontIndex=0))

def build(lang):
    stem=OUT/f'selection_workflow_{lang}'
    c=Canvas(str(stem.with_suffix('.pdf')),pagesize=(W,H),pageCompression=1,invariant=1)
    c.setTitle('Evidence-based selection of a PDF annotation challenge set')
    c.setAuthor('PolyCryst benchmark project')
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="{H/W*180:.3f}mm" viewBox="0 0 {W} {H}">',
         '<title>Evidence-based selection workflow</title>',
         '<desc>Curate literature, define and audit parsing scenarios, balance scenes and diversify sources, visually verify coverage and fill gaps, then annotate, review and freeze. Small document and matrix shapes are schematic, not measured data.</desc>',
         f'<rect width="{W}" height="{H}" fill="white"/>']

    def line(x1,y1,x2,y2,col=GRAY,lw=.8):
        c.setLineWidth(lw);c.setStrokeColor(HexColor(col));c.line(x1,H-y1,x2,H-y2)
        svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{lw}"/>')
    def rect(x,y,w,h,fill='white',stroke=None,lw=.8):
        c.setFillColor(HexColor(fill))
        if stroke:c.setStrokeColor(HexColor(stroke));c.setLineWidth(lw)
        c.rect(x,H-y-h,w,h,fill=1,stroke=int(stroke is not None))
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke or "none"}" stroke-width="{lw}"/>')
    def text(x,y,s,size=8.5,col=INK,bold=False):
        font=('YaHei' if lang=='zh' else 'Arial')+('Bold' if bold else '')
        width=pdfmetrics.stringWidth(s,font,size)
        assert x-width/2>=5 and x+width/2<=W-5,(s,width)
        c.setFont(font,size);c.setFillColor(HexColor(col));c.drawCentredString(x,H-y,s)
        family='Microsoft YaHei, sans-serif' if lang=='zh' else 'Arial, Helvetica, sans-serif'
        svg.append(f'<text x="{x}" y="{y}" text-anchor="middle" font-family="{family}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{col}">{escape(s)}</text>')
    def circle(x,y,r,fill='white',col=BLUE):
        c.setFillColor(HexColor(fill));c.setStrokeColor(HexColor(col));c.setLineWidth(.9);c.circle(x,H-y,r,fill=1,stroke=1)
        svg.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{col}" stroke-width=".9"/>')
    def arrow(x1,y1,x2,y2,col=GRAY):
        line(x1,y1,x2,y2,col,.9)
        import math
        a=math.atan2(y2-y1,x2-x1)
        for da in [-.48,.48]:
            line(x2,y2,x2-4*math.cos(a+da),y2-4*math.sin(a+da),col,.9)
    def page(x,y,w=28,h=37,col=BLUE,kind='text'):
        rect(x,y,w,h,'white',col,.9)
        if kind=='text':
            for j,ww in enumerate([w-9,w-8,w-11,w-8]):
                yy=y+h*(.24+j*.17)
                line(x+4,yy,x+ww,yy,col,.65)
        elif kind=='columns':
            for j in range(4):
                line(x+3,y+7+j*5,x+w/2-2,y+7+j*5,col,.6)
                line(x+w/2+2,y+7+j*5,x+w-3,y+7+j*5,col,.6)
        elif kind=='table':
            for j in range(4):line(x+3,y+6+j*5,x+w-3,y+6+j*5,col,.6)
            for j in range(3):line(x+3+j*(w-6)/2,y+6,x+3+j*(w-6)/2,y+21,col,.6)
        elif kind=='figure':
            rect(x+4,y+h*.2,w-8,h*.32,'#E8F0F4',None)
            line(x+4,y+h*.74,x+w-4,y+h*.74,col,.6)
            line(x+4,y+h*.90,x+w-7,y+h*.90,col,.6)
    # Selection is the central visual emphasis; downstream annotation is one step.
    rect(106,29,299,170,'#F0F6F5')
    text(255,18,'选集依据' if lang=='zh' else 'Selection rationale',10,TEAL,True)
    line(118,30,393,30,TEAL,.7)
    centers=[55,155,255,355,455]
    # Source curation: verified documents, not a new numerical eligibility claim.
    page(35,58,28,37)
    page(43,50,28,37)
    line(50,80,54,84,TEAL,1.2);line(54,84,65,73,TEAL,1.2)
    # Page-by-attribute matrix: page glyphs mark rows; columns encode attributes.
    # All marks are schematic, deliberately not empirical observations.
    for r in range(4):
        rect(124,44+r*8.4,6,6,'white',TEAL,.5)
        line(125.5,46+r*8.4,128.5,46+r*8.4,TEAL,.35)
        line(125.5,48+r*8.4,127.5,48+r*8.4,TEAL,.35)
        for cc in range(4):
            fill=TEAL if (r+cc)%3==0 else '#D4E5E1'
            rect(136+cc*9.5,44+r*8.4,7,6,fill)
    # Visual layout audit: one-column, two-column and table pages, inspected visually.
    page(121,80,18,25,TEAL,'text')
    page(145,80,18,25,TEAL,'columns')
    page(169,80,18,25,TEAL,'table')
    circle(182,101,6.5,'white',TEAL)
    # Inside the lens, a small detected layout block; not a validity/accuracy score.
    rect(179,98,6,4,'#D4E5E1',TEAL,.5)
    line(186.5,106,192,111,TEAL,1)
    # Diverse source-page types schematic.
    page(231,48,20,25,TEAL,'columns');page(259,48,20,25,TEAL,'text')
    page(231,77,20,25,TEAL,'table');page(259,77,20,25,TEAL,'figure')
    # Visual verification and evidence-backed inclusion.
    page(337,51,28,37,TEAL)
    circle(366,79,11,'white',TEAL)
    line(373,87,381,96,TEAL,1.5)
    line(360,80,364,84,TEAL,1.2);line(364,84,372,74,TEAL,1.2)
    # Human-reviewed annotations and frozen version.
    page(440,50,29,40)
    rect(444,57,20,6,'#EFF4F7',BLUE,.7)
    rect(444,69,8,13,'#EFF4F7',BLUE,.7)
    rect(455,69,9,13,'#EFF4F7',BLUE,.7)
    circle(472,86,8,'white',TEAL)
    line(468,86,471,89,TEAL,1);line(471,89,477,82,TEAL,1)
    for x in [87,187,287,387]:arrow(x,75,x+17,75)
    if lang=='zh':
        headings=[['文献来源核验'],['解析场景定义'],['均衡多样选页'],['覆盖视觉复核'],['标注复核冻结']]
        subtitles=[['数据库检索','资料核验'],[],['场景均衡','来源多样'],['逐页确认','缺口补检'],['AI预标注','人工校正']]
    else:
        headings=[['Literature','curation'],['Scenario','profiling'],['Balanced','page selection'],['Coverage','verification'],['Annotation','and freeze']]
        subtitles=[['Database retrieval','Source verification'],[],['Scene balance','Source diversity'],['Visual review','Gap identification'],['AI draft annotations','Human correction']]
    for x,heads,subs in zip(centers,headings,subtitles):
        for j,s in enumerate(heads):text(x,118+j*12,s,10 if lang=='zh' else 9.5,TEAL if 110<x<400 else BLUE,True)
        for j,s in enumerate(subs):text(x,147+j*12,s,8.2,GRAY)
    # Explicit feedback loop: coverage failure leads to targeted supplementation/reselection.
    line(355,163,355,172,TEAL,.7);arrow(355,172,255,172,TEAL)
    text(305,185,'定向补缺' if lang=='zh' else 'Targeted gap filling',7.8,TEAL)
    # Source diversity is the only additional detail retained.
    # This is a descriptor of purposeful sampling, not prevalence weighting.
    # Put below the figure, separate from nodes and the feedback path.
    c.showPage();c.save();svg.append('</svg>')
    stem.with_suffix('.svg').write_text('\n'.join(svg),encoding='utf-8')

for lang in ['zh','en']:build(lang)
notes='''精简流程图说明
核心链路：文献来源核验 → 解析场景定义及审计 → 场景均衡与来源多样性选页 → 视觉复核及定向补缺 → 标注、人工校正与冻结。
代表性：覆盖预设解析挑战及不同来源/版式；来源多样性包括聚合物类别、年代、期刊、出版社和版式。
科学性：先明确场景和选择规则，以页面属性矩阵与原页视觉证据选取，并记录剔除、替换和定向补检；并非凭主观挑选“看起来复杂”的页面。
边界：属于目的性场景均衡挑战集，不主张真实文献自然分布代表性，不主张全部182页为独立双模型/双专家标注。
第二步中，上方为“页面×解析属性”矩阵（行旁的小页面代表页面），下方为单栏、双栏及表格版式的对照与视觉审计。两行原文字已改为图形。
图中纸张和矩阵为流程示意图形，不是数据量或实测矩阵的编码。旧版图稿保留，不修改冻结数据。
本图将“场景定义及页面审计”合并在一个流程步骤中，不能据此声称预设场景是通过无监督聚类自动推导得到。
中文图用于审阅，英文图用于论文。按180 mm宽度使用，字体嵌入，所有元素均为矢量。
'''
(OUT/'简图说明.txt').write_text(notes,encoding='utf-8-sig')
print('Created Chinese and English simplified workflow figures.')
