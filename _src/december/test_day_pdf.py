"""Day PDF units share rendering and RNG with the weekly student document."""
from dataclasses import replace
from pathlib import Path
import re
import tempfile
import unittest
from model import Week, Day, Section, Block, read_week
from render import student_body, document, self_assessment
from generators import generate


class DayPdfTests(unittest.TestCase):
    def setUp(self):
        token='[ГЕН ТАБЛИЦА 8, seed 9871]'
        self.day=Day(9,'Другая тема',[Section('Разминка ≈ 5 мин',[Block('task',token,4)]),Section('Новая тема ≈ 20 мин',[Block('rule','Правило из исходника.',label='Правило'),Block('task','Вычисли. а) 6 · 7',17)])],tutor='PRIVATE_TUTOR_CANARY')
        self.week=Week(8,'Тестовая неделя','1–5 декабря 2026',[],[self.day],Path('source.md'))
        self.config={}

    def test_same_units_no_cover_and_all_sections(self):
        weekly=student_body(self.week,self.config)
        day=student_body(self.week,{**self.config,'day_only':True})
        self.assertTrue(weekly.endswith(day))
        self.assertNotIn('class="page cover"',day)
        self.assertEqual(re.findall(r'data-task="(\d+)"',day),['4','17'])
        self.assertIn('Новая тема',day)
        self.assertIn('Начал:',day)
        self.assertIn(self_assessment(),day)
        self.assertNotIn('PRIVATE_TUTOR_CANARY',document(self.week,day,self.config))

    def test_generator_expressions_identical_and_deterministic(self):
        weekly=student_body(self.week,self.config)
        single=student_body(replace(self.week,days=[self.day]),{'day_only':True})
        rows=generate(self.day.sections[0].blocks[0].text)
        for r in rows:
            expression=f'{r["left"]} {r["op"]} {r["right"]}'
            self.assertIn(expression,single);self.assertIn(expression,weekly)
        self.assertEqual(single,student_body(self.week,{'day_only':True}))

    def test_holiday_header_and_self_assessment(self):
        holiday=replace(self.day,holiday=True,number=2)
        week=replace(self.week,days=[holiday])
        body=student_body(week,{'holiday':True,'day_only':True})
        self.assertIn('Каникулы · День 2',body)
        self.assertIn('Сегодня было:',body)
        self.assertNotIn('class="page cover"',body)

    def test_methodologist_named_tip_is_student_rule(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'week.md'
            source.write_text('# Неделя\n**Даты:** 1–5 декабря 2026\n## День 1 — Тема\n### Разминка\n**Приём дня.** Умножай по частям.\n**1.** а) 6 · 7\nОтвет: а) 42.\n')
            day=read_week(source,1).days[0]
            self.assertEqual(day.sections[0].blocks[0].kind,'rule')
            self.assertEqual(day.sections[0].blocks[1].answer,'а) 42.')


if __name__=='__main__':unittest.main()
