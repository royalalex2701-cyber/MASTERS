"""Evidence-bound paper figure; reads the frozen release without changing it."""
from pathlib import Path
import hashlib
import json
import re
from xml.sax.saxutils import escape
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

ROOT = Path(r"D:/ProgramFiles/Desktop/文献检索")
RELEASE = ROOT / "交付文件/polycryst_pdf_benchmark_182_v1.0"
OUT = Path(__file__).resolve().parent
W, H = 510.23622, 493.0  # 180 mm wide; safe print margins on all sides
INK, MUTED, RULE = "#202C35", "#52616C", "#CBD3D8"
BLUE, TEAL, RUST = "#365F7D", "#247B75", "#A6583D"

def read(rel):
    return json.loads((RELEASE / rel).read_text(encoding="utf-8-sig"))

counts = read("metadata/FROZEN_COUNTS.json")
selection = read("provenance/selection_metrics_v1_1.json")
closure = read("provenance/human_review_closure_validation_v0_3.json")
validation = read("validation/DELIVERY_STATIC_VALIDATION.json")
input_validation = read("provenance/input_freeze_validation_v1_1.json")
status = read("RELEASE_STATUS.json")
census_path = ROOT / "outputs/pdf_parser_benchmark_v1/expanded_benchmark_v3/scenario_census_v1/90篇986页18项解析场景覆盖清点报告.md"
census_text = census_path.read_text(encoding="utf-8-sig")
assert "986" in census_text and "102" in census_text and "90" in census_text
assert counts["pages"] == 182 and counts["reviewed_annotation_blocks"] == 2471
assert sum(s["primary_pages"] for s in selection["scene_summary"]) == counts["pages"]
assert closure["open_focused_review_tasks"] == 0 and closure["incomplete_geometry"] == 0
assert input_validation["checks"]["pixel_identical_pdf_extraction_renderings"] == 182
assert validation["loader_validation"]["official_end2end_loaded_pages"] == 182
assert status["annotation_snapshot_frozen"] and not status["formal_metrics_run"]

pdfmetrics.registerFont(TTFont("Arial", "C:/Windows/Fonts/arial.ttf"))
pdfmetrics.registerFont(TTFont("ArialBold", "C:/Windows/Fonts/arialbd.ttf"))
pdfmetrics.registerFont(TTFont("ArialItalic", "C:/Windows/Fonts/ariali.ttf"))
pdf_path = OUT / "polycryst_annotation_workflow.pdf"
c = canvas.Canvas(str(pdf_path), pagesize=(W, H), pageCompression=1, invariant=1)
c.setTitle("Construction of a scene-balanced polymer-literature PDF annotation benchmark")
c.setAuthor("PolyCryst benchmark project")
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="{H/W*180:.3f}mm" viewBox="0 0 {W} {H}">',
       '<title>Construction of a scene-balanced PDF annotation benchmark</title>',
       '<desc>Database-led source curation and full-text eligibility, scenario-balanced page selection, AI-assisted human annotation, and a traceable frozen release. Counts are taken from the frozen local release. No tool performance is claimed.</desc>',
       f'<rect width="{W}" height="{H}" fill="white"/>']
text_bounds = []

def text(x, y, s, size=8.5, color=INK, weight="normal", anchor="start"):
    font = {"normal": "Arial", "bold": "ArialBold", "italic": "ArialItalic"}[weight]
    width = pdfmetrics.stringWidth(s, font, size)
    xx = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
    assert xx >= 0 and xx + width <= W, (s, xx, width)
    c.setFont(font, size)
    c.setFillColor(HexColor(color))
    c.drawString(xx, H - y, s)
    attrs = 'font-weight="700"' if weight == "bold" else 'font-style="italic"' if weight == "italic" else ''
    svg.append(f'<text x="{x:.3f}" y="{y:.3f}" font-family="Arial, Helvetica, sans-serif" font-size="{size}" fill="{color}" text-anchor="{anchor}" {attrs}>{escape(s)}</text>')
    text_bounds.append({"text": s, "x": xx, "y": y, "width": width, "size_pt": size})

def line(x1, y1, x2, y2, color=RULE, width=0.65):
    c.setStrokeColor(HexColor(color)); c.setLineWidth(width)
    c.line(x1, H - y1, x2, H - y2)
    svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"/>')

def rect(x, y, w, h, fill, stroke=None, width=0.7):
    c.setFillColor(HexColor(fill))
    if stroke:
        c.setStrokeColor(HexColor(stroke)); c.setLineWidth(width)
    c.rect(x, H-y-h, w, h, fill=1, stroke=int(stroke is not None))
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke or "none"}" stroke-width="{width}"/>')

