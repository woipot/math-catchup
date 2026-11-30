"""Also runnable offline: python -m unittest tests.test_content -v."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unittest
from app.content import lookup, catalog, check, normalize, Item, arithmetic
from app.config import CONTENT_ROOT, ROOT

class ContentTests(unittest.TestCase):
    def test_all_weeks_and_holidays_counts(self):
        days,tasks,items=lookup()
        days={k:d for k,d in days.items() if d.month=='2026-12'}
        tasks={k:(d,t) for k,(d,t) in tasks.items() if d.month=='2026-12'}
        items={k:(d,t,i) for k,(d,t,i) in items.items() if d.month=='2026-12'}
        self.assertEqual((len(days),len(tasks),len(items)),(24,135,1138))
        expected={1:(5,38,390),2:(5,30,231),3:(5,30,222),4:(5,25,199),5:(4,12,96)}
        for week,counts in expected.items():
            self.assertEqual((sum(d.week==week for d in days.values()),sum(d.week==week for d,t in tasks.values()),sum(d.week==week for d,t,i in items.values())),counts)
        self.assertFalse([t.id for d,t in tasks.values() if t.unavailable])
        self.assertEqual([d.date for d in days.values() if d.week==5],['2026-12-28','2026-12-29','2026-12-30','2026-12-31'])

    def test_unique_ids(self):
        days,tasks,items=lookup()
        ids=[i.id for d in days.values() for t in d.tasks for i in t.items]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertTrue(all(i.expected or i.kind=='manual' for d,t,i in items.values()))

    def test_upstream_snapshot_integrity(self):
        folder=ROOT/'app/content/engine'
        manifest=json.loads((folder/'manifest.json').read_text())
        for name,digest in manifest.items():
            self.assertEqual(hashlib.sha256((folder/name).read_bytes()).hexdigest(),digest)
            upstream=CONTENT_ROOT/'_src/december'/name
            if upstream.exists(): self.assertEqual(upstream.read_bytes(),(folder/name).read_bytes(),f'{name}: PDF engine changed; sync snapshot')

    def test_every_generated_example_matches_pdf_engine(self):
        path=CONTENT_ROOT/'_src/december/generators.py'
        self.assertTrue(path.exists(),'Mount the PDF engine for the parity acceptance test')
        spec=importlib.util.spec_from_file_location('pdf_generators_under_test',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        total=0
        for day,task in lookup()[1].values():
            tokens=re.findall(r'\[ГЕН[^\]]+\]',task.text)
            if not tokens: continue
            rows=[r for token in tokens for r in module.generate(token)]
            self.assertEqual(len(rows),len(task.items))
            for row,item in zip(rows,task.items):
                self.assertTrue(item.text.startswith(f'{row["left"]} {row["op"]} {row["right"]}'))
                self.assertEqual(item.expected,[str(row['answer'])]);total+=int(day.month=='2026-12')
        self.assertEqual(total,580)

    def test_no_answer_or_tutor_text_in_student_task_wording(self):
        for day in catalog().values():
            for task in day.tasks:
                self.assertIsNone(re.search(r'^Ответ:(?!\s*_).*',task.text,re.M))
                self.assertNotIn('Репетитору',task.text)
                for item in task.items:
                    self.assertNotIn('expected',item.public())
                    self.assertNotIn('key',item.public())

    def test_first_day_table_is_eight_by_eight(self):
        task=lookup()[1]['2026-12-w1-d1-t1'][1]
        self.assertTrue(task.table)
        self.assertEqual(len(task.items),64)
        self.assertEqual([int(i.expected[0]) for i in task.items],[a*b for a in range(2,10) for b in range(2,10)])

    def test_consolidated_control_key(self):
        for number,answer in [(2,'37'),(3,'1700'),(4,'24'),(5,'14122')]:
            task=lookup()[1][f'2026-12-w3-d5-t{number}'][1]
            self.assertEqual(normalize(task.items[0].expected[0]),answer)

    def test_decimal_comma_and_spaces(self):
        item=Item('id','','',expected=['1500.5'])
        for answer in ['1 500,5','1500.5','1\u00a0500,500','1\u202f500.5']:
            self.assertTrue(check(item,[answer]))
        self.assertFalse(check(item,['15005']))
        self.assertFalse(check(item,['NaN']))
        self.assertFalse(check(item,['Infinity']))

    def test_remainder_forms(self):
        item=Item('id','','',kind='remainder',fields=['Частное','Остаток'],expected=['7','1'])
        for values in [['7','1'],['7 ост 1'],['7 (ост. 1)']]: self.assertTrue(check(item,values))
        self.assertFalse(check(item,['7','2']))

    def test_sets(self):
        item=Item('id','','',kind='set',expected=['1','4','7'])
        self.assertTrue(check(item,['7, 4, 1']))
        self.assertFalse(check(item,['1, 4']))
        self.assertFalse(check(item,['1, 4, 7, 8']))

    def test_family(self):
        i=lookup()[2]['2026-12-w1-d1-t4-iа'][2]
        self.assertTrue(check(i,['9 * 8 = 72','72 / 8 = 9','72 : 9 = 8']))
        self.assertFalse(check(i,['9*8=72','72:8=8','72:9=8']))

    def test_parentheses_only(self):
        i=lookup()[2]['2026-12-w3-d3-t4-iа'][2]
        self.assertTrue(check(i,['(8 + 4) · 2']))
        self.assertFalse(check(i,['24']))
        self.assertFalse(check(i,['8 + 4 · 2']))

    def test_manual_is_not_auto_marked(self):
        i=lookup()[2]['2026-12-w1-d1-t5-iи'][2]
        self.assertEqual(i.kind,'manual');self.assertIsNone(check(i,['Моё объяснение']))

    def test_structured_divisibility(self):
        i=lookup()[2]['2026-12-w4-d3-t2-i126'][2]
        self.assertEqual(i.fields,['Сумма цифр','На 2','На 3','На 5','На 9','На 10'])
        self.assertTrue(check(i,['9','+','+','-','+','-']))
        self.assertFalse(check(i,['9','+','-','-','+','-']))

    def test_only_actual_warmups_use_trainer(self):
        for day in catalog().values():
            if day.week==5:
                self.assertEqual([t.number for t in day.tasks if t.warmup],[1])
        self.assertFalse(lookup()[1]['2026-12-w1-d5-t2'][1].warmup)
        self.assertTrue(lookup()[1]['2026-12-w1-d1-t1'][1].warmup)

    def test_yes_no_fields_are_structured(self):
        item=lookup()[2]['2026-12-w4-d3-t4-iв'][2]
        self.assertEqual(item.kind,'signs')
        self.assertTrue(check(item,['да','да']))
        self.assertEqual(item.choices,{'На 5?':['да','нет'],'На 3?':['да','нет']})

    def test_examples_are_filled_but_exercises_are_not(self):
        from app.content import render_text
        self.assertNotIn('>834<',render_text('[СТОЛБИК 478 + 356]'))
        filled=render_text('[СТОЛБИК 478 + 356]',True)
        self.assertIn('>8<',filled);self.assertIn('>3<',filled);self.assertIn('>4<',filled)

    def test_arithmetic_interpreter_rejects_code(self):
        self.assertEqual(arithmetic('7·(12+3)'),105)
        for value in ['__import__("os")','x','2**10000','[1]','True']:
            with self.assertRaises((ValueError,SyntaxError)): arithmetic(value)

if __name__=='__main__': unittest.main()
