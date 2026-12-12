"""Turning sources (files, combined folders, demo) off and on, and switching difficulty. No network, no display."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

if "tollgate-" not in os.environ.get("XDG_DATA_HOME", ""):     # never the real app data
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="tollgate-sources-test-")

from tollgate import db, llm  # noqa: E402
from tollgate.app import Controller  # noqa: E402
from tollgate.config import Settings  # noqa: E402


class SourcesTests(unittest.TestCase):
    def setUp(self):
        db.init()
        with db.connect() as conn:
            conn.executescript("DELETE FROM reviews; DELETE FROM questions; DELETE FROM materials;")
        self.bio = self._material("/s/Bio/cells.pdf", "Bio", ["B1", "B2"], due=1.0)
        self.eco = self._material("/s/Eco/gdp.pdf", "Eco", ["E1"], due=2.0)
        save = mock.patch.object(Settings, "save")
        save.start()
        self.addCleanup(save.stop)

    def _material(self, path, subject, questions, due):
        mid = db.start_material(path, subject, path.rsplit("/", 1)[-1], 1.0)
        db.add_questions(mid, subject, [{"kind": "text", "question": q, "answer": "a"} for q in questions], now=due)
        db.finish_material(mid, "ready", len(questions), "local AI")
        return mid

    def _fake(self, settings=None):
        return SimpleNamespace(settings=settings or Settings(), refresh=mock.Mock(), _tell=mock.Mock(),
                               scanner=SimpleNamespace(file_count=2, progress=dict, waiting_for_power=0),
                               _today=lambda: db.day_summary(), _processing_lines=lambda materials: [])

    def test_turned_off_source_is_not_asked(self):
        now = time.time()
        self.assertEqual(db.next_question(now).question, "B1")
        self.assertEqual(db.next_question(now, off=["/s/Bio/cells.pdf"]).question, "E1")
        self.assertEqual(db.next_question(now, force=True, off=["/s/Bio/cells.pdf"]).question, "E1")
        self.assertIsNone(db.next_question(now, force=True, off=["/s/Bio/cells.pdf", "/s/Eco/gdp.pdf"]))

    def test_turning_off_and_on_keeps_the_list_by_path(self):
        fake = self._fake()
        Controller.set_sources_enabled(fake, [self.bio, self.eco], enabled=False)
        self.assertEqual(fake.settings.disabled_sources, ["/s/Bio/cells.pdf", "/s/Eco/gdp.pdf"])
        Controller.set_sources_enabled(fake, [self.eco], enabled=True)
        self.assertEqual(fake.settings.disabled_sources, ["/s/Bio/cells.pdf"])
        Controller.set_sources_enabled(fake, [self.bio], enabled=False)          # already off: no duplicate
        self.assertEqual(fake.settings.disabled_sources, ["/s/Bio/cells.pdf"])
        fake.refresh.assert_called()

    def test_regenerated_file_stays_off(self):
        # regenerating deletes the material row and makes a new one for the same path
        db.delete_material(self.bio)
        self._material("/s/Bio/cells.pdf", "Bio", ["B3"], due=0.5)
        self.assertEqual(db.next_question(time.time(), off=["/s/Bio/cells.pdf"]).question, "E1")

    def test_ask_now_says_when_everything_is_off(self):
        fake = self._fake(Settings(disabled_sources=["/s/Bio/cells.pdf", "/s/Eco/gdp.pdf"]))
        Controller.show_toll(fake, None, force=True)
        message = fake._tell.call_args[0][0]
        self.assertIn("turned off", message)

    def test_home_page_leaves_out_turned_off_questions(self):
        fake = self._fake(Settings(disabled_sources=["/s/Bio/cells.pdf"]))
        with mock.patch.object(llm, "mode", return_value="offline"):
            snap = Controller.snapshot(fake)
        bio, eco = snap["subjects"]
        self.assertEqual((bio["name"], bio["questions"], bio["due"], bio["off"]), ("Bio", 0, 0, 2))
        self.assertEqual((eco["questions"], eco["due"], eco["off"]), (1, 1, 0))
        self.assertEqual(snap["due"], 1)
        self.assertEqual(snap["disabled"], {"/s/Bio/cells.pdf"})


class DifficultySwitchTests(unittest.TestCase):
    def test_switch_applies_and_ignores_unknown_modes(self):
        fake = SimpleNamespace(settings=Settings(), refresh=mock.Mock())
        with mock.patch.object(Settings, "save") as save:
            Controller.set_difficulty(fake, "hard")
            self.assertEqual(fake.settings.difficulty, "hard")
            save.assert_called_once()
            Controller.set_difficulty(fake, "nightmare")
            Controller.set_difficulty(fake, "hard")              # no change: nothing saved again
            self.assertEqual(fake.settings.difficulty, "hard")
            save.assert_called_once()


if __name__ == "__main__":
    unittest.main()
