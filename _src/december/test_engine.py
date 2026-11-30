"""Source-driven v2 content, arithmetic and renderer acceptance tests."""
from copy import deepcopy
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET
from data.week1 import WEEK
from generators import generate
from model import read_week,parts,Block
from specials import column,division,dots,rectangle,special
from verify import calc,question_value,verify_week
from render import task_html,inline,student_body,answers_body
ROOT=Path(__file__).resolve().parents[2]

class EngineTests(unittest.TestCase):
    def setUp(self):self.week=read_week(ROOT/WEEK['source'],1)
    def test_complete_source(self):
        text=(ROOT/WEEK['source']).read_text()
        self.assertEqual(sum(b.kind=='task' for d in self.week.days for s in d.sections for b in s.blocks),len(re.findall(r'^\*\*\d+\.\*\*',text,re.M)))
        self.assertTrue(all(d.tutor for d in self.week.days))
    def test_parts_do_not_split_diagrams(self):
        self.assertEqual([p[0] for p in parts('а) [ПРЯМОУГОЛЬНИК 6 × (10 + 4)] б) [ТОЧКИ 3×5]')[1]],['а','б'])
    def test_arithmetic_and_unknowns(self):
        for expression,value in [('8 + 8 + 8 = ___ · ___ = ___',24),('63 : __ = 9',7),('__ : 7 = 8',56),('6 · 1,5',9),('56 000 : 1000',56),('(2 · 3)²',36),('2¹⁰',1024)]:self.assertEqual(question_value(expression),value)
        with self.assertRaises(ValueError):calc("__import__('os')")
    def test_generator_contract(self):
        for count in (1,8,15,16,24):
            token=f'[ГЕН ТАБЛИЦА {count}, seed 1401, упор 6–9]';rows=generate(token)
            self.assertEqual(rows,generate(token));self.assertEqual(len({(r['left'],r['op'],r['right']) for r in rows}),count)
            self.assertGreaterEqual(sum(r['op']==':' for r in rows),count/2)
            self.assertGreaterEqual(sum(max(r['factors'])>=6 for r in rows),count*.8)
            self.assertTrue(all(2<=v<=9 for r in rows for v in r['factors']))
    def test_all_given_answers(self):
        answers,audit=verify_week(self.week,WEEK)
        tasks=[t for d in self.week.days for s in d.sections for t in s.blocks if t.kind=='task']
        self.assertEqual(audit['discrepancies'],[]);self.assertEqual(len(answers),len(tasks));self.assertEqual(len(audit['exercises']),len(tasks))
        self.assertEqual(audit['generated_examples'],sum(len(generate(tok)) for t in tasks for tok in re.findall(r'\[ГЕН[^\]]+\]',t.text)))
    def test_wrong_answer_is_computed_and_flagged(self):
        mutations=[(2,6,'а) 450;','а) 451;'),(3,4,'70 + 21 = 91','70 + 22 = 91'),(5,3,'9 л','10 л'),(2,9,'неверно, 2000','верно, 2000')]
        for day,num,before,after in mutations:
            with self.subTest(day=day,task=num):
                week=deepcopy(self.week);task=next(b for s in week.days[day-1].sections for b in s.blocks if b.number==num)
                self.assertIn(before,task.answer);task.answer=task.answer.replace(before,after)
                answers,audit=verify_week(week,WEEK)
                self.assertTrue(any(d['day']==day and d['task']==num for d in audit['discrepancies']));self.assertIn('⚠ Вычислено:',answers[(day,num)])
    def test_svg_xml_and_new_grid(self):
        for drawing in (column(247,'+',58),column(803,'−',467),column(48,'×',26),division(12348,12),dots(6,3),rectangle(7,10,2),special('[КЛЕТКИ 3×3]')):
            for markup in re.findall(r'<svg.*?</svg>',drawing):ET.fromstring(markup)
        grid=ET.fromstring(special('[КЛЕТКИ 3×3]'));self.assertEqual(len(grid.findall('.//{http://www.w3.org/2000/svg}path')),8)
        with self.assertRaises(ValueError):division(15,0)
    def test_dot_captions_have_two_lines(self):
        d=self.week.days[0];t=Block('task','Сколько точек? а) [ТОЧКИ 4×7] б) [ТОЧКИ 6×3]',2);n=len(parts(t.text)[1]);markup=task_html(d,t,WEEK)
        self.assertEqual(markup.count('class="dot-response-line"'),n*2);self.assertEqual(markup.count('Поверни лист:'),n)
    def test_bonus_and_typography(self):
        self.assertIn('<sup>10</sup>',inline('2¹⁰'));self.assertIn('v<sub>1</sub>',inline('v<sub>1</sub>'))
        self.assertNotIn('<script>',inline('<script>'))
        answers,audit=verify_week(self.week,WEEK)
        self.assertEqual(answers_body(self.week,WEEK,answers).count('class="answer-bonus"'),sum(s.bonus for d in self.week.days for s in d.sections))
        self.assertEqual(student_body(self.week,WEEK).count('class="unit bonus"'),sum(s.bonus for d in self.week.days for s in d.sections))
    def test_only_table_generators_have_timer(self):
        for source in sorted((ROOT/'2026-12_Декабрь').glob('Неделя_*_содержание.md')):
            w=read_week(source,int(re.search(r'Неделя_(\d+)',source.name)[1]))
            for d in w.days+w.holidays:
                for s in d.sections:
                    for t in s.blocks:
                        if t.kind=='task' and '[ГЕН' in t.text:self.assertEqual('class="timer"' in task_html(d,t,{}),'[ГЕН ТАБЛИЦА' in t.text)
if __name__=='__main__':unittest.main()
