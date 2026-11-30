"""V2 behavior checked offline against the protected source and public HTML."""
from datetime import date
from pathlib import Path
import re
import unittest
from jinja2 import Environment,FileSystemLoader,select_autoescape
from app.content import lookup,check,render_text,render_prose,holiday_date
from app.config import ROOT,CONTENT_ROOT
from app.lesson import lesson_sections,required_items
from app.answers import item_state

class V2Tests(unittest.TestCase):
    def test_source_schedule_and_explicit_dates(self):
        from app.content.engine.model import read_week
        for path in CONTENT_ROOT.glob('2026-12_*/*_содержание.md'):
            n=int(re.search(r'Неделя_(\d+)',path.name)[1]);w=read_week(path,n)
            start=int(re.search(r'Даты:\*\*\s*(\d+)',path.read_text())[1])
            for offset,d in enumerate(w.days):self.assertEqual(lookup()[0][f'2026-12-w{n}-d{d.number}'].date,date(2026,12,start+offset).isoformat())
            for d in w.holidays:
                self.assertEqual(lookup()[0][f'2026-12-w5-d{d.number}'].date,holiday_date(d.date_label,'2026-12',date(2000,1,1)).isoformat())
        self.assertEqual(holiday_date('Тема (24.12)','2026-12',date(2000,1,1)),date(2026,12,24))
        self.assertEqual(holiday_date('3 января — повторение','2026-12',date(2000,1,1)),date(2027,1,3))
    def test_bonus_required_items_and_collapse(self):
        env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape());env.filters['math']=render_text
        env.filters['prose']=render_prose
        for day in lookup()[0].values():
            bonus=[t for t in day.tasks if t.bonus];required=required_items(day)
            self.assertFalse(set(i.id for t in bonus for i in t.items)&set(i.id for i in required))
            for sec in lesson_sections(day):
                if not sec['bonus']:continue
                items=[i for t in bonus for i in t.items];states={i.id:item_state(i,[]) for i in items}
                template=env.from_string("{% from 'lesson_macros.html' import online_section with context %}{{online_section(s)}}")
                result=template.render(s=sec,block=0,states=states,photos=[])
                self.assertIn('<details class="bonus-block">',result);self.assertNotIn('<details class="bonus-block" open',result)
                self.assertIn('Бонус (необязательно)',result)
    def test_control_scope_and_no_keys(self):
        from app.content.engine.model import read_week
        for d in lookup()[0].values():
            if d.week==5:continue
            source=read_week(d.source,d.week).days[d.number-1]
            for sec in source.sections:
                for block in sec.blocks:
                    if block.kind!='task':continue
                    task=lookup()[1][d.id+'-t'+str(block.number)][1]
                    self.assertEqual(task.control,source.control or sec.control)
            self.assertEqual(d.control,source.control or any(s.control for s in source.sections))
        self.assertTrue(all(t.control for t in lookup()[0]['2026-12-w4-d4'].tasks))
        self.assertFalse(any(t.control for t in lookup()[0]['2026-12-w4-d5'].tasks))
    def test_power_fields_square_table_and_marking(self):
        task=lookup()[1]['2026-12-w3-d3-t2'][1]
        for item in task.items:
            self.assertEqual(item.fields,['Основание','Показатель']);self.assertTrue(check(item,item.expected));self.assertFalse(check(item,[item.expected[1],item.expected[0]]))
        squares=lookup()[1]['2026-12-w3-d3-t5'][1]
        self.assertEqual([i.expected for i in squares.items],[[str(n*n)] for n in range(3,16)])
        self.assertTrue(squares.squares)
        ordinary=lookup()[1]['2026-12-w3-d3-t3'][1]
        self.assertTrue(all(len(i.fields)==1 for i in ordinary.items))
    def test_all_source_table_blocks_have_at_least_half_division(self):
        from app.content.engine.generators import generate
        for path in CONTENT_ROOT.glob('2026-12_*/*_содержание.md'):
            for token in re.findall(r'\[ГЕН ТАБЛИЦА[^\]]+\]',path.read_text()):
                rows=generate(token);self.assertGreaterEqual(sum(r['op']==':' for r in rows),len(rows)/2)

    def test_typography_and_corrected_four_twos(self):
        result=render_text('2³, 2¹⁰, v<sub>1</sub> <script>alert(1)</script>')
        self.assertIn('2<sup>3</sup>',result);self.assertIn('2<sup>10</sup>',result);self.assertIn('v<sub>1</sub>',result);self.assertNotIn('<script>',result)
        self.assertIn('square-grid',render_text('[КЛЕТКИ 3×3]'))
        task=lookup()[1]['2026-12-w4-d5-t5'][1]
        self.assertTrue(task.items)
        for item in task.items:
            self.assertNotIn('⚠',item.key)
            self.assertEqual(item.kind,'manual')
            candidate=re.split(r'\s+\((?:или|например)\b',item.key,maxsplit=1)[0]
            self.assertEqual(re.findall(r'\d+',candidate),['2']*4)
if __name__=='__main__':unittest.main()
