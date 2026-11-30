"""Regressions for textbook topics, source tables and computed sample/key checks."""
from copy import deepcopy
from pathlib import Path
import re
import unittest
from data.week1 import WEEK
from model import read_week, markdown_table, Block
from render import task_html, student_body, inline, prose
from verify import verify_week
from build import audit_student_text, audit_student_layout

ROOT=Path(__file__).resolve().parents[2]


class DayFormatTests(unittest.TestCase):
    def setUp(self):
        self.week=read_week(ROOT/WEEK['source'],1)
        self.day=self.week.days[0]
        self.tasks={t.number:t for s in self.day.sections for t in s.blocks if t.kind=='task'}

    def test_theory_is_prose_with_six_indivisible_topics(self):
        section=next(s for s in self.day.sections if s.title.startswith('Теория'))
        self.assertEqual(len(section.blocks),7)
        self.assertTrue(all(b.kind=='theory' for b in section.blocks))
        from dataclasses import replace
        body=student_body(replace(self.week,days=[self.day]),WEEK)
        self.assertEqual(body.count('class="unit theory-unit"'),7)
        self.assertEqual(body.count('class="theory-topic"'),7)
        self.assertIn('<em>Прочитай внимательно',body)
        self.assertIn('<h3>Как называются числа.</h3>',body)
        self.assertIn('<figcaption>3 ряда по 5 точек: 3 · 5 = 15.</figcaption>',body)
        self.assertIn('data-min="2" data-max="6"',body)

    def test_tables_keep_empty_cells_examples_and_dot_arrays(self):
        for n in (2,4,5,7):
            markup=task_html(self.day,self.tasks[n],WEEK)
            source='\n'.join(line for line in self.tasks[n].text.splitlines() if line.startswith('|'))
            headers,rows=markdown_table(source)
            self.assertEqual(markup.count('class="answer-cell"'),sum(not c for row in rows for c in row))
            self.assertEqual(markup.count('scope="col"'),len(headers))
            self.assertEqual(markup.count('class="sample-row"'),1)
            self.assertEqual(markup.count('class="sample-label"'),1)
            self.assertNotIn('Ответ:',markup)
        drawing=task_html(self.day,self.tasks[2],WEEK)
        self.assertEqual(drawing.count('<circle'),3*5+4*7+6*3)
        self.assertNotIn('[ТОЧКИ',drawing)
        with self.assertRaises(ValueError):markdown_table('| A | B |\n|---|---|\n| 1 |')

    def test_samples_are_separate_and_every_labelled_blank_item_is_nowrap(self):
        for n,count in ((3,3),(6,2),(9,6),(12,3)):
            markup=task_html(self.day,self.tasks[n],WEEK)
            self.assertEqual(markup.count('data-nowrap="true"'),count)
            self.assertEqual(markup.count('class="worked-sample"'),int(n!=12))
        markup=task_html(self.day,self.tasks[10],WEEK)
        self.assertIn('<div class="solution"><b>Решение:</b>',markup)
        self.assertEqual(markup.count('<div></div>'),2)
        control=Block('task','Реши (16 пунктов, сетка 4 колонки). а) 8 · 7 б) 6 · 9',1)
        markup=task_html(self.day,control,{})
        self.assertIn('cols-4',markup)
        self.assertNotIn('сетка 4 колонки',markup)
        self.assertEqual(inline('___ · ___, ___ · ___').count('class="answer-expression"'),2)

    def test_service_text_is_removed_and_pdf_audit_rejects_leaks(self):
        task=Block('task','Реши (3 пропуска-строки на пункт). а) 8 · 7',1)
        self.assertNotIn('пропуска-строки',task_html(self.day,task,{}))
        for phrase in ('пропуска-строки','сетка 4 колонки','клетчатые места','на пункт)'):
            with self.assertRaises(ValueError):audit_student_text('Обычный текст '+phrase)
        task=Block('task','Реши (по 2 линии на пункт). а) 8 · 7',1)
        markup=task_html(self.day,task,{})
        self.assertNotIn('на пункт)',markup)
        self.assertEqual(markup.count('<div></div>'),2)

    def test_layout_inventory_rejects_missing_tables_or_examples(self):
        from dataclasses import replace
        single=replace(self.week,days=[self.day])
        checks={'tables':[{}]*5,'samples':[{}]*7,'theory_topics':[{}]*7}
        audit_student_layout(single,{'checks':checks})
        for kind in checks:
            broken=deepcopy(checks);broken[kind].pop()
            with self.assertRaises(ValueError):audit_student_layout(single,{'checks':broken})

    def test_wrong_table_answers_and_filled_examples_are_detected(self):
        cases=[(2,'answer','а) 4; 7;','а) 5; 7;'),
               (4,'answer','72 : 8 = 9','72 : 9 = 8'),
               (5,'answer','а) сумма','а) произведение'),
               (6,'answer','множители, произведение','слагаемые, сумма'),
               (7,'answer','2 · 18','2 · 17'),
               (10,'answer','150 р.','151 р.'),
               (11,'answer','3 · 12','3 · 13'),
               (2,'text','| 3 | 5 | 3 · 5 |','| 4 | 5 | 3 · 5 |'),
               (3,'text','4 · 5 = 20','4 · 5 = 21')]
        for n,field,old,new in cases:
            with self.subTest(task=n,field=field):
                week=deepcopy(self.week)
                task=next(t for s in week.days[0].sections for t in s.blocks if t.kind=='task' and t.number==n)
                self.assertIn(old,getattr(task,field))
                setattr(task,field,getattr(task,field).replace(old,new))
                answers,audit=verify_week(week,WEEK)
                self.assertTrue(any(r['day']==1 and r['task']==n for r in audit['discrepancies']))
                self.assertIn('⚠ Вычислено:',answers[(1,n)])


if __name__=='__main__':unittest.main()
