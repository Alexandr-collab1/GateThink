"""Question difficulty decided by generation (easy / medium / hard), the adaptive mode and the XP economy.
No network, no display."""

from __future__ import annotations

import os
import random
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

if "tollgate-" not in os.environ.get("XDG_DATA_HOME", ""):     # never the real app data
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="tollgate-difficulty-test-")

from tollgate import db, difficulty, extract, gamify, generator, llm  # noqa: E402
from tollgate.config import Settings, settings_path  # noqa: E402
from tollgate.difficulty import EASY, HARD, MEDIUM  # noqa: E402

MATERIAL = ("Mitochondria are membrane-bound organelles that generate most of the chemical energy needed by the cell. "
            "This energy is stored in a molecule called adenosine triphosphate.\n"
            "Ribosomes are molecular machines that translate messenger RNA into proteins.\n"
            "Chloroplasts capture sunlight in plant cells and convert it into chemical energy during photosynthesis.\n"
            "Muscle cells contain many mitochondria because they use a lot of energy.")
UK = ("Мітохондрії — органели, що виробляють більшість хімічної енергії клітини. "
      "Рибосоми синтезують білки з амінокислот.")


class LevelOfQuestionTests(unittest.TestCase):
    def test_copying_the_sentence_is_easy(self):
        self.assertEqual(generator.level_of(
            "What captures sunlight in plant cells and converts it into chemical energy?", "Chloroplasts",
            "Chloroplasts capture sunlight in plant cells and convert it into chemical energy during photosynthesis."),
            EASY)
        self.assertEqual(generator.level_of("Яка органела виробляє більшість хімічної енергії клітини?", "Мітохондрії",
                                            "Мітохондрії — органели, що виробляють більшість хімічної енергії клітини."),
                         EASY)

    def test_other_words_are_medium(self):
        self.assertEqual(generator.level_of(
            "Which organelle builds proteins from genetic messages?", "Ribosomes",
            "Ribosomes are molecular machines that translate messenger RNA into proteins."), MEDIUM)

    def test_a_second_fact_makes_it_hard(self):
        quote = ("Mitochondria are membrane-bound organelles that generate most of the chemical energy needed by the cell. "
                 "Muscle cells contain many mitochondria because they use a lot of energy.")
        self.assertEqual(generator.level_of(
            "What do the organelles that muscle cells contain many of generate?", "chemical energy", quote), HARD)
        # two sentences quoted, but the question only uses the one with the answer: not hard
        self.assertEqual(generator.level_of(
            "What do mitochondria generate most of?", "chemical energy", quote), EASY)

    def test_question_frame_words_do_not_count(self):
        self.assertEqual(generator.level_of(
            "Which term describes organelles that generate most of the chemical energy needed by the cell?",
            "Mitochondria", "Mitochondria are membrane-bound organelles that generate most of the chemical energy "
                            "needed by the cell."), EASY)

    def test_without_a_quote_the_level_is_unknown(self):
        self.assertEqual(generator.level_of("What is ATP?", "energy", ""), MEDIUM)


