"""Content and arithmetic regressions for weeks 2–4 and notebook algorithms."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET
from model import read_week,parts
from generators import generate
from specials import column,division
from verify import verify_week
from render import inline
from data.week2 import WEEK as W2
from data.week3 import WEEK as W3
from data.week4 import WEEK as W4

ROOT=Path(__file__).resolve().parents[2]


def load(config):
    return read_week(ROOT/config['source'],config['number'])


class NewWeekTests(unittest.TestCase):
    def test_complete_source_and_combined_control_key(self):
        for config in (W2,W3,W4):
            w=load(config);answers,audit=verify_week(w,config)
            tasks=[t for d in w.days for s in d.sections for t in s.blocks if t.kind=='task']
            self.assertEqual(len(answers),len(tasks));self.assertEqual(len(audit['exercises']),len(tasks))
            discrepancies=audit['discrepancies']
            self.assertEqual(discrepancies,[])
            for d in w.days:
                for sec in d.sections:
                    for t in sec.blocks:
                        if t.kind!='task':continue
                        labels=[k for k,_ in parts(t.text)[1]]
                        if labels and all(k.isdigit() for k in labels):self.assertEqual(labels,[k for k,_ in parts(t.answer)[1]])
        w=load(W4)
        self.assertEqual(len(w.holidays),len(re.findall(r'^## Каникулы, день ',w.source.read_text(),re.M)))
        hw=replace(w,days=w.holidays,holidays=[]);answers,audit=verify_week(hw,W4['holiday_config'])
        self.assertEqual(len(answers),sum(t.kind=='task' for d in hw.days for s in d.sections for t in s.blocks))
        self.assertEqual(audit['generated_examples'],sum(len(generate(tok)) for d in hw.days for sec in d.sections for t in sec.blocks for tok in re.findall(r'\[ГЕН[^\]]+\]',t.text)))
        self.assertEqual(audit['discrepancies'],[])

    def test_parts_ignore_parenthetical_numbers_and_filenames(self):
        self.assertEqual(len(parts('а) 7 (ост. 1); б) (30 − 10) : 5.')[1]),2)
        self.assertIn('Каникулы_ученик.pdf',inline('Каникулы_ученик.pdf'))
        self.assertIn('<sub>1</sub>',inline('v₁ + v₂'))
        self.assertIn('<sub>1</sub>',inline('v<sub>1</sub>'))

    def test_four_twos_parenthesized_solution_and_invalid_variants(self):
        for candidate in ('2 · 2 · 2 + 2 · 2', '2 + 2 + 2 + 2', '1 · 2 · 3 + 4'):
            with self.subTest(candidate=candidate):
                week=load(W4)
                task=next(t for s in week.days[4].sections for t in s.blocks if t.number==5)
                task.answer=task.answer.replace('(2 + 2 + 2) · 2',candidate)
                answers,audit=verify_week(week,W4)
                self.assertEqual([(r['day'],r['task']) for r in audit['discrepancies']],[(5,5)])
                self.assertIn('⚠',answers[(5,5)])

    def test_wrong_answers_are_computed_and_flagged(self):
        cases=[(W2,4,5,'7 (ост. 1)','7 (ост. 2)'),(W3,2,4,'(8 + 4) · 2','8 + (4 · 2)'),(W4,3,5,'2 · 2 · 3 · 3','2 · 2 · 3 · 5'),(W4,4,4,'5600','5601')]
        for config,d,n,old,new in cases:
            with self.subTest(week=config['number'],day=d,task=n):
                w=deepcopy(load(config));task=next(t for s in w.days[d-1].sections for t in s.blocks if t.kind=='task' and t.number==n)
                self.assertIn(old,task.answer);task.answer=task.answer.replace(old,new,1)
                answers,audit=verify_week(w,config)
                self.assertTrue(any(x['day']==d and x['task']==n for x in audit['discrepancies']));self.assertIn('⚠ Вычислено:',answers[(d,n)])

    def test_square_table_tree_and_score_fields(self):
        from render import task_html,student_body
        w=load(W3);d=w.days[2];t=next(t for s in d.sections for t in s.blocks if t.number==5)
        markup=task_html(d,t,W3)
        self.assertEqual(markup.count('<td></td>'),13);self.assertEqual(markup.count('square-sample'),2);self.assertIn('n<sup>2</sup>',markup)
        w=load(W4);d=w.days[2];t=next(t for s in d.sections for t in s.blocks if t.number==5)
        self.assertEqual(task_html(d,t,W4).count('class="writing-lines"'),len(parts(t.text)[1]))
        self.assertIn('Всего',student_body(w,W4));self.assertIn('/25',student_body(w,W4));self.assertNotIn('/26',student_body(w,W4))
        for config in (W2,W3):
            w=load(config)
            for d in w.days:
                for sec in d.sections:
                    for t in sec.blocks:
                        if t.kind=='task' and 'Правильно:' in t.text:
                            n=re.search(r'Правильно:.*?из (\d+)',t.text)[1]
                            self.assertIn('из '+n,task_html(d,t,config))

    def test_written_generators_contract(self):
        tokens=[]
        for config in (W2,W3):
            tokens+=re.findall(r'\[ГЕН[^\]]+\]',(ROOT/config['source']).read_text())
        for token in tokens:
            rows=generate(token)
            self.assertEqual(rows,generate(token))
            self.assertEqual(len(rows),len({(r['left'],r['op'],r['right']) for r in rows}))
            if '0 внутри' in token: self.assertTrue(any('0' in str(r['answer'])[1:-1] for r in rows))
            if 'трёхзначное с нулём в середине' in token:
                self.assertTrue(all(re.fullmatch(r'[1-9]0[1-9]',str(r['answer'])) and r['left']<10000 for r in rows))
            if 'b не кратно 10' in token: self.assertTrue(all(r['right']%10 for r in rows))
            if re.search(r'угол(?:ок|ка|ков)',token): self.assertTrue(all(r['answer']*r['right']==r['left'] for r in rows))

    def test_solved_division_trace_cells_and_space(self):
        for a,b in [(384,16),(816,4),(6120,12),(500,24),(1000,37),(7215,65)]:
            for filled in (False,True):
                markup=division(a,b,filled=filled,notebook=True)
                root=ET.fromstring(re.search(r'<svg.*?</svg>',markup)[0])
                width,height=map(int,(root.attrib['width'],root.attrib['height']))
                self.assertEqual(height,22*(2*len(str(a//b))+2)+1)
                for text in root.findall('{http://www.w3.org/2000/svg}text'):
                    x,y=float(text.attrib['x']),float(text.attrib['y'])
                    self.assertEqual((x-11)%22,0)
                    self.assertGreaterEqual(x,0)
                    self.assertLess(x,width)
                    self.assertLess(y,height)
                if filled:
                    texts=root.findall('{http://www.w3.org/2000/svg}text')
                    divider=(len(str(a))+1)*22
                    row=sorted((t for t in texts if t.attrib['y']=='38' and t.text.isdigit()),key=lambda t:float(t.attrib['x']))
                    product=''.join(t.text for t in row if float(t.attrib['x'])<divider)
                    quotient=''.join(t.text for t in row if float(t.attrib['x'])>divider)
                    end=next(i for i in range(1,len(str(a))+1) if int(str(a)[:i])>=b)
                    self.assertEqual(product,str(int(str(a)[:end])//b*b))
                    self.assertEqual(quotient,str(a//b))
        for a,op,b in [(478,'+',356),(702,'−',358),(47,'×',36),(347,'×',6)]:
            ET.fromstring(re.search(r'<svg.*?</svg>',column(a,op,b,True,True))[0])
        self.assertNotIn('_',column('___','+',1876,notebook=True))


if __name__=='__main__': unittest.main()
