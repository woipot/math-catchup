"""Regressions covering all v3 days and independent table/sample verification."""
from copy import deepcopy
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET
from build import load_config
from model import read_week,task_table,Block
from render import inline,prose,task_html,student_body
from specials import special
from verify import verify_week

ROOT=Path(__file__).resolve().parents[2]


class FormatV3Tests(unittest.TestCase):
    def test_inventory_and_all_tasks_rendered(self):
        tasks=days=tables=0
        for n in range(1,5):
            config=load_config(ROOT/f'_src/december/data/week{n}.py')
            week=read_week(ROOT/config['source'],n)
            answers,audit=verify_week(week,config)
            self.assertEqual(audit['discrepancies'],[])
            body=student_body(week,config)
            source=[b for d in week.days for s in d.sections for b in s.blocks if b.kind=='task']
            self.assertEqual(body.count('data-task='),len(source))
            days+=len(week.days)+len(week.holidays)
            tasks+=len(source)+sum(b.kind=='task' for d in week.holidays for s in d.sections for b in s.blocks)
            tables+=sum(bool(task_table(b.text)) for b in source)
        self.assertEqual((days,tasks,tables),(28,185,12))

    def test_label_only_cell_is_an_answer_cell(self):
        table=task_table('| v | t | s |\n|---|---|---|\n| 50 (образец) | 3 | 150 |\n| б) | 3 | 210 |\n| в) 12 | | 60 |')
        self.assertEqual(table['rows'][1]['cells'],['','3','210'])
        self.assertEqual(table['rows'][1]['blanks'],[0])
        self.assertEqual(table['rows'][2]['blanks'],[1])
        self.assertEqual(table['rows'][0]['blanks'],[])

    def test_segments_have_proportional_bars_and_exact_difference(self):
        root=ET.fromstring(special('[ОТРЕЗКИ Петя: 20; Вася: 15 (на 5 меньше)]'))
        bars=root.findall('{http://www.w3.org/2000/svg}rect')
        self.assertEqual(float(bars[0].attrib['width'])/float(bars[1].attrib['width']),20/15)
        self.assertIn('M295.0 39 V31 H365 V39',ET.tostring(root,encoding='unicode'))
        self.assertIn('на 5 меньше',ET.tostring(root,encoding='unicode'))
        with self.assertRaises(ValueError):special('[ОТРЕЗКИ A: 0; B: 1]')

    def test_filled_diagrams_and_bonus_blank_series(self):
        text=prose('[ПРЯМОУГОЛЬНИК 7 × (10 + 2)] (заполненный: 70 и 14)')
        self.assertIn('70 + 14 = 84',text)
        self.assertNotIn('заполненный',text)
        series=inline('___ · ___, ___ · ___, ___ · ___')
        self.assertEqual(series.count('answer-series'),1)
        self.assertEqual(series.count('answer-expression'),3)

    def test_standalone_lines_follow_the_grid_and_are_not_duplicated(self):
        from model import Day
        task=Block('task','Реши. а) 2 + 3 б) 7 + 4\n[ЛИНИИ 2]',1)
        markup=task_html(Day(1,'Тема'),task,{'notebook':True})
        self.assertEqual(markup.count('writing-lines'),1)
        self.assertIn('</div><div class="writing-lines">',markup)
        task=Block('task','Реши. а) 2 + 3 [ЛИНИИ 2]',1)
        markup=task_html(Day(1,'Тема'),task,{'notebook':True,'task_layout':{(1,1):{'lines':2}}})
        self.assertEqual(markup.count('writing-lines'),1)

    def test_wrong_table_keys_and_filled_samples_fail(self):
        for n,day,number,field,old,new in [(4,2,4,'answer','б) 70','б) 71'),(4,3,6,'answer','2 · 2 · 3 · 7','4 · 3 · 7'),(3,1,2,'text','16 · 2 = 32','16 · 2 = 33'),(2,1,4,'answer','805','806')]:
            with self.subTest(week=n,day=day,task=number):
                config=load_config(ROOT/f'_src/december/data/week{n}.py');week=read_week(ROOT/config['source'],n)
                task=next(t for s in week.days[day-1].sections for t in s.blocks if t.kind=='task' and t.number==number)
                setattr(task,field,getattr(task,field).replace(old,new,1))
                _,audit=verify_week(week,config)
                self.assertTrue(any(r['day']==day and r['task']==number for r in audit['discrepancies']))


if __name__=='__main__':unittest.main()
