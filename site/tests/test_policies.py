import json
from datetime import date
from types import SimpleNamespace
import unittest
from app.repetition import advance_review
from app.answers import item_state,solution_text
from app.content import Item,lookup

class PolicyTests(unittest.TestCase):
    def test_full_interval_cycle(self):
        r=SimpleNamespace(stage=0,closed=0,tries=1)
        advance_review(r,True,date(2026,12,1));self.assertEqual((r.stage,r.due,r.tries),(1,'2026-12-08',0))
        advance_review(r,True,date(2026,12,8));self.assertEqual((r.stage,r.due),(2,'2027-01-07'))
        advance_review(r,True,date(2027,1,7));self.assertEqual(r.closed,1)

    def test_error_resets_each_stage(self):
        for stage in [0,1,2]:
            r=SimpleNamespace(stage=stage,closed=0,tries=1)
            advance_review(r,False,date(2026,12,31));self.assertEqual((r.stage,r.due,r.tries,r.closed),(0,'2027-01-01',0,0))

    def test_no_solution_before_two_failures(self):
        item=Item('item','','',expected=['42'],key='PRIVATE KEY')
        def attempt(number,correct): return SimpleNamespace(item_id='item',number=number,correct=correct,value='["0"]',comment='')
        for attempts in [[],[attempt(1,0)],[attempt(1,1)],[attempt(1,0),attempt(2,1)]]:
            self.assertNotIn('solution',item_state(item,attempts))
            self.assertNotIn(item.key,json.dumps(item_state(item,attempts)))
        self.assertEqual(item_state(item,[attempt(1,0),attempt(2,0)])['solution'],'PRIVATE KEY')

    def test_manual_waits_for_tutor(self):
        item=Item('item','','',kind='manual',key='rubric')
        a=SimpleNamespace(item_id='item',number=1,correct=None,value='["Объяснение"]',comment='')
        state=item_state(item,[a]);self.assertTrue(state['done']);self.assertIsNone(state['correct']);self.assertNotIn('solution',state)

    def test_solution_punctuation_and_multiple_fields(self):
        for key,kind,expected,solution in [
            ('8;','number',['8'],'8'),
            ('8 и 6;  ','number',['8','6'],'8 и 6'),
            ('','number',['8','6'],'8 и 6'),
            ('7 (ост. 1);','remainder',['7','1'],'7 (ост. 1)'),
            ('','remainder',['7','1'],'7 (ост. 1)'),
        ]:
            with self.subTest(key=key,kind=kind):
                self.assertEqual(solution_text(Item('item','','',key=key,kind=kind,expected=expected)),solution)
        for _,_,item in lookup()[2].values():
            self.assertFalse(solution_text(item).endswith(';'),item.id)
