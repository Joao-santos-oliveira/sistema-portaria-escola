import json
from datetime import date
from pathlib import Path
import unittest

from app.services.siga.diaries import parse_student_key, pending_frequency, resolve_diary


class DiaryTests(unittest.TestCase):
    def test_regular_phase_from_fixture(self):
        fixture = Path(__file__).resolve().parents[2] / "docs/siga_fixtures/diarios_lista_2923_sample.json"
        rows = json.loads(fixture.read_text(encoding="utf-8-sig"))["results"]
        diary = resolve_diary(rows, periodo=9, turma=131, disciplina=8, data_aula=date(2026, 8, 24))
        self.assertEqual(diary["id"], 3097)

    def test_period_boundaries(self):
        fixture = Path(__file__).resolve().parents[2] / "docs/siga_fixtures/diarios_lista_2923_sample.json"
        rows = json.loads(fixture.read_text(encoding="utf-8-sig"))["results"]
        diary = resolve_diary(rows, periodo=9, turma=131, disciplina=8, data_aula=date(2026, 9, 9))
        self.assertEqual(diary["id"], 3308)
        self.assertIsNone(resolve_diary(rows, periodo=9, turma=132, disciplina=8, data_aula=date(2026, 8, 24)))

    def test_student_key(self):
        self.assertEqual(parse_student_key("15#88"), (15, 88))
        with self.assertRaises(ValueError):
            parse_student_key("15")

    def test_pending_frequency(self):
        self.assertTrue(pending_frequency({"data_final": "2026-08-24", "st_presenca_falta": None}))
        self.assertFalse(pending_frequency({"data_final": "2026-08-24", "st_presenca_falta": "P"}))

    def test_frequency_fixture(self):
        from app.services.siga.diaries import parse_frequency_matrix
        fixture = Path(__file__).resolve().parents[2] / "docs/siga_fixtures/diario_frequencia_montar_2923_72854.json"
        matrix = json.loads(fixture.read_text(encoding="utf-8-sig"))
        frequencies, closed = parse_frequency_matrix(matrix, diario_aula_id=72854)
        self.assertEqual(frequencies[161], "F")
        self.assertEqual(frequencies[87], "P")
        self.assertEqual(len(frequencies), 14)
        self.assertEqual(closed, [88])

    def test_lessons_fixture(self):
        fixture = Path(__file__).resolve().parents[2] / "docs/siga_fixtures/diario_aula_2923_page0.json"
        page = json.loads(fixture.read_text(encoding="utf-8-sig"))
        self.assertEqual(page["count"], 28)
        self.assertEqual(len(page["results"]), 10)
        self.assertIn(72854, [row["id"] for row in page["results"]])