def arrow(x1, y1, x2, y2, color=MUTED):
    line(x1, y1, x2, y2, color, 0.8)
    if y1 == y2:
        pts = [(x2, y2), (x2-4.5, y2-2.5), (x2-4.5, y2+2.5)]
    else:
        pts = [(x2, y2), (x2-2.5, y2-4.5), (x2+2.5, y2-4.5)]
    p = c.beginPath(); p.moveTo(pts[0][0], H-pts[0][1])
    for x,y in pts[1:]: p.lineTo(x,H-y)
    p.close(); c.setFillColor(HexColor(color)); c.drawPath(p,fill=1,stroke=0)
    svg.append(f'<polygon points="{" ".join(f"{x},{y}" for x,y in pts)}" fill="{color}"/>')

def heading(x,y,letter,label,color=BLUE):
    text(x,y,letter,12,color,"bold")
    text(x+17,y,label,11,INK,"bold")

# a. Evidence-bound literature corpus. No undocumented retrieval/exclusion counts.
heading(18, 24, "a", "Corpus construction")
text(18, 50, "Database-led retrieval", 9, INK, "bold")
text(18, 65, "OpenAlex + Crossref", 8.7, MUTED)
line(18,80,170,80)
text(18, 96, "Full-text eligibility", 9, INK, "bold")
text(18, 112, "Unit cell + explicit space group", 8.3)
text(18, 127, "+ numerical atomic coordinates", 8.3)
text(18, 142, "Matched to the same phase/model", 7.5, MUTED)
arrow(94,148,94,158)
text(18, 177, "90 papers", 17, BLUE, "bold")
text(18, 196, "102 source PDFs | 986 pages", 8.7)
text(18, 213, "Main text + PDF supplements", 8.4, MUTED)
arrow(177,177,195,177)

# b. A genuine primary-scene count plot, not a claim of balanced multi-labels.
heading(202, 24, "b", "Scenario-balanced selection")
text(202, 50, "18-scenario page-property audit", 9, INK, "bold")
text(202, 65, "10 or 11 pages per primary scenario", 8.7, MUTED)
step = 16.08
for i, scene in enumerate(selection["scene_summary"]):
    x = 209 + i * step
    n = scene["primary_pages"]
    h = n * 2.9
    rect(x-4.8, 121-h, 9.6, h, BLUE)
    text(x, 121-h-5, str(n), 7.5, INK, "normal", "middle")
    text(x, 134, scene["scene"], 7.5, MUTED, "normal", "middle")
line(202,121,492,121,width=0.45)
text(202, 155, "Page-level visual verification", 9, INK, "bold")
text(202, 172, "Diversity: polymer family, year, journal,", 8.5)
text(202, 186, "publisher and layout", 8.5)
text(202, 202, "Targeted supplementation for S04", 8.5, TEAL)
text(202, 220, "182 pages | 93 papers | 105 source PDFs", 10.5, BLUE, "bold")
line(18,233,492,233)
arrow(255,235,255,247)

# c. All pages reviewed by a human; AI pairing was limited to early batches.
heading(18, 267, "c", "AI-assisted annotation and human quality control", RUST)
cols = [(24,"AI preannotation",BLUE), (187,"Human correction",RUST), (355,"Focused adjudication",TEAL)]
for x,s,col in cols:
    line(x,281,x+132,281,col,1.8)
    text(x,298,s,9,col,"bold")
text(24,316,"OmniDocBench-guided schema",8.3)
text(24,330,"Boxes, content and reading order",8.3)
text(187,316,"Every page and block reviewed",8.3)
text(187,330,"Redraw, transcription and order",8.3)
text(355,316,f'{closure["focused_review_tasks"]} review items closed',8.3)
text(355,330,"No recorded items outstanding",8.3)
arrow(163,313,180,313)
arrow(332,313,347,313)
text(24,352,"2,471 blocks | 113 tables | 88 displayed formulas | 91 continuation links",9,INK,"bold")
line(18,365,492,365)
arrow(255,367,255,380)

# d. Data integrity and static load checks are distinguished from scoring.
heading(18,400,"d","Traceable, frozen data release",TEAL)
text(24,421,"182 single-page PDFs",9,TEAL,"bold")
text(202,421,"182 matched page images",9,TEAL,"bold")
text(380,421,"Version 1.0.0",9,TEAL,"bold")
text(24,437,"Original page content retained",8.3)
text(202,437,"300 dpi RGB; no enhancement",8.3)
text(380,437,"SHA-256 manifest",8.3)
text(24,456,"182/182 render-equivalence checks | 364 asset hashes | official-loader/static checks",8.3,MUTED)
text(18,474,"Page-level challenge set; natural-frequency representativeness is not claimed.",8,MUTED)

svg.append("</svg>")
c.showPage(); c.save()
(OUT / "polycryst_annotation_workflow.svg").write_text("\n".join(svg),encoding="utf-8")

