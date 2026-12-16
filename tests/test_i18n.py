"""Every string passed to tr() has a Ukrainian translation, and plurals are right."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from tollgate import i18n

ROOT = Path(__file__).resolve().parent.parent / "tollgate"


def tr_literals() -> set[str]:
    found = set()
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
    return found


class I18nTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_every_tr_string_is_translated(self):
        missing = sorted(s for s in tr_literals() if s not in i18n.UK)
        self.assertEqual(missing, [])

    def test_dynamic_strings_are_translated(self):
        # passed to tr() through variables: nav names, level titles, verdict titles, table values
        from tollgate.difficulty import MODE_HINTS, MODE_NAMES, NAMES, PLURAL
        from tollgate.gamify import TITLES
        dynamic = ["Home", "Materials", "Settings", "Correct", "Almost", "Not this time", "File", "Subject",
                   "Questions", "Learned", "Made by", "Status", "Added", "ready", "processing", "empty", "error",
                   "local AI", "offline", "neural", "demo", "Open folder", "Rescan now", "Regenerate selected", "Combine folder",
                   "Remove demo questions", *TITLES, *NAMES.values(), *PLURAL.values(),
                   *MODE_NAMES.values(), *MODE_HINTS.values(), "Turn off selected"]
        self.assertEqual([s for s in dynamic if s not in i18n.UK], [])

    def test_ukrainian_plurals(self):
        i18n.set_language("uk")
        self.assertEqual([i18n.count(n, "day") for n in (1, 2, 5, 11, 21, 22, 25)],
                         ["1 день", "2 дні", "5 днів", "11 днів", "21 день", "22 дні", "25 днів"])
        self.assertEqual(i18n.tr("Level {n}", n=3), "Рівень 3")
        i18n.set_language("en")
        self.assertEqual(i18n.count(1, "day"), "1 day")
        self.assertEqual(i18n.count(3, "day"), "3 days")
        self.assertEqual(i18n.tr("Level {n}", n=3), "Level 3")


if __name__ == "__main__":
    unittest.main()
