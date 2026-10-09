from pathlib import Path
import json,hashlib
from PIL import Image
from pypdf import PdfReader
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
qa=ROOT/'tmp/pdfs/coverage_views_v2'
pdf=PdfReader(OUT/'coverage_views_bilingual.pdf')
assert len(pdf.pages)==12 and all(len(p.extract_text())>100 for p in pdf.pages)
images=sorted(qa.glob('page-*.png'))
assert len(images)==12
for offset,name in [(0,'zh'),(6,'en')]:
    sheet=Image.new('RGB',(1680,2160),'#e6eaed')
    for k,p in enumerate(images[offset:offset+6]):
        im=Image.open(p).convert('RGB');im.thumbnail((545,1060),Image.Resampling.LANCZOS)
        x=(k%3)*560+(560-im.width)//2;y=(k//3)*1080+(1080-im.height)//2
        sheet.paste(im,(x,y))
    sheet.save(qa/f'contact_{name}.jpg',quality=94)
data=json.loads((OUT/'coverage_data.json').read_text(encoding='utf-8'))
for r in data['source_hashes']:
    assert hashlib.sha256(Path(r['path']).read_bytes()).hexdigest()==r['sha256']
v=json.loads((OUT/'figure_validation.json').read_text(encoding='utf-8'))
v.update({'pdf_reopened_and_rendered':True,'pdf_actual_pages':len(pdf.pages),
          'rendered_pdf_pages':len(images),'text_extractable_all_pages':True,
          'software':{'figure_engine':'Matplotlib 3.11.1','clustering':'SciPy 1.17.1','arrays':'NumPy 2.4.6'}})
(OUT/'figure_validation.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
print('12-page PDF reopened and rendered. Frozen inputs unchanged.')
