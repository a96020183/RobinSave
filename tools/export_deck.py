"""Export the task-owned deck via native PowerPoint, then audit actual rendering."""
import json
import math
from pathlib import Path
import fitz
from PIL import Image,ImageDraw
import win32com.client

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'submission';PREVIEW=ROOT/'work'/'slides';PREVIEW.mkdir(parents=True,exist_ok=True)
app=win32com.client.DispatchEx('PowerPoint.Application')
overflow=[]
try:
    deck=app.Presentations.Open(str((OUT/'RobinSave_StageI_EN.pptx').resolve()),True,False,False)
    for i in range(1,deck.Slides.Count+1):
        slide=deck.Slides.Item(i)
        for j in range(1,slide.Shapes.Count+1):
            shape=slide.Shapes.Item(j)
            if shape.HasTextFrame and shape.TextFrame.HasText:
                tf=shape.TextFrame2;tr=tf.TextRange
                if tr.BoundHeight>shape.Height+3 or tr.BoundWidth>shape.Width+5:
                    overflow.append({'slide':i,'text':str(tr.Text)[:100],'bounds':[tr.BoundWidth,tr.BoundHeight],'box':[shape.Width,shape.Height]})
    deck.SaveAs(str((OUT/'RobinSave_StageI_EN.pdf').resolve()),32)
    deck.Export(str(PREVIEW.resolve()),'PNG',1280,720)
    deck.Close()
finally:app.Quit()
pdf=fitz.open(OUT/'RobinSave_StageI_EN.pdf');offpage=[];texts=[];thumbs=[]
# Some Office PDF exporters omit PPT hyperlink annotations. Preserve source access.
sources=json.loads((OUT/'sources.json').read_text(encoding='utf-8'))
for p in pdf:
    for src in sources:
        for rect in p.search_for(src['title']):
            p.insert_link({'kind':fitz.LINK_URI,'from':rect,'uri':src['url']})
pdf.saveIncr()
for i,p in enumerate(pdf):
    txt=p.get_text();texts.append({'slide':i+1,'chars':len(txt),'start':txt[:150]})
    for b in p.get_text('dict')['blocks']:
        for line in b.get('lines',[]):
            for s in line['spans']:
                x0,y0,x1,y1=s['bbox']
                if x0<-.5 or y0<-.5 or x1>p.rect.width+.5 or y1>p.rect.height+.5:offpage.append({'slide':i+1,'text':s['text'],'bbox':s['bbox']})
    pix=p.get_pixmap(matrix=fitz.Matrix(.40,.40),alpha=False)
    thumbs.append(Image.frombytes('RGB',(pix.width,pix.height),pix.samples))
w,h=thumbs[0].size;cols=4;rows=math.ceil(len(thumbs)/cols)
sheet=Image.new('RGB',(cols*(w+16)+16,rows*(h+26)+16),'#e8ece6');draw=ImageDraw.Draw(sheet)
for i,im in enumerate(thumbs):
    x=16+(i%cols)*(w+16);y=16+(i//cols)*(h+26);sheet.paste(im,(x,y));draw.text((x,y+h+4),str(i+1),fill='#18332f')
sheet.save(ROOT/'work'/'deck_contact_sheet.png')
appendix=sum(1 for p in pdf if 'APPENDIX' in p.get_text())
audit={'pdf_pages':len(pdf),'body_slides':len(pdf)-appendix,'appendix_slides':appendix,'ppt_text_overflows':overflow,'off_page_pdf_text':offpage,'slides':texts,'pdf_bytes':(OUT/'RobinSave_StageI_EN.pdf').stat().st_size,'source_links':sum(len(p.get_links()) for p in pdf)}
(ROOT/'evaluation'/'results'/'deck_render_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in audit.items() if k!='slides'},ensure_ascii=False,indent=2))
