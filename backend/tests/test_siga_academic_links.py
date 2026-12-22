import unittest
from datetime import date

from app.services.siga.academic_links import AcademicLinks, MissingAcademicLink, attendance_key


class AcademicLinksTests(unittest.TestCase):
    def test_class_and_student(self):
        links = AcademicLinks({("131", "8"): ("131", "8")}, {"42": "161"})
        self.assertEqual(links.resolve("131", "8", "42"), ("131", "8", "161"))
        with self.assertRaises(MissingAcademicLink):
            links.resolve("132", "8", "42")
        with self.assertRaises(MissingAcademicLink):
            links.resolve("131", "8", "43")

    def test_key_uses_effective_class_and_subject(self):
        day = date(2026, 8, 24)
        key = attendance_key(day, "131", "8", 42)
        self.assertEqual(key, attendance_key(day, "131", "8", 42))
        self.assertNotEqual(key, attendance_key(day, "131", "9", 42))
        self.assertNotEqual(key, attendance_key(day, "132", "8", 42))
