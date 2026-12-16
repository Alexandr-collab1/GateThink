"""Tollgate's own question network (tollgate/neural) and the site lock after no answer. No Ollama, no network."""

from __future__ import annotations

import os
import random
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

if "tollgate-" not in os.environ.get("XDG_DATA_HOME", ""):     # never the real app data
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="tollgate-neural-test-")

from tollgate import difficulty, generator, llm  # noqa: E402
from tollgate.app import Controller, gave_up, lock_after, sites_locked, wrong_in_row  # noqa: E402
from tollgate.config import Settings  # noqa: E402
from tollgate.extract import Chunk  # noqa: E402
from tollgate.neural import net, qgen  # noqa: E402
from tollgate.neural.text import FEATURES, TYPES, Document, candidates, question_type, tokens  # noqa: E402

HISTORY = """The French Revolution
The French Revolution began in 1789 in Paris. The storming of the Bastille took place on 14 July 1789.
Louis XVI was the king of France when the revolution started. The Declaration of the Rights of Man was adopted in August 1789.
Maximilien Robespierre led the Committee of Public Safety during the Reign of Terror. The Reign of Terror ended in 1794 when Robespierre was executed.
Napoleon Bonaparte seized power in a coup in 1799. The revolution abolished feudal privileges of the nobility.
"""

CELLS_UK = """Клітина
Клітина є основною одиницею життя. Мітохондрії виробляють більшу частину енергії клітини у вигляді АТФ.
Рибосоми синтезують білки з амінокислот. Ядро містить ДНК клітини та керує її діяльністю.
Роберт Гук уперше описав клітини у 1665 році, розглядаючи корок під мікроскопом.
Клітини людини містять 46 хромосом, що утворюють 23 пари. Мейоз утворює статеві клітини з половинним набором хромосом.
"""


class NetworkTests(unittest.TestCase):
    def test_weights_are_shipped_and_small(self):
        model = net.load()
        self.assertIsNotNone(model, "tollgate/neural/weights.json is missing: run scripts/train_neural.py")
        self.assertLess(net.WEIGHTS.stat().st_size, 200_000)
        self.assertEqual(len(model.mean), len(FEATURES))

    def test_plain_python_gives_the_numpy_result(self):
        model = net.load()
        doc = Document([[t for t, _, _ in tokens("Robert Hooke first described cells in 1665 under a microscope.")]])
        rows = [s.x for s in doc.spans(0)]
        fast = model.run(rows)
        numpy, model._np = model._np, None
        try:
            slow = model.run(rows)
        finally:
            model._np = numpy
        for (a, pa), (b, pb) in zip(fast, slow):
            self.assertAlmostEqual(a, b, places=3)
            for x, y in zip(pa, pb):
                self.assertAlmostEqual(x, y, places=3)

    def test_a_year_is_a_time_and_a_name_a_person(self):
        sentence = "Robert Hooke first described cells in 1665 under a microscope."
        doc = Document([[t for t, _, _ in tokens(sentence)]])
        kinds = {s.text: net.type_name(p) for s, (_, p) in zip(doc.spans(0), net.load().run([s.x for s in doc.spans(0)]))}
        self.assertEqual(kinds["1665"], "time")
        self.assertEqual(kinds["Robert Hooke"], "person")

    def test_candidates_have_no_stopword_at_either_end(self):
        toks = [t for t, _, _ in tokens("The storming of the Bastille took place on 14 July 1789.")]
        texts = {" ".join(toks[i:j + 1]) for i, j in candidates(toks)}
        self.assertIn("storming of the Bastille", texts)
        self.assertIn("14 July 1789", texts)
        self.assertNotIn("The storming", texts)
        self.assertNotIn("Bastille took place on", texts)

    def test_question_type_from_squad_wording(self):
        self.assertEqual(TYPES[question_type("Who was the king of France?")], "person")
        self.assertEqual(TYPES[question_type("In what year did it end?")], "time")
        self.assertEqual(TYPES[question_type("Where did Super Bowl 50 take place?")], "place")
        self.assertEqual(TYPES[question_type("How many chromosomes do cells have?")], "number")
        self.assertEqual(TYPES[question_type("What do ribosomes build?")], "thing")


