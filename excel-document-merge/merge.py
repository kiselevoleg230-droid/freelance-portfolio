"""Generate one DOCX and optionally PDF per validated Excel record."""
import argparse
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from docx import Document
from openpyxl import load_workbook

FIELDS = ('id','service','qty','unit_price','date')
TOKENS = re.compile(r'\{\{([a-z_]+)\}\}')
def money(n):
    return f'{n:,.2f}'.replace(',', ' ').replace('.', ',')+' ₽'

def load_records(path):
    book=load_workbook(path,read_only=True,data_only=False)
    try:
        if 'Заказы' not in book.sheetnames: raise ValueError('Нет листа Заказы')
        rows=book['Заказы'].iter_rows(values_only=True)
        if tuple(next(rows,())) != FIELDS: raise ValueError('Неверные заголовки')
        result=[];seen=set()
        for i,row in enumerate(rows,2):
            if all(x is None for x in row):continue
            try:
                if len(row)!=len(FIELDS) or any(x is None for x in row):raise ValueError('пропуск поля')
                ident,service,qty,price,when=row
                if any(isinstance(x,str) and x.startswith('=') for x in row):raise ValueError('формулы не допускаются')
                if not isinstance(ident,str) or not re.fullmatch(r'WS-[0-9]{3,8}',ident):raise ValueError('недопустимый ID')
                if ident in seen:raise ValueError('повтор ID')
                if not isinstance(service,str) or not 1<=len(service.strip())<=100 or any(c in service for c in '\n\r{}'):raise ValueError('недопустимое название услуги')
                if type(qty) is not int or not 1<=qty<=100000:raise ValueError('количество должно быть целым положительным')
                if isinstance(price,bool):raise ValueError('неверная цена')
                n=Decimal(str(price))
                if not n.is_finite() or not 0<n<=1000000 or n!=n.quantize(Decimal('0.01')):raise ValueError('неверная цена')
                if not isinstance(when,date):raise ValueError('дата должна быть датой Excel')
                seen.add(ident)
                result.append(dict(id=ident,service=service.strip(),qty=str(qty),unit_price=money(n),total=money(n*qty),date=when.strftime('%d.%m.%Y')))
            except (ValueError,TypeError,InvalidOperation) as e:
                raise ValueError(f'Строка {i}: {e}') from e
        if not result:raise ValueError('Нет записей')
        return result
    finally: book.close()

def iter_paragraphs(doc):
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
    for s in doc.sections:
        yield from s.header.paragraphs
        yield from s.footer.paragraphs

def render(template,rec,dest):
    doc=Document(template); found=set()
    for para in iter_paragraphs(doc):
        for run in para.runs:
            def sub(match):
                key=match.group(1)
                if key not in rec:raise ValueError('Неизвестное поле: '+key)
                found.add(key)
                return rec[key]
            if '{{' in run.text:run.text=TOKENS.sub(sub,run.text)
        if '{{' in para.text or '}}' in para.text:raise ValueError('Незаполненный маркер; держите маркер в одном текстовом фрагменте')
    if found!=set(rec):raise ValueError('Не все поля присутствуют в шаблоне')
    doc.save(dest)

def generate(sheet,template,out,pdf=False,converter=None):
    records=load_records(sheet)
    out=Path(out)
    if out.exists():raise FileExistsError('Папка результата уже существует; выберите новое имя')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'files';stage.mkdir()
        for rec in records:render(template,rec,stage/(rec['id']+'.docx'))
        if pdf:
            exe=converter or shutil.which('soffice') or shutil.which('libreoffice')
            if not exe:raise RuntimeError('Для PDF нужен LibreOffice')
            profile=(Path(tmp)/'lo_profile').resolve().as_uri()
            subprocess.run([exe,'-env:UserInstallation='+profile,'--headless','--convert-to','pdf','--outdir',str(stage),*[str(p) for p in sorted(stage.glob('*.docx'))]],check=True,timeout=120,capture_output=True)
            for rec in records:
                p=stage/(rec['id']+'.pdf')
                if not p.is_file() or p.stat().st_size==0:raise RuntimeError('Не создан PDF: '+rec['id'])
        stage.rename(out)
    return len(records)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('excel');p.add_argument('template');p.add_argument('out');p.add_argument('--pdf',action='store_true');p.add_argument('--converter')
    a=p.parse_args();print('Документов:',generate(a.excel,a.template,a.out,a.pdf,a.converter))
