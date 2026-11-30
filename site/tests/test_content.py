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
        # The source is revised independently; assert completeness against its structure.
        from app.content.engine import model
        source_days=source_tasks=0
        for path in CONTENT_ROOT.glob('2026-12_*/*_содержание.md'):
            match=re.search(r'Неделя_(\d+)',path.name)
            if not match:continue
            week=model.read_week(path,int(match[1]));all_days=week.days+week.holidays
            source_days+=len(all_days)
            source_tasks+=sum(b.kind=='task' for d in all_days for sec in d.sections for b in sec.blocks)
        self.assertEqual((len(days),len(tasks)),(source_days,source_tasks))
        self.assertGreater(len(items),0)
        self.assertFalse([t.id for d,t in tasks.values() if t.unavailable])
        self.assertTrue(all(d.date for d in days.values() if d.week==5))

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
        self.assertGreater(total,0)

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
        from app.content.engine import model
        checked=0
        for d in catalog().values():
            week=model.read_week(d.source,d.week if d.week!=5 else int(re.search(r'Неделя_(\d+)',Path(d.source).name)[1]))
            source=next(day for day in (week.holidays if d.week==5 else week.days) if day.number==d.number)
            for section in source.sections:
                for task in section.blocks:
                    if task.kind!='task':continue
                    answers=dict(model.parts(task.answer)[1])
                    if not answers or not all(label.isdigit() for label in answers):continue
                    compiled=lookup()[1][d.id+'-t'+str(task.number)][1]
                    for item in compiled.items:
                        if item.label in answers:
                            self.assertEqual(item.key,answers[item.label]);checked+=1
        self.assertGreater(checked,0)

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
        i=Item('brackets','','8 + 4 · 2 = 24',kind='brackets',expected=['24'])
        self.assertTrue(check(i,['(8 + 4) · 2']))
        self.assertFalse(check(i,['24']))
        self.assertFalse(check(i,['8 + 4 · 2']))

    def test_manual_is_not_auto_marked(self):
        i=next(i for d,t,i in lookup()[2].values() if i.kind=='manual')
        self.assertEqual(i.kind,'manual');self.assertIsNone(check(i,['Моё объяснение']))

    def test_structured_divisibility(self):
        from app.content import compile_day
        from app.content.engine.model import Day,Section,Block
        from datetime import date
        source=Day(1,'Делимость',[Section('Тренировка',[Block('task','Поставь «+» в таблице: 126, 235, 340, 999, 1002, 4515, 7380, 28.',1)])])
        task=compile_day('2026-12',1,source,date(2026,12,1),'fixture').tasks[0]
        i=next(i for i in task.items if i.label=='126')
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
        from app.content import make_item
        item=make_item('fixture','в','Делится ли 135 на 5? И на 3?','да; да','','Делимость')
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
