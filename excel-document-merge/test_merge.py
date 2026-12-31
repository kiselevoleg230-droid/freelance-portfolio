import tempfile,unittest
from datetime import date
from pathlib import Path
from openpyxl import load_workbook
from docx import Document
from merge import load_records,generate,iter_paragraphs

ROOT=Path(__file__).parent
class MergeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def altered(self,cell,value):
        wb=load_workbook(ROOT/'demo_orders.xlsx');wb['Заказы'][cell]=value
        file=self.base/'test.xlsx';wb.save(file);wb.close();return file
    def test_records(self):
        rows=load_records(ROOT/'demo_orders.xlsx')
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[2]['total'],'1 276,50 ₽')
    def test_missing(self):
        with self.assertRaisesRegex(ValueError,'пропуск'):load_records(self.altered('B2',None))
    def test_traversal(self):
        with self.assertRaisesRegex(ValueError,'ID'):load_records(self.altered('A2','../../outside'))
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,'повтор'):load_records(self.altered('A3','WS-001'))
    def test_formula(self):
        with self.assertRaisesRegex(ValueError,'формул'):load_records(self.altered('D2','=1+1'))
    def test_bad_qty(self):
        with self.assertRaisesRegex(ValueError,'количество'):load_records(self.altered('C2',-1))
    def test_docx(self):
        out=self.base/'result'
        self.assertEqual(generate(ROOT/'demo_orders.xlsx',ROOT/'template.docx',out),4)
        for rec in load_records(ROOT/'demo_orders.xlsx'):
            doc=Document(out/(rec['id']+'.docx'))
            text='\n'.join(p.text for p in iter_paragraphs(doc))
            self.assertNotIn('{{',text)
            for value in rec.values():self.assertIn(value,text)
        with self.assertRaises(FileExistsError):generate(ROOT/'demo_orders.xlsx',ROOT/'template.docx',out)
    def test_bad_template(self):
        d=Document(ROOT/'template.docx');d.add_paragraph('{{unrecognized}}')
        bad=self.base/'bad.docx';d.save(bad);out=self.base/'result'
        with self.assertRaisesRegex(ValueError,'Неизвестное поле'):generate(ROOT/'demo_orders.xlsx',bad,out)
        self.assertFalse(out.exists())

if __name__=='__main__':unittest.main()