caption_en = """Figure X. Construction of a scene-balanced PDF annotation benchmark for polymer crystal-structure literature. (a) Database-led retrieval using OpenAlex and Crossref and full-text eligibility checking produced a local source corpus of 90 papers, 102 PDF documents and 986 pages. Eligible studies supply unit-cell parameters, an explicit space group and numerical atomic coordinates for a matched phase/model; PDF supplementary materials are retained. (b) An 18-scenario page-property audit guided primary-scenario balancing, secondary diversity checks and visual verification. Targeted supplementation of the degraded-scan scenario (S04) produced 182 selected pages from 93 papers and 105 source PDFs, with 10 or 11 pages assigned to each primary scenario. (c) AI-generated annotations in an OmniDocBench-guided schema were corrected through human review of geometry, content and reading order, followed by focused adjudication. The reviewed annotation comprises 2,471 blocks, 113 tables, 88 displayed formulas and 91 continuation relations. (d) Source-preserving single-page PDFs, matched 300-dpi RGB images, versioned annotations and SHA-256 manifests form a frozen, traceable release. Render-equivalence and official-loader/static checks support integrity and input compatibility, not measured parser accuracy or full scoring-runtime certification."""
caption_zh = """图X. 聚合物晶体结构文献PDF解析挑战标注集的建立流程。a，通过OpenAlex/Crossref进行数据库主导检索，全文核验研究是否具有晶胞参数、明确空间群和数值原子坐标，建立90篇论文、102个PDF、986页的本地来源语料库，并保留PDF补充材料。b，以18项预设解析场景的页面属性审计为基础，按主场景均衡选页，同时考察聚合物类别、年份、期刊、出版社和版面多样性，进行选中页面的视觉复核，并针对受损扫描场景S04定向补充，最终得到93篇论文、105个来源PDF中的182页，每个主场景分配10或11页。c，AI预标注经人工逐页逐块修正标注框、内容与阅读顺序，并关闭集中复核事项；最终具有2471个标注块、113个表格、88个独立公式和91条续接关系。d，保持原始页内容不变的单页PDF、对应300 dpi RGB图像、版本化标注和SHA-256清单共同构成可追溯的冻结交付包。渲染等价性及官方加载器/静态检查说明文件完整性和输入兼容性，不代表解析工具准确率，也不代表评分运行环境已全面通过验证。"""
notes = """使用与表述边界
1. 主图是180 mm宽的全矢量图，英文字体Arial；SVG文字可编辑，PDF字体嵌入。图中最小文字为7.5 pt，建议按180 mm双栏宽度使用，不缩为单栏。
2. 10/11页的均衡指每页唯一分配的“主场景”，不指全部可重叠的场景标签分布。
3. 这是目的性、场景均衡挑战集，不是未来文献自然分布的概率样本。原始90篇仍全部覆盖；S04扩检新增3篇来源论文。最终来源跨1947-2023年、28种期刊、13家出版社。
4. AI预标注不是金标；早期批次有Codex与Kimi双源对照，后续批次以Kimi预标注进入人工审核。不能把全体182页描述为双模型独立标注、双盲评审或多专家一致性验证。
5. 127项关闭是复核事项的闭环计数，不是标注准确率或标注者间一致率。
6. S10、S17保留页面的跨页来源场景信息；当前任务是单页解析，不评价跨页表格合并或晶体学语义抽取。续接关系也不能仅凭“同一主题”建立。
7. 2471是原始审核标注块数；主版面评分视图是2387框（排除84个忽略框）。这两个计数不能混用。
8. 冻结的是本地数据和标注交付快照。实际模型推理、Oracle、CDM、完整正式评分尚未在此冻结包中完成；公开再分发版权也尚未全部清理。不得在论文中写“已公开发布”或“已通过全部评分验证”。
9. 本图未对原始冻结交付包做任何修改。图形采用独立绘制的矢量元素，没有复制出版商页面图像。
"""
scene_key = "\n18项场景编号（主图柱形图）\n" + "\n".join(f'{s["scene"]}：{s["name"]}；主场景页数 {s["primary_pages"]}' for s in selection["scene_summary"])
(OUT / "图注与使用说明.txt").write_text(caption_zh+"\n\nEnglish caption\n"+caption_en+"\n\n"+notes+scene_key,encoding="utf-8-sig")

paths = ["metadata/FROZEN_COUNTS.json", "provenance/selection_metrics_v1_1.json", "provenance/human_review_closure_validation_v0_3.json", "validation/DELIVERY_STATIC_VALIDATION.json", "provenance/input_freeze_validation_v1_1.json", "RELEASE_STATUS.json"]
evidence = {"release_id":status["release_id"],"figure_width_mm":180,"min_font_pt":7.5,
            "facts":{"counts":counts,"selection":selection,"review":closure,"validation":validation,"input_validation":input_validation},
            "sources":[{"path":str(RELEASE/p),"sha256":hashlib.sha256((RELEASE/p).read_bytes()).hexdigest()} for p in paths],
            "initial_corpus_source":{"path":str(census_path),"sha256":hashlib.sha256(census_path.read_bytes()).hexdigest()},
            "claims_excluded":["natural-population representativeness","all-page independent dual-model annotation","inter-annotator agreement","measured model performance","CDM runtime validation","public redistribution clearance"],
            "text_bounds":text_bounds}
(OUT / "figure_evidence.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"pdf":str(pdf_path),"svg":str(OUT/"polycryst_annotation_workflow.svg"),"text_items":len(text_bounds)},ensure_ascii=False))
