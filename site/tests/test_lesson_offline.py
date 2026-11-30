"""Presentation and content mapping tests that also run without web packages."""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from jinja2 import Environment,FileSystemLoader,select_autoescape
from app.content import Lesson,Task,Item,holiday_date,render_text,render_prose
from app.lesson import lesson_sections,day_pdf
from app.answers import item_state
from app.config import ROOT
from datetime import date


class LessonPresentationTests(unittest.TestCase):
    def setUp(self):
        self.warm=Task('day-t10',10,'Разминка','[ГЕН ТАБЛИЦА 8, seed 12]',[Item('warm','а','6 · 7',expected=['42'],key='PRIVATE_CANARY')],warmup=True)
        self.work=Task('day-t21',21,'Вычисли','Вычисли',[Item('work','а','6 · 7',expected=['42'],key='PRIVATE_CANARY')])
        self.extra=Task('day-t100',100,'Бонус','Бонус',[Item('bonus','а','8 · 9',expected=['72'],key='OTHER_SECRET')])
        self.day=Lesson('test-day','2026-12',8,9,'Тема','2026-12-09',[
            {'title':'Разминка ≈ 5 мин','blocks':[{'kind':'task','task':self.warm}]},
            {'title':'Новая тема ≈ 20 мин','blocks':[{'kind':'rule','text':'Правило','label':'Правило'},{'kind':'task','task':self.work}]},
            {'title':'Бонус — если есть силы','blocks':[{'kind':'task','task':self.extra}]}],'SECRET_TUTOR','/content/2026-12_Test/Неделя_8_содержание.md')
        self.env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape())
        self.env.filters['math']=render_text;self.env.filters['jsonloads']=json.loads
        self.env.filters['prose']=render_prose

    def html(self,step,mode='paper',photos=None,pdf=False,block=0):
        return self.env.get_template('day.html').render(
            user=NS(id=2,name='Ученик',role='student'),request=NS(url=NS(path='/day/test-day')),csrf='fixture',today='2026-12-09',
            day=self.day,sections=lesson_sections(self.day),states={i.id:item_state(i,[]) for t in self.day.tasks for i in t.items},
            photos=photos or [],log=NS(mode=mode,submitted=None,warmup_skipped=None),step=step,block=block,ready=True,
            pdf_ready=pdf,warmups=[],task=None,run=None,marks={},completed=0,total=3)

    def test_source_sections_and_arbitrary_numbers_preserved(self):
        sections=lesson_sections(self.day)
        self.assertEqual([s['numbers'] for s in sections],[[21],[100]])
        self.assertEqual([s['name'] for s in sections],['Новая тема','Бонус — если есть силы'])
        self.assertEqual(sections[0]['minutes'],'20 мин')
        self.assertNotIn('PRIVATE_CANARY',json.dumps(sections))

    def test_paper_has_no_answer_fields_and_requires_photo(self):
        html=self.html('lesson')
        self.assertNotIn('class="answer-form"',html)
        self.assertIn('capture="environment"',html)
        self.assertIn('data-limit="10"',html)
        self.assertIn('№ 21',html)
        self.assertIn('disabled>Сдать день',self.html('submit'))
        self.assertNotIn('disabled>Сдать день',self.html('submit',photos=[NS(id=1,task_id='')]))

    def test_only_one_site_block_rendered_and_no_keys(self):
        html=self.html('lesson','site',block=0)
        self.assertIn('id="day-t21"',html);self.assertNotIn('id="day-t100"',html)
        other=self.html('lesson','site',block=1)
        self.assertNotIn('id="day-t21"',other);self.assertIn('id="day-t100"',other)
        for text in (html,other):
            for secret in ('PRIVATE_CANARY','OTHER_SECRET','SECRET_TUTOR','"expected"','"key"'):self.assertNotIn(secret,text)

    def test_pdf_link_or_disabled_in_every_step(self):
        for step in ('warmup','mode','lesson','submit'):
            self.assertIn('PDF ещё не готов',self.html(step))
            self.assertIn('href="/day/test-day/pdf"',self.html(step,pdf=True))

    def test_pdf_path_uses_source_folder_and_holiday_namespace(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'content.md';self.day.source=str(source)
            self.assertIsNone(day_pdf(self.day))
            days=Path(folder)/'Дни';days.mkdir();target=days/'Н8_Д9.pdf';target.write_bytes(b'%PDF')
            self.assertEqual(day_pdf(self.day),target)
            self.day.week=5;target=days/'К_Д9.pdf';target.write_bytes(b'%PDF')
            self.assertEqual(day_pdf(self.day),target)

    def test_explicit_holiday_dates_can_cross_year_and_skip_days(self):
        fallback=date(2026,12,31)
        self.assertEqual(holiday_date('3 января','2026-12',fallback),date(2027,1,3))
        self.assertEqual(holiday_date('8 января','2026-12',fallback),date(2027,1,8))
        self.assertEqual(holiday_date('','2026-12',fallback),fallback)


if __name__=='__main__':unittest.main()
