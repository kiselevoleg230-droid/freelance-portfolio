from datetime import date
from pathlib import Path
from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).parent
rows = [
 ('WS-001', 'Подготовка схемы процесса', 2, 750, date(2027,1,11)),
 ('WS-002', 'Анализ таблицы продаж', 1, 1500, date(2027,1,12)),
 ('WS-003', 'Оформление презентации', 3, 425.5, date(2027,1,14)),
 ('WS-004', 'Проверка структуры данных', 5, 385, date(2027,1,15)),
]
wb = Workbook()
ws = wb.active
ws.title = 'Заказы'
ws.append(['id','service','qty','unit_price','date'])
for row in rows: ws.append(row)
for cell in ws[1]:
    cell.fill = PatternFill('solid', fgColor='174A4D')
    cell.font = Font(color='FFFFFF', bold=True)
for i,w in enumerate([15,40,12,16,18],1): ws.column_dimensions[get_column_letter(i)].width=w
for cells in ws.iter_rows(min_row=2):
    cells[3].number_format = '#,##0.00'
    cells[4].number_format = 'dd.mm.yyyy'
    for c in cells: c.alignment = Alignment(vertical='center')
ws.freeze_panes='A2'
ws.auto_filter.ref=ws.dimensions
wb.save(ROOT/'demo_orders.xlsx')

d=Document()
sec=d.sections[0]
sec.page_width=Mm(210);sec.page_height=Mm(297)
sec.top_margin=Mm(22);sec.bottom_margin=Mm(22);sec.left_margin=Mm(22);sec.right_margin=Mm(22)
style=d.styles['Normal'];style.font.name='DejaVu Sans';style.font.size=Pt(11);style.font.color.rgb=RGBColor.from_string('263338')
style.paragraph_format.space_after=Pt(11)
def para(text,size=11,bold=False,color='263338',after=12,align=None):
    p=d.add_paragraph()
    p.paragraph_format.space_after=Pt(after)
    if align is not None:p.alignment=align
    r=p.add_run(text);r.bold=bold;r.font.name='DejaVu Sans';r.font.size=Pt(size);r.font.color.rgb=RGBColor.from_string(color)
    return p
para('МАСТЕРСКАЯ  /  ДЕМО', 12, True, '147D7A', 24)
para('Карточка заказа', 29, True, '174A4D', 6)
para('№ {{id}}   •   {{date}}', 14, False, '546D72', 28)
para('УСЛУГА',10,True,'147D7A',6)
para('{{service}}',19,True,'263338',26)
t=d.add_table(rows=2,cols=3)
t.autofit=False
for c,w in zip(t.columns,[50,65,51]): c.width=Mm(w)
for i,(a,b) in enumerate(zip(['Количество','Цена за единицу','Сумма'],['{{qty}}','{{unit_price}}','{{total}}'])):
    for row,text,fill,color in [(0,a,'174A4D','FFFFFF'),(1,b,'E6F3F0','174A4D')]:
        cell=t.cell(row,i);cell.width=Mm([50,65,51][i]);p=cell.paragraphs[0]
        p.paragraph_format.space_before=Pt(14);p.paragraph_format.space_after=Pt(14)
        r=p.add_run(text);r.bold=True;r.font.name='DejaVu Sans';r.font.size=Pt(10 if row==0 else 13);r.font.color.rgb=RGBColor.from_string(color)
        sh=OxmlElement('w:shd');sh.set(qn('w:fill'),fill);cell._tc.get_or_add_tcPr().append(sh)
para('Итого за заказ',11,True,'546D72',3)
para('{{total}}',24,True,'174A4D',26)
para('Демонстрационная карточка сформирована автоматически из одной строки Excel. Все сведения вымышлены. Не является счётом, актом или платёжным документом.',10,False,'546D72',5)
footer=sec.footer.paragraphs[0];r=footer.add_run('ДЕМО  /  EXCEL → WORD → PDF');r.font.name='DejaVu Sans';r.font.size=Pt(9);r.font.color.rgb=RGBColor.from_string('147D7A')
d.save(ROOT/'template.docx')