class GeneratedLevelsTests(unittest.TestCase):
    def _card(self, question, answer, quote, wrong=("ribosomes", "nucleus", "vacuole"), level="easy"):
        return generator.card({"question": question, "answer": answer, "wrong_answers": list(wrong),
                               "explanation": quote, "location": "", "level": level}, "f")

    def test_two_sentence_quote_from_far_apart_is_supported(self):
        quote = ("Mitochondria are membrane-bound organelles that generate most of the chemical energy needed by the cell. "
                 "Muscle cells contain many mitochondria because they use a lot of energy.")
        c = self._card("What do the organelles that muscle cells contain many of generate?", "chemical energy", quote)
        self.assertTrue(generator.supported(c, MATERIAL))
        made_up = self._card("What do the organelles that muscle cells contain many of generate?", "chemical energy",
                             "Mitochondria generate chemical energy. Muscle cells are made of mitochondria entirely.")
        self.assertFalse(generator.supported(made_up, MATERIAL))     # the second sentence is not in the material
        wrong_answer = self._card("What do muscle cells contain many of?", "ribosomes", quote)
        self.assertFalse(generator.supported(wrong_answer, MATERIAL))

    def test_cards_get_measured_levels_not_the_models_label(self):
        cards = [self._card("What captures sunlight in plant cells and converts it into chemical energy?",
                            "chloroplasts", "Chloroplasts capture sunlight in plant cells and convert it into chemical "
                                            "energy during photosynthesis.", level="hard"),    # the model said hard
                 self._card("Which organelle builds proteins from genetic messages?", "ribosomes",
                            "Ribosomes are molecular machines that translate messenger RNA into proteins.",
                            wrong=("nucleus", "mitochondria", "vacuole"), level="medium")]
        self.assertEqual(cards[0]["claimed"], HARD)
        items = generator.cards_to_questions(cards, MATERIAL, "en", Settings(), random.Random(1))
        self.assertEqual([i["level"] for i in items], [EASY, MEDIUM])

    def test_built_in_questions_are_easy_and_demo_has_every_level(self):
        with mock.patch.object(llm, "available", return_value=False):
            items, by, _ = generator.generate([extract.Chunk("part 1", MATERIAL)], "Bio", "cells.md",
                                              Settings(questions_per_chunk=4))
        self.assertIn(by, ("neural", "offline"))        # the own network, or templates without its weights
        self.assertEqual({i["level"] for i in items}, {EASY})
        for lang in ("en", "uk"):
            self.assertEqual({q["level"] for q in generator.demo_questions(lang)}, {EASY, MEDIUM, HARD})
        self.assertEqual(generator.demo_level("What does GDP measure?"), MEDIUM)

    def test_prompts(self):
        props = llm.CARD_SCHEMA["properties"]["cards"]["items"]["properties"]
        self.assertEqual(props["level"]["enum"], ["easy", "medium"])     # hard cards have their own request
        self.assertIn("name the thing it is about by the fact from the OTHER sentence", llm.HARD_SYSTEM)

    def test_answer_must_be_in_the_quoted_sentence(self):
        material = ("Central banks usually raise interest rates to slow inflation, because higher rates make borrowing "
                    "more expensive. Production costs can rise. Lower demand can reduce prices.")
        retold = self._card("Why do central banks increase interest rates?", "To reduce the cost of borrowing",
                            "Central banks usually raise interest rates to slow inflation, because higher rates make "
                            "borrowing more expensive.")
        self.assertFalse(generator.supported(retold, material))       # real run: the fact turned around
        copied = self._card("Why do central banks increase interest rates?", "to slow inflation", retold["explanation"])
        self.assertTrue(generator.supported(copied, material))
        self.assertIsNone(self._card("Q?", "Вуглекислий газ; мітохондрії", "x"))   # two answers in one
        self.assertIsNone(self._card("Де й як проходить клітинне дихання?", "у мітохондріях, розщеплення глюкози", "x"))
        self.assertIsNone(self._card("Where and when did it start?", "Paris, 1789", "x"))
        self.assertIsNotNone(self._card("Які речовини потрібні для фотосинтезу?", "вуглекислий газ, вода і світло", "x"))

    def test_answer_sentence_is_found_by_the_whole_answer(self):
        quote = "Lymphocytes are the white blood cells of the adaptive immune system. B cells are lymphocytes that produce antibodies."
        self.assertNotEqual(generator.level_of("Which lymphocytes produce antibodies?", "B cells", quote), HARD)  # real run
        self.assertEqual(generator.level_of("Which cells of the adaptive immune system produce antibodies?", "B cells",
                                            quote), HARD)

    def test_sentence_pairs_link_facts_by_a_rare_shared_term(self):
        chunks = [extract.Chunk("page 1", MATERIAL + "\nWhat do ribosomes do?")]
        pairs = generator.sentence_pairs(chunks, 3)
        texts = [(a, b) for (_, a), (_, b) in pairs]
        self.assertIn(("Mitochondria are membrane-bound organelles that generate most of the chemical energy needed "
                       "by the cell.", "Muscle cells contain many mitochondria because they use a lot of energy."), texts)
        self.assertIn(("Mitochondria are membrane-bound organelles that generate most of the chemical energy needed "
                       "by the cell.", "This energy is stored in a molecule called adenosine triphosphate."), texts)
        used = [t for pair in texts for t in pair]
        self.assertFalse(any(t.endswith("?") for t in used))           # exercises are not facts
        joined = [" ".join(pair) for pair in texts]
        self.assertFalse(any("Chloroplasts" in t and "Mitochondria" in t for t in joined))   # only "chemical energy"
        self.assertFalse(any("Ribosomes" in t and "This energy" in t for t in joined))       # molecule / molecular

    def test_hard_cards_quote_both_sentences_and_measure_hard(self):
        pairs = [(("page 1", "Mitochondria are membrane-bound organelles that generate most of the chemical energy "
                             "needed by the cell"),
                  ("page 2", "Muscle cells contain many mitochondria because they use a lot of energy."))]
        raw = [{"pair": 1, "question": "What do the organelles that muscle cells contain many of generate?",
                "answer": "chemical energy", "wrong_answers": ["proteins", "sunlight", "messenger RNA"]},
               {"pair": 1, "question": "-", "answer": "", "wrong_answers": []},           # no connection
               {"pair": 1, "question": "Which molecule stores this energy?", "answer": "chemical energy",
                "wrong_answers": ["a", "b", "c"]},                                             # real run: "this"
               {"pair": 5, "question": "Q?", "answer": "a", "wrong_answers": []}]          # no such pair
        cards = generator.hard_cards(raw, pairs, "cells.md", ["page 1", "page 2"])
        self.assertEqual(len(cards), 1)
        c = cards[0]
        self.assertEqual(c["source"], "cells.md · page 1")            # where the answer is
        self.assertTrue(generator.supported(c, MATERIAL))
        items = generator.cards_to_questions(cards, MATERIAL, "en", Settings(), random.Random(1))
        self.assertEqual(items[0]["level"], HARD)

    def test_generate_asks_for_hard_cards_with_local_ai(self):
        first = {"location": "part 1", "level": "easy", "question": "What do mitochondria generate most of?",
                 "answer": "chemical energy", "wrong_answers": ["proteins", "sunlight", "messenger RNA"],
                 "explanation": "Mitochondria are membrane-bound organelles that generate most of the chemical energy "
                                "needed by the cell."}

        def hard(settings, pairs, language):
            index = next(i for i, (a, b) in enumerate(pairs) if "Muscle" in a + b) + 1
            return [{"pair": index, "question": "What do the organelles that muscle cells contain many of generate?",
                     "answer": "chemical energy", "wrong_answers": ["proteins", "sunlight", "messenger RNA"]}]

        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "mode", return_value="local"), \
                mock.patch.object(llm, "generate_questions", return_value=[first]), \
                mock.patch.object(llm, "generate_hard_cards", side_effect=hard) as asked, \
                mock.patch.object(generator, "_self_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(generator, "links_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(llm, "correct_options", side_effect=lambda settings, items: [None] * len(items)):
            items, by, _ = generator.generate([extract.Chunk("part 1", MATERIAL)], "Bio", "cells.md",
                                              Settings(questions_per_chunk=6))
        asked.assert_called_once()
        self.assertEqual(by, "local AI")
        # both cards answer "chemical energy": one fact, asked once, at the rarer level
        self.assertEqual([i["level"] for i in items], [HARD])


class AdaptiveTests(unittest.TestCase):
    def test_three_correct_in_a_row_go_up_two_mistakes_go_down(self):
        level, streak = EASY, 0
        for verdict in ("correct", "correct"):
            level, streak = difficulty.adapt(level, streak, verdict)
        self.assertEqual((level, streak), (EASY, 2))
        level, streak = difficulty.adapt(level, streak, "correct")
        self.assertEqual((level, streak), (MEDIUM, 0))
        level, streak = difficulty.adapt(level, streak, "wrong")
        self.assertEqual((level, streak), (MEDIUM, -1))
        level, streak = difficulty.adapt(level, streak, "wrong")
        self.assertEqual((level, streak), (EASY, 0))
        self.assertEqual(difficulty.adapt(MEDIUM, 2, "partial"), (MEDIUM, 0))      # "almost" starts over
        self.assertEqual(difficulty.adapt(MEDIUM, 2, "skipped"), (MEDIUM, 2))
        self.assertEqual(difficulty.adapt(HARD, 2, "correct"), (HARD, 3))          # already the hardest
        self.assertEqual(difficulty.adapt(EASY, -1, "wrong"), (EASY, -2))

    def test_target_and_strict(self):
        self.assertEqual(difficulty.target("adaptive", MEDIUM), MEDIUM)
        self.assertEqual(difficulty.target("hard", EASY), HARD)
        self.assertTrue(difficulty.strict("easy"))
        self.assertFalse(difficulty.strict("adaptive"))

    def test_unknown_settings_fall_back(self):
        path = settings_path()
        before = path.read_text(encoding="utf-8") if path.exists() else None
        try:
            path.write_text('{"difficulty": "nightmare", "adaptive_level": 7}', encoding="utf-8")
            loaded = Settings.load()
            self.assertEqual((loaded.difficulty, loaded.adaptive_level), ("adaptive", EASY))
        finally:
            path.write_text(before, encoding="utf-8") if before is not None else path.unlink()


class XPTests(unittest.TestCase):
    def test_gains_and_losses_by_level(self):
        self.assertEqual([gamify.xp_for("correct", False, lvl) for lvl in (EASY, MEDIUM, HARD)], [10, 15, 20])
        self.assertEqual(gamify.xp_for("correct", True, HARD), 25)
        self.assertEqual([gamify.xp_for("wrong", False, lvl) for lvl in (EASY, MEDIUM, HARD)], [-10, -7, -5])
        self.assertEqual([gamify.xp_for("partial", False, lvl) for lvl in (EASY, MEDIUM, HARD)], [-5, -3, -2])
        self.assertEqual(gamify.xp_for("skipped", False), gamify.XP_SKIP)

    def test_xp_never_goes_below_zero(self):
        self.assertEqual(gamify.xp_for("wrong", False, EASY, balance=4), -4)
        self.assertEqual(gamify.xp_for("wrong", False, EASY, balance=0), 0)
        self.assertEqual(gamify.xp_for("correct", False, EASY, balance=0), 10)

    def test_levels_buy_free_time(self):
        self.assertEqual([gamify.free_time_bonus(n) for n in (1, 2, 5, 30)], [0, 1, 4, gamify.MAX_FREE_BONUS])


class StorageTests(unittest.TestCase):
    def setUp(self):
        db.init()
        with db.connect() as conn:
            conn.executescript("DELETE FROM reviews; DELETE FROM questions; DELETE FROM materials;")
        save = mock.patch.object(Settings, "save")
        save.start()
        self.addCleanup(save.stop)

    def _questions(self, levels):
        mid = db.start_material("/x/levels.md", "Bio", "levels.md", 1.0)
        db.add_questions(mid, "Bio", [{"kind": "text", "question": f"Q{i}", "answer": "a", "level": level}
                                      for i, level in enumerate(levels)], now=1.0)
        return mid

    def test_fixed_level_asks_only_that_level(self):
        self._questions([EASY, MEDIUM, HARD, HARD])
        now = time.time()
        self.assertEqual(db.next_question(now, level=HARD, strict=True).level, HARD)
        self.assertEqual(db.next_question(now, level=MEDIUM, strict=True).question, "Q1")
        with db.connect() as conn:
            conn.execute("UPDATE questions SET due_at = ? WHERE level = ?", (now + 9999, HARD))
        self.assertIsNone(db.next_question(now, level=HARD, strict=True))           # hard ones are not due
        self.assertEqual(db.next_question(now, force=True, level=HARD, strict=True).level, HARD)
        self.assertEqual(db.next_question(now, level=HARD).level, MEDIUM)          # adaptive: the nearest level

    def test_fixed_level_without_such_questions_takes_the_nearest(self):
        self._questions([EASY, EASY])
        self.assertEqual(db.next_question(time.time(), level=HARD, strict=True).level, EASY)

    def _fake(self, settings):
        return SimpleNamespace(settings=settings, toll=None, refresh=lambda: None, free_until=0.0,
                               _new_questions_when_learned=lambda material_id: None)

    def _finish(self, fake, question, verdict, xp=0, free=10):
        from tollgate.app import Controller
        Controller._toll_finished(fake, question, {"verdict": verdict, "xp": xp, "user_answer": "x", "seconds": 1.0,
                                                   "trigger": None, "free_minutes": free})

    def test_adaptive_mode_follows_answers_and_free_time_follows_the_result(self):
        self._questions([EASY])
        q = db.next_question(force=True)
        fake = self._fake(Settings())
        for _ in range(3):
            self._finish(fake, q, "correct", xp=10, free=13)
        self.assertEqual((fake.settings.adaptive_level, fake.settings.adaptive_streak), (MEDIUM, 0))
        self.assertAlmostEqual(fake.free_until, time.time() + 13 * 60, delta=5)
        fixed = self._fake(Settings(difficulty="hard"))
        self._finish(fixed, q, "wrong")
        self.assertEqual((fixed.settings.adaptive_level, fixed.settings.adaptive_streak), (EASY, 0))  # untouched

    def test_losses_stop_at_zero_xp(self):
        self._questions([EASY])
        q = db.next_question(force=True)
        fake = self._fake(Settings())
        self._finish(fake, q, "correct", xp=10)
        self._finish(fake, q, "wrong", xp=-10)
        self._finish(fake, q, "wrong", xp=-10)          # nothing left to lose
        self.assertEqual(db.total_xp(), 0)
        with db.connect() as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT xp FROM reviews ORDER BY id")], [10, -10, 0])

    def test_home_page_counts_levels_per_subject(self):
        from tollgate.app import Controller
        self._questions([EASY, MEDIUM, HARD, HARD])
        fake = SimpleNamespace(settings=Settings(), scanner=SimpleNamespace(file_count=1, progress=dict, waiting_for_power=0),
                               _today=lambda: db.day_summary(), _processing_lines=lambda materials: [])
        with mock.patch.object(llm, "mode", return_value="offline"):
            snap = Controller.snapshot(fake)
        self.assertEqual(snap["subjects"][0]["levels"], {EASY: 1, MEDIUM: 1, HARD: 2})
        self.assertEqual(snap["adaptive_level"], EASY)

    def test_old_database_gets_levels_from_the_questions_text(self):
        path = Path(tempfile.mkdtemp(prefix="tollgate-old-db-")) / "old.db"
        conn = sqlite3.connect(path)
        conn.executescript("""
            CREATE TABLE materials (id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, subject TEXT NOT NULL,
                title TEXT NOT NULL, mtime REAL NOT NULL, added_at REAL NOT NULL, status TEXT NOT NULL, error TEXT,
                generator TEXT, n_questions INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE questions (id INTEGER PRIMARY KEY, material_id INTEGER, subject TEXT NOT NULL,
                kind TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, options TEXT, correct_index INTEGER,
                explanation TEXT, source TEXT, created_at REAL NOT NULL, due_at REAL NOT NULL,
                interval_days REAL NOT NULL DEFAULT 0, ease REAL NOT NULL DEFAULT 2.5, reps INTEGER NOT NULL DEFAULT 0,
                lapses INTEGER NOT NULL DEFAULT 0, last_review_at REAL, suspended INTEGER NOT NULL DEFAULT 0);
            INSERT INTO materials VALUES (1, '/a.md', 'S', 'a.md', 0, 0, 'ready', NULL, 'local AI', 2),
                                         (2, '/b.md', 'S', 'b.md', 0, 0, 'ready', NULL, 'offline', 1),
                                         (3, 'demo://tollgate', 'Demo', 'Demo', 0, 0, 'ready', NULL, 'demo', 1);
            INSERT INTO questions (material_id, subject, kind, question, answer, explanation, created_at, due_at) VALUES
                (1, 'S', 'text', 'Which organelle builds proteins from genetic messages?', 'Ribosomes',
                 'Ribosomes are molecular machines that translate messenger RNA into proteins.', 0, 0),
                (1, 'S', 'text', 'What captures sunlight in plant cells?', 'Chloroplasts',
                 'Chloroplasts capture sunlight in plant cells.', 0, 1),
                (2, 'S', 'text', 'Fill in the blank: “_____ make proteins”', 'Ribosomes', 'Ribosomes make proteins', 0, 2),
                (3, 'Demo', 'choice', 'Which two study techniques were rated “high utility” in Dunlosky et al. (2013)?',
                 'Practice testing and distributed practice', '', 0, 3);
        """)
        conn.commit()
        conn.close()
        with mock.patch.object(db, "db_path", return_value=path):
            db.init()
            with db.connect() as conn:
                conn.execute("UPDATE questions SET level = 3 WHERE id = 3")     # must not be measured again
            db.init()
            with db.connect() as conn:
                levels = [r[0] for r in conn.execute("SELECT level FROM questions ORDER BY id")]
        self.assertEqual(levels, [MEDIUM, EASY, HARD, HARD])


if __name__ == "__main__":
    unittest.main()
