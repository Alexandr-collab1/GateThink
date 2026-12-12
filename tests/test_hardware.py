"""A small laptop: the memory and power checks, the model the RAM can run, no AI work on battery."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if "tollgate-" not in os.environ.get("XDG_DATA_HOME", ""):     # never the real app data
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="tollgate-hardware-test-")

from tollgate import db, grader, hardware, llm  # noqa: E402
from tollgate.config import Settings  # noqa: E402

GIB = hardware.GIB


def power_supplies(**supplies: tuple[str, str | None]) -> Path:
    """A fake /sys/class/power_supply: name -> (type, online)."""
    root = Path(tempfile.mkdtemp(prefix="tollgate-power-"))
    for name, (kind, online) in supplies.items():
        (root / name).mkdir()
        (root / name / "type").write_text(kind + "\n")
        if online is not None:
            (root / name / "online").write_text(online + "\n")
    return root


class HardwareTests(unittest.TestCase):
    def test_battery_on_linux(self):
        self.assertTrue(hardware._linux_on_battery(power_supplies(BAT0=("Battery", None), AC=("Mains", "0"))))
        self.assertFalse(hardware._linux_on_battery(power_supplies(BAT0=("Battery", None), AC=("Mains", "1"))))
        self.assertFalse(hardware._linux_on_battery(power_supplies(ucsi=("USB", "1"), BAT1=("Battery", None))))
        self.assertFalse(hardware._linux_on_battery(power_supplies()))                 # a desktop: no battery
        self.assertFalse(hardware._linux_on_battery(power_supplies(hid=("Battery", None), AC=("Mains", "1"))))
        self.assertIsNone(hardware._linux_on_battery(Path("/nonexistent/power_supply")))

    def test_memory_is_read_on_this_system(self):
        total, available = hardware.total_memory(), hardware.available_memory()
        if total is not None:          # Linux or Windows
            self.assertGreater(total, 0)
            self.assertLessEqual(available, total)

    def test_the_model_follows_the_ram(self):
        # a Ryzen laptop "with 8 GB" shows less: the built-in graphics take part of it
        self.assertEqual(hardware.recommended_model(int(7.3 * GIB)), hardware.MODEL_SMALL)
        self.assertEqual(hardware.recommended_model(16 * GIB), hardware.MODEL_BIG)
        self.assertEqual(hardware.recommended_model(int(5.5 * GIB)), hardware.MODEL_SMALL)
        self.assertIsNone(hardware.recommended_model(4 * GIB))
        with mock.patch.object(hardware, "total_memory", return_value=None):
            self.assertEqual(hardware.recommended_model(), hardware.MODEL_BIG)     # unknown: keep the default

    def test_settings_says_which_model_fits(self):
        from tollgate.ui.settings_page import memory_hint
        self.assertIn(hardware.MODEL_SMALL, memory_hint(int(7.3 * GIB)))
        self.assertIn("7.3", memory_hint(int(7.3 * GIB)))
        self.assertIn("too little", memory_hint(4 * GIB))


class LaptopTests(unittest.TestCase):
    def setUp(self):
        db.init()

    def scanner_with_a_new_file(self, **settings):
        from tollgate.scanner import MaterialScanner
        folder = Path(tempfile.mkdtemp(prefix="tollgate-study-"))
        (folder / "notes.md").write_text("Mitochondria make most of the cell's ATP.", encoding="utf-8")
        scanner = MaterialScanner(Settings(study_folder=str(folder), **settings))
        scanner._pool = mock.Mock()
        return scanner

    def test_no_ai_work_on_battery(self):
        scanner = self.scanner_with_a_new_file()
        with mock.patch.object(hardware, "on_battery", return_value=True), \
                mock.patch.object(llm, "mode", return_value="local"):
            scanner.scan()
        scanner._pool.submit.assert_not_called()
        self.assertEqual(scanner.waiting_for_power, 1)

        with mock.patch.object(hardware, "on_battery", return_value=False):     # the charger is plugged in
            scanner.scan()
        scanner._pool.submit.assert_called_once()
        self.assertEqual(scanner.waiting_for_power, 0)

    def test_battery_does_not_stop_cheap_work_or_what_the_user_allowed(self):
        for settings, mode, force in [({}, "offline", False), ({"ai_on_battery": True}, "local", False), ({}, "local", True)]:
            scanner = self.scanner_with_a_new_file(**settings)
            with mock.patch.object(hardware, "on_battery", return_value=True), \
                    mock.patch.object(llm, "mode", return_value=mode):
                scanner.scan(force=force)
            scanner._pool.submit.assert_called_once()

    def test_typed_answers_are_graded_here_while_the_ai_is_busy(self):
        q = db.Question(id=1, material_id=None, subject="S", kind="text", question="What makes ATP?",
                        answer="mitochondria", options=None, correct_index=None, explanation=None, source=None,
                        due_at=0.0, interval_days=0.0, ease=2.5, reps=0, lapses=0, last_review_at=None)
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "grade_answer") as ask:
            grade = grader.grade_text(q, "the mitochondrion organelle", Settings(), ai=False)
        ask.assert_not_called()
        self.assertEqual(grade.checked_by, "local")
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "grade_answer", return_value={"verdict": "correct", "feedback": ""}) as ask:
            grade = grader.grade_text(q, "the mitochondrion organelle", Settings())
        ask.assert_called_once()                       # not busy: the AI judges the wording
        self.assertEqual(grade.checked_by, "ai")


if __name__ == "__main__":
    unittest.main()