class QuestionTests(unittest.TestCase):
    def _questions(self, text):
        return qgen.questions([Chunk("page 1", text)], "notes", Settings(ai_engine="neural"))

    def test_answers_are_the_materials_own_words(self):
        for text in (HISTORY, CELLS_UK):
            items = self._questions(text)
            self.assertGreaterEqual(len(items), 4)
            for q in items:
                self.assertTrue(generator.grounded(q["answer"], text), q)
                self.assertEqual(q["level"], difficulty.EASY)
                self.assertEqual(generator.language(q["question"]), generator.language(text))
                if q["kind"] == "choice":
                    self.assertEqual(len({o.casefold() for o in q["options"]}), 4)
                    self.assertEqual(q["options"][q["correct_index"]], q["answer"])

    def test_dates_get_dates_as_wrong_options(self):
        dates = [q for q in self._questions(HISTORY) if q["kind"] == "choice" and q["answer"].isdigit()]
        self.assertTrue(dates)
        for q in dates:
            self.assertTrue(all(o.isdigit() for o in q["options"]), q["options"])

    def test_subject_becomes_who_or_what(self):
        text = "Louis XVI was the king of France when the revolution started."
        s = qgen._statements([Chunk("p", text)])[0]
        toks = [t for t, _, _ in s.toks]
        c = qgen.Candidate(0, 0, 1, "Louis XVI", 1.0, "person", [], sure=0.9)
        self.assertEqual(qgen.question_for(c, s, "en"), "Who was the king of France when the revolution started?")
        c.sure, c.kind = 0.6, "thing"   # not a person: "What", never a wrong "Who"
        self.assertEqual(qgen.question_for(c, s, "en"), "What was the king of France when the revolution started?")
        c = qgen.Candidate(0, toks.index("France"), toks.index("France"), "France", 1.0, "place", [])
        self.assertEqual(qgen.question_for(c, s, "en"),       # the network's kind is not named in the gap
                         "Fill in the blank: “Louis XVI was the king of _____ when the revolution started.”")

    def test_definitions_become_real_questions(self):
        s = qgen._statements([Chunk("p", "Корутина — послідовність дій у часі («зроби, почекай, зроби»).")])[0]
        c = qgen.Candidate(0, 0, 0, "Корутина", 1.0, "thing", [])
        self.assertEqual(qgen.question_for(c, s, "uk"), "Як називається послідовність дій у часі («зроби, почекай, зроби»)?")
        s = qgen._statements([Chunk("p", "Blend Tree — змішує кілька кліпів за параметром швидкості.")])[0]
        c = qgen.Candidate(0, 0, 1, "Blend Tree", 1.0, "thing", [])
        self.assertEqual(qgen.question_for(c, s, "uk"), "Що змішує кілька кліпів за параметром швидкості?")
        s = qgen._statements([Chunk("p", "Two-Bone IK — для рук і ніг, у яких є два сегменти кісток.")])[0]
        c = qgen.Candidate(0, 0, 1, "Two-Bone IK", 1.0, "thing", [])
        self.assertTrue(qgen.question_for(c, s, "uk").startswith("Що використовують для рук"))

    def test_a_dash_is_not_always_a_definition(self):
        for text, term in [("Повернув танк — башта поїхала разом із ним, а її позиція не змінилась.", "Повернув танк"),
                           ("Простий спосіб — менеджер, який дозволяє крок, лише якщо ноги стоять.", "Простий спосіб"),
                           ("Текст — TextMeshPro (клас TMP_Text, простір імен TMPro) для інтерфейсу.", "Текст")]:
            s = qgen._statements([Chunk("p", text)])[0]
            n = len(term.split())
            self.assertIsNone(qgen.definition(qgen.Candidate(0, 0, n - 1, term, 1.0, "thing", []), s), text)

    def test_unfit_answers(self):
        cases = [("Параметри: Float, Int, Bool, Trigger для переходів між станами.", "Int"),     # a list item
                 ("Замість Instantiate беремо готовий об'єкт із пулу й повертаємо назад.", "Замість Instantiate"),
                 ("Тверді зіткнення дають колайдери без Is Trigger на обох об'єктах сцени.", "Trigger"),
                 ("Відповідь: якщо a = 2, то x — будь-яке число для цього рівняння.", "Відповідь"),
                 ("Номери питань (Q2.3 тощо) стабільні, на них можна посилатися завжди.", "2.3")]
        for text, answer in cases:
            s = qgen._statements([Chunk("p", text)])[0]
            start = s.text.index(answer)
            i = next(k for k, (_, a, _) in enumerate(s.toks) if a == start)
            j = next(k for k, (_, _, b) in enumerate(s.toks) if b == start + len(answer))
            self.assertTrue(qgen._label(qgen.Candidate(0, i, j, answer, 1.0, "thing", []), s), text)

    def test_code_and_notes_about_the_file_are_not_asked(self):
        notes = ("Розділ 1. Анімація\n"
                 "public void OnTrackStep() { /* звук, пил */ } — подія з кліпу в потрібному кадрі.\n"
                 "Номери питань у цьому PDF стабільні: на них можна посилатися в чаті з Claude.\n"
                 "Корутина — послідовність дій у часі, яку можна призупиняти без блокування гри.\n")
        texts = [s.text for s in qgen._statements([Chunk("p", notes)])]
        self.assertEqual(texts, ["Корутина — послідовність дій у часі, яку можна призупиняти без блокування гри."])

    def test_plural_subject_and_the_verb(self):
        s = qgen._statements([Chunk("p", "Mitochondria are the organelles that make most of the energy.")])[0]
        c = qgen.Candidate(0, 0, 0, "Mitochondria", 1.0, "thing", [])
        self.assertEqual(qgen.question_for(c, s, "en"), "What are the organelles that make most of the energy?")
        s = qgen._statements([Chunk("p", "Ribosomes have two subunits made of RNA and many proteins.")])[0]
        c = qgen.Candidate(0, 0, 0, "Ribosomes", 1.0, "thing", [])
        self.assertEqual(qgen.question_for(c, s, "en"), "What has two subunits made of RNA and many proteins?")

    def test_near_numbers_for_a_year(self):
        options = qgen._numbers("1789", [], random.Random(1))
        self.assertGreaterEqual(len(options), 3)
        self.assertNotIn("1789", options)
        self.assertTrue(all(1700 < int(o) < 1900 for o in options))

    def test_skips_questions_the_user_already_had(self):
        first = self._questions(HISTORY)
        again = qgen.questions([Chunk("page 1", HISTORY)], "notes", Settings(ai_engine="neural"),
                               avoid=[q["question"] for q in first])
        self.assertFalse({q["question"] for q in first} & {q["question"] for q in again})

    def test_questions_say_their_section_and_worked_example(self):
        notes = ("Частина 1. Рівняння з параметром\n"
                 "Параметр позначає невідоме стале число, яке входить у рівняння разом зі змінною.\n"
                 "Приклад 2 (тип 1). Розв’язати рівняння ax² − 2x + 1 = 0.\n"
                 "1. a = 0: −2x + 1 = 0, отже x = 0,5.\n"
                 "Відповідь: якщо a = 0, то x = 0,5; якщо a = 1, то коренів у рівнянні рівно один.\n"
                 "Конспект · 1/6\n")
        sentences = qgen._statements([Chunk("page 1", notes)])
        answer = next(s for s in sentences if s.text.startswith("Відповідь"))
        self.assertEqual(answer.topic, "Частина 1. Рівняння з параметром")
        self.assertTrue(answer.task.startswith("Приклад 2"))
        labels = [c.text for c in qgen.scored(sentences, "notes")[sentences.index(answer)] if qgen._label(c, answer)]
        self.assertIn("Відповідь", labels)                           # a label is never the answer

    def test_context_never_gives_the_answer_away(self):
        s = qgen.Sentence("Параметр позначає невідоме стале число у рівнянні.", "page 1", [],
                          topic="Рівняння з параметром", task="Приклад 1. Розв’язати рівняння ax = 1.")
        c = qgen.Candidate(0, 0, 0, "Параметр", 1.0, "thing", [])
        self.assertEqual(qgen.context(c, s), "Приклад 1. Розв’язати рівняння ax = 1.")
        number = qgen.Candidate(0, 0, 0, "1", 1.0, "number", [])
        self.assertEqual(qgen.context(number, s), "Рівняння з параметром")

    def test_title_page_and_footers_are_not_asked(self):
        notes = ("Алгебра, 10 клас (поглиблений рівень), розібрані приклади і вправи з відповідями\n"
                 "Частина 1. Рівняння з параметром\n"
                 "Параметр позначає невідоме стале число, яке входить у рівняння разом зі змінною.\n"
                 "Конспект · 1/6\n")
        texts = [s.text for s in qgen._statements([Chunk("page 1", notes)])]
        self.assertEqual(texts, ["Параметр позначає невідоме стале число, яке входить у рівняння разом зі змінною."])

    def test_regenerate_gives_new_questions_from_the_network(self):
        """"Regenerate selected" used to give 0 new questions: the network asked each sentence's best phrase again."""
        with mock.patch.object(llm, "available", return_value=False):
            first, _, _ = generator.generate([Chunk("page 1", HISTORY)], "History", "notes", Settings())
            again, by, _ = generator.generate([Chunk("page 1", HISTORY)], "History", "notes", Settings(),
                                              avoid=[q["question"] for q in first])
        self.assertEqual(by, "neural")
        self.assertGreaterEqual(len(again), len(first) // 2)
        self.assertFalse({q["question"] for q in first} & {q["question"] for q in again})

    def test_generate_uses_the_network_without_ai(self):
        with mock.patch.object(llm, "available", return_value=False):
            items, by, note = generator.generate([Chunk("page 1", HISTORY)], "History", "notes", Settings())
        self.assertEqual(by, "neural")
        self.assertTrue(items)

    def test_template_generator_when_the_weights_are_missing(self):
        with mock.patch.object(llm, "available", return_value=False), mock.patch.object(net, "load", return_value=None):
            items, by, _ = generator.generate([Chunk("page 1", HISTORY)], "History", "notes", Settings())
        self.assertEqual(by, "offline")


class LockTests(unittest.TestCase):
    def setUp(self):
        save = mock.patch.object(Settings, "save")
        save.start()
        self.addCleanup(save.stop)

    def _fake(self, **settings):
        return SimpleNamespace(settings=Settings(**settings), free_until=time.time() + 600, toll=None,
                               _today=lambda: {"tolls": 0})

    def _result(self, verdict, answer="", trigger="youtube"):
        return {"verdict": verdict, "user_answer": answer, "trigger": trigger}

    def test_what_counts_as_giving_up(self):
        self.assertTrue(gave_up(self._result("skipped", None)))
        self.assertTrue(gave_up(self._result("wrong", "")))          # "I don't know" or an empty answer
        self.assertTrue(gave_up(self._result("wrong", "   ")))
        self.assertFalse(gave_up(self._result("wrong", "Paris")))
        self.assertFalse(gave_up(self._result("correct", "1789")))

    def test_skip_locks_and_a_correct_answer_opens(self):
        settings = Settings()
        settings.locked = lock_after(settings, self._result("skipped", None))
        self.assertTrue(sites_locked(settings))
        settings.locked = lock_after(settings, self._result("wrong", "Paris"))     # a wrong answer keeps the lock
        self.assertTrue(sites_locked(settings))
        settings.locked = lock_after(settings, self._result("correct", "1789"))
        self.assertFalse(sites_locked(settings))

    def test_a_wrong_answer_alone_does_not_lock(self):
        self.assertFalse(lock_after(Settings(), self._result("wrong", "Paris")))

    def test_ask_me_now_does_not_lock(self):
        self.assertFalse(lock_after(Settings(), self._result("wrong", "", trigger=None)))

    def test_setting_off_never_locks(self):
        self.assertFalse(lock_after(Settings(lock_until_answered=False), self._result("skipped", None)))
        self.assertFalse(sites_locked(Settings(lock_until_answered=False, lock_after_wrong=0, locked=True)))
        off = Settings(lock_after_wrong=0, wrong_in_row=10)
        self.assertFalse(lock_after(off, self._result("wrong", "Paris")))

    def test_three_wrong_answers_in_a_row_lock(self):
        settings = Settings()                       # lock_after_wrong = 3 by default
        for n in (1, 2):
            result = self._result("wrong", "Paris")
            self.assertFalse(lock_after(settings, result), n)
            settings.wrong_in_row = wrong_in_row(settings, result)
        self.assertEqual(settings.wrong_in_row, 2)
        settings.locked = lock_after(settings, self._result("wrong", "Rome"))
        self.assertTrue(sites_locked(settings))
        settings.locked = lock_after(settings, self._result("wrong", "Kyiv"))     # still locked
        self.assertTrue(sites_locked(settings))
        result = self._result("correct", "1789")
        settings.locked, settings.wrong_in_row = lock_after(settings, result), wrong_in_row(settings, result)
        self.assertEqual((settings.locked, settings.wrong_in_row), (False, 0))

    def test_every_wrong_answer_in_a_row_counts(self):
        settings = Settings(wrong_in_row=2)
        self.assertEqual(wrong_in_row(settings, self._result("partial", "Par")), 0)         # almost right resets
        self.assertEqual(wrong_in_row(settings, self._result("wrong", "x", trigger=None)), 3)   # "Ask me now" too
        self.assertEqual(wrong_in_row(settings, self._result("wrong", "")), 3)            # "I don't know" too
        self.assertEqual(wrong_in_row(settings, self._result("skipped", None)), 3)        # Skip counts too
        self.assertTrue(lock_after(settings, self._result("wrong", "x", trigger=None)))
        self.assertTrue(lock_after(Settings(lock_until_answered=False, wrong_in_row=2), self._result("wrong", "x")))
        self.assertTrue(lock_after(settings, self._result("skipped", None, trigger=None)))
        self.assertFalse(lock_after(Settings(wrong_in_row=1), self._result("skipped", None, trigger=None)))

    def test_dont_know_skip_dont_know_from_ask_me_now_locks(self):
        """The user's case at 12:44: "I don't know", Skip, "I don't know" through "Ask me now"; and those misses
        must not open YouTube for the free time either."""
        from tollgate import db
        db.init()
        mid = db.start_material("/s/b.txt", "Math", "b.txt", 1.0)
        db.add_questions(mid, "Math", [{"kind": "text", "question": "What?", "answer": "ОДЗ"}])
        question = db.next_question(time.time(), force=True)
        fake = SimpleNamespace(settings=Settings(), free_until=0.0, toll=None, refresh=mock.Mock(),
                               _new_questions_when_learned=mock.Mock(), _today=lambda: {"tolls": 0})
        for verdict, answer in (("wrong", ""), ("skipped", None)):
            Controller._toll_finished(fake, question, {"verdict": verdict, "xp": 0, "user_answer": answer,
                                                       "seconds": 1.0, "trigger": None, "free_minutes": 15})
            self.assertFalse(sites_locked(fake.settings))
            self.assertLessEqual(fake.free_until, time.time())           # no free YouTube after a miss
            self.assertTrue(Controller._toll_allowed(fake, time.time()))
        Controller._toll_finished(fake, question, {"verdict": "wrong", "xp": 0, "user_answer": "", "seconds": 1.0,
                                                   "trigger": None, "free_minutes": 0})
        self.assertTrue(sites_locked(fake.settings))

    def test_three_wrong_answers_from_ask_me_now_lock_youtube(self):
        """The user's case (16.12): three misses through "Ask me now", then YouTube must not open."""
        from tollgate import db
        db.init()
        mid = db.start_material("/s/a.txt", "Math", "a.txt", 1.0)
        db.add_questions(mid, "Math", [{"kind": "text", "question": "What?", "answer": "ОДЗ"}])
        question = db.next_question(time.time(), force=True)
        fake = SimpleNamespace(settings=Settings(), free_until=0.0, toll=None, refresh=mock.Mock(),
                               _new_questions_when_learned=mock.Mock(), _today=lambda: {"tolls": 99})
        for answer in ("Коріні рівняння", "Відкинути всі значення", ""):
            Controller._toll_finished(fake, question, {"verdict": "wrong", "xp": 0, "user_answer": answer,
                                                       "seconds": 1.0, "trigger": None, "free_minutes": 15})
        self.assertTrue(sites_locked(fake.settings))
        self.assertTrue(Controller._toll_allowed(fake, time.time()))       # YouTube asks at once, over the limit

    def test_third_wrong_answer_through_the_controller_locks(self):
        from tollgate import db
        db.init()
        mid = db.start_material("/s/w.txt", "History", "w.txt", 1.0)
        db.add_questions(mid, "History", [{"kind": "text", "question": "When?", "answer": "1789"}])
        question = db.next_question(time.time(), force=True)
        fake = SimpleNamespace(settings=Settings(), free_until=0.0, toll=None, refresh=mock.Mock(),
                               _new_questions_when_learned=mock.Mock())
        wrong = {"verdict": "wrong", "xp": 0, "user_answer": "1812", "seconds": 1.0, "trigger": "tiktok",
                 "free_minutes": 10}
        for _ in range(2):
            Controller._toll_finished(fake, question, dict(wrong))
            self.assertFalse(fake.settings.locked)
        Controller._toll_finished(fake, question, dict(wrong, free_minutes=0))
        self.assertTrue(fake.settings.locked)
        self.assertEqual(fake.settings.wrong_in_row, 3)
        self.assertTrue(Settings.save.called)                       # kept across restarts
        self.assertLessEqual(fake.free_until, time.time())

    def test_window_knows_the_third_wrong_answer_locks(self):
        from tollgate.ui.toll_window import TollContext, TollWindow
        level = mock.Mock()
        ctx = TollContext(trigger="youtube", level=level, streak=0, tolls_today=0, skips_left=3, timer_seconds=30,
                          unlock_minutes=10, lock=True, lock_after_wrong=3, wrong_in_row=1)
        window = SimpleNamespace(ctx=ctx)
        window._locks_on_give_up = lambda: TollWindow._locks_on_give_up(window)
        self.assertFalse(TollWindow._keeps_locked(window, "wrong", "Paris"))
        ctx.wrong_in_row = 2
        self.assertTrue(TollWindow._keeps_locked(window, "wrong", "Paris"))
        self.assertFalse(TollWindow._keeps_locked(window, "correct", "1789"))
        ctx.trigger = None                                          # "Ask me now" counts too
        self.assertTrue(TollWindow._keeps_locked(window, "wrong", "Paris"))
        ctx.wrong_in_row = 0
        self.assertFalse(TollWindow._keeps_locked(window, "wrong", ""))   # "I don't know" on "Ask me now": 1 of 3

    def test_finished_toll_gives_no_free_time_when_locked(self):
        from tollgate import db
        db.init()
        mid = db.start_material("/s/h.txt", "History", "h.txt", 1.0)
        db.add_questions(mid, "History", [{"kind": "text", "question": "When?", "answer": "1789"}])
        question = db.next_question(time.time(), force=True)
        fake = SimpleNamespace(settings=Settings(), free_until=0.0, toll=None, refresh=mock.Mock(),
                               _new_questions_when_learned=mock.Mock())
        Controller._toll_finished(fake, question, {"verdict": "skipped", "xp": 0, "user_answer": None, "seconds": 1.0,
                                                   "trigger": "youtube", "free_minutes": 0})
        self.assertTrue(fake.settings.locked)
        self.assertLessEqual(fake.free_until, time.time())
        Controller._toll_finished(fake, question, {"verdict": "correct", "xp": 10, "user_answer": "1789",
                                                   "seconds": 1.0, "trigger": "youtube", "free_minutes": 10})
        self.assertFalse(fake.settings.locked)
        self.assertGreater(fake.free_until, time.time() + 500)

    def test_locked_sites_ask_at_once_even_over_the_daily_limit(self):
        fake = self._fake(locked=True, daily_limit=1)
        fake._today = lambda: {"tolls": 5}
        self.assertTrue(Controller._toll_allowed(fake, time.time()))
        fake.settings.locked = False
        self.assertFalse(Controller._toll_allowed(fake, time.time()))       # free time and the limit apply again
        fake.settings.locked, fake.settings.paused_until = True, time.time() + 60
        self.assertFalse(Controller._toll_allowed(fake, time.time()))       # Pause still works


if __name__ == "__main__":
    unittest.main()


class ContextWindowTests(unittest.TestCase):
    """The context travels from a card to the database and is shown above the question (offscreen)."""

    def test_context_is_stored_and_shown(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from concurrent.futures import ThreadPoolExecutor
        from PySide6.QtWidgets import QApplication, QLabel
        from tollgate import db, gamify
        from tollgate.ui.toll_window import TollContext, TollWindow
        app = QApplication.instance() or QApplication([])
        db.init()
        mid = db.start_material("/s/ctx.txt", "Math", "ctx.txt", 1.0)
        context = "Частина 1. Рівняння з параметром\nПриклад 2. Розв’язати рівняння ax² − 2x + 1 = 0."
        db.add_questions(mid, "Math", [{"kind": "text", "question": "Встав пропущене число: «x = _____»",
                                        "answer": "0,5", "context": context}])
        self.assertEqual([q.context for q in self._questions(mid)], [context])
        ctx = TollContext(trigger="youtube", level=gamify.level_for(0), streak=0, tolls_today=0, skips_left=3,
                          timer_seconds=30, unlock_minutes=10)
        q = self._questions(mid)[0]
        window = TollWindow(q, ctx, lambda q, a: None, ThreadPoolExecutor(1))
        self.assertIn(context, [w.text() for w in window.findChildren(QLabel)])
        window.deleteLater()
        app.processEvents()

    def _questions(self, material_id):
        from tollgate import db
        with db.connect() as conn:
            return [db.Question.from_row(r) for r in
                    conn.execute("SELECT * FROM questions WHERE material_id = ?", (material_id,))]
