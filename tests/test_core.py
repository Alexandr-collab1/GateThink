"""Core logic tests (no network, no display). Run: python -m unittest discover -s tests"""

from __future__ import annotations

import os
import random
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="tollgate-test-")
os.environ["XDG_DATA_HOME"] = TMP   # keep tests away from the real app data

from tollgate import db, extract, gamify, generator, grader, llm, scheduler  # noqa: E402
from tollgate.config import Settings  # noqa: E402
from tollgate.neural import net as neural  # noqa: E402

SAMPLE = (
    "Mitochondria are membrane-bound organelles that generate most of the chemical energy needed by the cell. "
    "This energy is stored in a molecule called adenosine triphosphate, which the cell uses to power reactions.\n\n"
    "Ribosomes are molecular machines that translate messenger RNA into proteins inside every living cell. "
    "The nucleus stores the genetic information of the cell and controls gene expression and replication.\n\n"
    "Chloroplasts capture sunlight in plant cells and convert it into chemical energy during photosynthesis. "
    "The membrane surrounding each cell regulates which molecules enter and leave the cytoplasm."
)


def make_question(**kw) -> db.Question:
    base = dict(id=1, material_id=None, subject="S", kind="text", question="Q?", answer="mitochondria",
                options=None, correct_index=None, explanation=None, source=None, due_at=0.0,
                interval_days=0.0, ease=2.5, reps=0, lapses=0, last_review_at=None)
    base.update(kw)
    return db.Question(**base)


class SchedulerTests(unittest.TestCase):
    def test_correct_answers_grow_the_interval(self):
        q, now = make_question(), 1_000_000.0
        scheduler.review(q, "correct", now)
        self.assertEqual(q.interval_days, 1.0)
        scheduler.review(q, "correct", now)
        self.assertEqual(q.interval_days, 3.0)
        scheduler.review(q, "correct", now)
        self.assertGreater(q.interval_days, 7.0)
        self.assertAlmostEqual(q.due_at, now + q.interval_days * scheduler.DAY)

    def test_wrong_answer_relearns_soon(self):
        q, now = make_question(reps=3, interval_days=10.0), 1_000_000.0
        scheduler.review(q, "wrong", now)
        self.assertEqual((q.reps, q.lapses, q.interval_days), (0, 1, 0.0))
        self.assertEqual(q.due_at, now + scheduler.RELEARN_SECONDS)

    def test_skip_only_postpones(self):
        q, now = make_question(reps=2, interval_days=3.0), 1_000_000.0
        scheduler.review(q, "skipped", now)
        self.assertEqual((q.reps, q.interval_days), (2, 3.0))
        self.assertEqual(q.due_at, now + scheduler.SKIP_SECONDS)

    def test_recall_is_ninety_percent_on_the_due_date(self):
        now = 10 * scheduler.DAY
        self.assertAlmostEqual(scheduler.recall_probability(4.0, now - 4 * scheduler.DAY, now), 0.9)
        self.assertEqual(scheduler.recall_probability(4.0, None, now), 0.0)


class GamifyTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(gamify.level_for(0).number, 1)
        self.assertEqual(gamify.level_for(99).number, 1)
        self.assertEqual(gamify.level_for(100).number, 2)
        self.assertEqual(gamify.level_for(300).number, 3)
        self.assertAlmostEqual(gamify.level_for(200).progress, 0.5)

    def test_streak_survives_until_today_ends(self):
        today = date(2026, 11, 29)
        days = {(today - timedelta(days=i)).isoformat(): 3 for i in range(1, 6)}
        self.assertEqual(gamify.streak(days, today), 5)          # not answered today yet
        days[today.isoformat()] = 1
        self.assertEqual(gamify.streak(days, today), 6)
        self.assertEqual(gamify.streak({}, today), 0)

    def test_xp(self):
        self.assertEqual(gamify.xp_for("correct", fast=True), 15)
        self.assertLess(gamify.xp_for("wrong", fast=True), 0)          # a mistake or "I don't know" costs XP
        self.assertLess(gamify.xp_for("partial", fast=True), 0)
        self.assertLess(gamify.xp_for("skipped", fast=False), 0)


class GraderTests(unittest.TestCase):
    def test_local_matches(self):
        self.assertEqual(grader.local_verdict("Mitochondria", "mitochondria"), "correct")
        self.assertEqual(grader.local_verdict("the mitochondria", "mitochondria"), "correct")
        self.assertEqual(grader.local_verdict("mitochondira", "mitochondria"), "correct")   # typo
        self.assertEqual(grader.local_verdict("  ", "mitochondria"), "wrong")
        self.assertIsNone(grader.local_verdict("ribosome", "mitochondria"))

    def test_without_claude_unclear_answers_are_graded_locally(self):
        with mock.patch.object(llm, "available", return_value=False):
            grade = grader.grade_text(make_question(), "ribosome", Settings())
        self.assertEqual((grade.verdict, grade.checked_by), ("wrong", "local"))

    def test_choice(self):
        q = make_question(kind="choice", options=["a", "b", "c", "d"], correct_index=2, answer="c")
        self.assertEqual(grader.grade_choice(q, 2).verdict, "correct")
        self.assertEqual(grader.grade_choice(q, 0).verdict, "wrong")


class GeneratorTests(unittest.TestCase):
    def test_card_cleanup(self):
        raw = {"question": " Which organelle makes ATP? ", "answer": "Mitochondria.",
               "wrong_answers": ["ribosomes", "Mitochondria", "nucleus", "nucleus", "golgi"],
               "explanation": "They run respiration.", "location": "page 2"}
        c = generator.card(raw, "f.pdf")
        self.assertEqual(c["answer"], "Mitochondria")                 # final period removed
        self.assertEqual(c["wrong"], ["ribosomes", "nucleus", "golgi"])   # no copy of the answer, no duplicates
        self.assertEqual(c["source"], "f.pdf · page 2")
        self.assertIsNone(generator.card({**raw, "answer": " "}, "f.pdf"))
        long = generator.card({**raw, "wrong_answers": ["Central banks do not exist in this context at all", "x", "y"]}, "f")
        self.assertEqual(long["wrong"], ["x", "y"])                   # sentence-long distractor dropped

    def test_grounded(self):
        material = "Мітохондрії виробляють більшість енергії клітини у формі АТФ. GDP grew 3% in 2024."
        self.assertTrue(generator.grounded("мітохондрій", material))      # another word form
        self.assertTrue(generator.grounded("АТФ", material))
        self.assertTrue(generator.grounded("3%", material))
        self.assertFalse(generator.grounded("protein chains", material))   # not in the material
        self.assertFalse(generator.grounded("7%", material))

    def test_cards_become_tests_and_typed_questions(self):
        material = "Mitochondria make ATP. Ribosomes make proteins. The nucleus stores DNA. Chloroplasts do photosynthesis."
        cards = [generator.card({"question": q, "answer": a, "wrong_answers": w, "explanation": "", "location": ""}, "f")
                 for q, a, w in [
                     ("What makes ATP?", "mitochondria", ["ribosomes", "nucleus", "chloroplasts"]),
                     ("What makes proteins?", "ribosomes", ["nucleus", "mitochondria", "chloroplasts"]),
                     ("What stores DNA?", "nucleus", []),
                     ("What is the membrane made of?", "protein chains", ["a", "b", "c"]),   # made up
                     ("Що робить ядро?", "stores DNA", ["a", "b", "c"]),                      # wrong language
                 ]]
        items = generator.cards_to_questions(cards, material, "en", Settings(choice_ratio=0.5), random.Random(1))
        self.assertEqual([i["answer"].casefold() for i in items], ["mitochondria", "ribosomes", "nucleus"])
        choice = [i for i in items if i["kind"] == "choice"]
        self.assertTrue(choice)
        for i in choice:
            self.assertEqual(i["options"][i["correct_index"]], i["answer"])
            self.assertEqual(len(set(i["options"])), 4)
        self.assertEqual(items[2]["kind"], "text")    # no wrong answers -> typed answer

    def test_offline_generator_makes_both_kinds(self):
        settings = Settings(questions_per_chunk=4, choice_ratio=0.5)
        chunks = [extract.Chunk("part 1", SAMPLE)]
        # the template generator: used when the own network's weights are missing (tests/test_neural.py has the network)
        with mock.patch.object(llm, "available", return_value=False), mock.patch.object(neural, "load", return_value=None):
            items, by, note = generator.generate(chunks, "Biology", "cells.md", settings)
        self.assertEqual((by, note), ("offline", None))
        kinds = {i["kind"] for i in items}
        self.assertEqual(kinds, {"text", "choice"})
        for item in items:
            self.assertTrue(any(s in item["question"] for s in ("_____", "matches this description", "What is")))
            if item["kind"] == "choice":
                self.assertEqual(len(item["options"]), 4)
                self.assertEqual(item["options"][item["correct_index"]], item["answer"])


    def test_new_questions_skip_the_old_ones(self):
        settings = Settings(questions_per_chunk=4, choice_ratio=0.5)
        chunks = [extract.Chunk("part 1", SAMPLE)]
        with mock.patch.object(llm, "available", return_value=False):
            first, _, _ = generator.generate(chunks, "Biology", "cells.md", settings)
            second, _, _ = generator.generate(chunks, "Biology", "cells.md", settings,
                                              avoid=[q["question"] for q in first])
        self.assertTrue(second)
        self.assertFalse({q["question"] for q in first} & {q["question"] for q in second})

    def test_fresh_keeps_old_questions_when_nothing_new_is_left(self):
        items = [{"question": "What makes ATP?"}, {"question": "What stores DNA?"}]
        self.assertEqual(generator.fresh(items, ["what makes  ATP"]), [items[1]])   # case and spacing ignored
        self.assertEqual(generator.fresh(items, [i["question"] for i in items]), items)

    def test_ai_is_told_which_questions_to_avoid(self):
        settings = Settings()
        with mock.patch.object(llm, "mode", return_value="local"), \
             mock.patch.object(llm, "_local", return_value={"cards": []}) as local:
            llm.generate_questions(settings, "Bio", "a.pdf", "Mitochondria make ATP.", 3, "en",
                                   avoid=["What makes ATP?"])
        self.assertIn("What makes ATP?", local.call_args.args[2])

    def test_generate_reports_each_part(self):
        chunks = [extract.Chunk(f"page {i}", "Mitochondria make ATP. " * 200) for i in range(1, 4)]  # 3 parts
        calls = []
        with mock.patch.object(llm, "available", return_value=True), \
             mock.patch.object(llm, "mode", return_value="direct"), \
             mock.patch.object(llm, "generate_questions", return_value=[]), \
             mock.patch.object(llm, "generate_hard_cards", return_value=[]):
            generator.generate(chunks, "Bio", "a.pdf", Settings(), progress=lambda d, t: calls.append((d, t)))
        self.assertEqual(calls, [(0, 3), (1, 3), (2, 3)])


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))

    def test_markdown(self):
        path = self.dir / "notes.md"
        path.write_text(SAMPLE, encoding="utf-8")
        chunks = extract.extract(path)
        self.assertTrue(chunks)
        self.assertIn("Mitochondria", chunks[0].text)

    def test_docx_pptx_pdf(self):
        from docx import Document
        from pptx import Presentation
        import pymupdf

        doc = Document()
        doc.add_paragraph(SAMPLE)
        doc.save(self.dir / "a.docx")

        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Cells"
        slide.placeholders[1].text = "Mitochondria make ATP."
        deck.save(self.dir / "b.pptx")

        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text((72, 72), "Mitochondria make ATP.")
        pdf.save(self.dir / "c.pdf")
        pdf.close()

        self.assertIn("Mitochondria", extract.extract(self.dir / "a.docx")[0].text)
        slides = extract.extract(self.dir / "b.pptx")
        self.assertEqual(slides[0].location, "slide 1")
        pages = extract.extract(self.dir / "c.pdf")
        self.assertEqual(pages[0].location, "page 1")
        self.assertIn("ATP", pages[0].text)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        db.init()
        with db.connect() as conn:
            conn.executescript("DELETE FROM reviews; DELETE FROM questions; DELETE FROM materials;")

    def test_question_lifecycle(self):
        mid = db.start_material("/x/a.pdf", "Bio", "a.pdf", 1.0)
        now = time.time()
        db.add_questions(mid, "Bio", [
            {"kind": "text", "question": "Q1", "answer": "A1"},
            {"kind": "choice", "question": "Q2", "answer": "b", "options": ["a", "b", "c", "d"], "correct_index": 1},
        ], now=now - 10)
        db.finish_material(mid, "ready", 2, "offline")
        self.assertEqual(db.due_count(now), 2)

        q = db.next_question(now)
        self.assertEqual(q.question, "Q1")
        scheduler.review(q, "correct", now)
        db.update_schedule(q)
        db.add_review(q.id, "correct", 15, "A1", 3.2, "youtube", now)

        self.assertEqual(db.next_question(now).options, ["a", "b", "c", "d"])
        self.assertEqual(db.total_xp(), 15)
        self.assertEqual(db.day_summary()["answered"], 1)
        self.assertEqual(db.top_trigger_today(), ("youtube", 1))

    def test_reset_today_starts_the_daily_count_again(self):
        from types import SimpleNamespace
        from tollgate.app import Controller
        mid = db.start_material("/x/r.pdf", "Bio", "r.pdf", 1.0)
        db.add_questions(mid, "Bio", [{"kind": "text", "question": "Q", "answer": "A"}])
        qid = db.next_question(force=True).id
        now = time.time()
        for _ in range(3):
            db.add_review(qid, "correct", 10, "A", 2.0, "youtube", now - 1)
        db.add_review(qid, "skipped", -5, None, 1.0, "youtube", now - 1)

        settings = Settings(daily_limit=4, cooldown_minutes=0)
        fake = SimpleNamespace(settings=settings, toll=None, free_until=0.0, refresh=lambda: None)
        fake._today = lambda: Controller._today(fake)
        self.assertEqual(fake._today()["tolls"], 4)
        self.assertFalse(Controller._toll_allowed(fake, now))      # the limit is reached

        with mock.patch.object(Settings, "save"):
            Controller.reset_today(fake)
        self.assertEqual(fake._today(), {"answered": 0, "correct": 0, "skipped": 0, "tolls": 0, "xp": 0})
        self.assertTrue(Controller._toll_allowed(fake, now))
        # history, XP and the streak are untouched
        self.assertEqual(db.day_summary()["tolls"], 4)
        self.assertEqual(db.total_xp(), 25)
        self.assertEqual(db.answered_per_day(1)[date.today().isoformat()], 3)

    def test_default_daily_limit(self):
        self.assertEqual(Settings().daily_limit, 18)

    def test_changed_file_replaces_its_questions(self):
        mid = db.start_material("/x/b.pdf", "Bio", "b.pdf", 1.0)
        db.add_questions(mid, "Bio", [{"kind": "text", "question": "old", "answer": "a"}])
        same = db.start_material("/x/b.pdf", "Bio", "b.pdf", 2.0)
        self.assertEqual(mid, same)
        self.assertEqual(db.question_count(), 0)

    def test_demo_does_not_come_back_while_own_files_are_processing(self):
        from tollgate.app import DEMO_PATH, Controller
        db.start_material("/x/notes.pdf", "Bio", "notes.pdf", 1.0)   # being processed: 0 questions so far
        Controller._seed_demo(None)
        self.assertIsNone(db.material_by_path(DEMO_PATH))
        with db.connect() as conn:
            conn.execute("DELETE FROM materials")
        Controller._seed_demo(None)                                  # a fresh start still gets the demo
        self.assertIsNotNone(db.material_by_path(DEMO_PATH))

    def test_scanner_shows_the_file_and_its_progress_while_it_works(self):
        from tollgate.scanner import MaterialScanner
        folder = Path(tempfile.mkdtemp(prefix="tollgate-study-"))
        path = folder / "Bio" / "notes.md"
        path.parent.mkdir()
        path.write_text(SAMPLE, encoding="utf-8")
        scanner = MaterialScanner(Settings(study_folder=str(folder)))
        seen = []

        def fake_generate(chunks, subject, title, settings, progress=None, avoid=(), combined=False):
            progress(0, 2)
            seen.append((db.material_by_path(str(path))["status"], scanner.progress()))
            progress(1, 2)
            return [{"kind": "text", "question": "Q", "answer": "A"}], "local AI", None

        with mock.patch("tollgate.scanner.generate", side_effect=fake_generate):
            scanner._process(path, "Bio", path.stat().st_mtime)
        scanner.stop()
        self.assertEqual(seen, [("processing", {str(path): (0, 2)})])
        self.assertEqual(scanner.progress(), {})
        self.assertEqual(db.material_by_path(str(path))["status"], "ready")

    def _material_with_questions(self, n: int, path: str = "/x/learn.md") -> int:
        mid = db.start_material(path, "Bio", Path(path).name, 1.0)
        db.add_questions(mid, "Bio", [{"kind": "text", "question": f"Q{i}", "answer": f"A{i}"} for i in range(n)])
        db.finish_material(mid, "ready", n, "local AI")
        return mid

    def _answer(self, mid: int, verdicts: list[str]) -> None:
        with db.connect() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM questions WHERE material_id = ? ORDER BY id", (mid,))]
        for qid, verdict in zip(ids, verdicts):
            db.add_review(qid, verdict, 10 if verdict == "correct" else 0, None, None, None)

    def test_new_questions_after_18_correct(self):
        mid = self._material_with_questions(25)
        self._answer(mid, ["correct"] * 17 + ["wrong", "partial", "skipped"])
        self.assertEqual(db.learned_counts()[mid], 17)
        self.assertFalse(db.wants_new_questions(mid, 18))
        with db.connect() as conn:   # the same question answered correctly again does not count twice
            first = conn.execute("SELECT MIN(id) FROM questions WHERE material_id = ?", (mid,)).fetchone()[0]
        db.add_review(first, "correct", 10, None, None, None)
        self.assertFalse(db.wants_new_questions(mid, 18))
        self._answer(mid, ["correct"] * 18)
        self.assertEqual(db.learned_counts()[mid], 18)
        self.assertTrue(db.wants_new_questions(mid, 18))
        self.assertFalse(db.wants_new_questions(mid, 0))       # 0 = never

    def test_small_file_needs_all_its_questions(self):
        mid = self._material_with_questions(5, "/x/small.md")
        self._answer(mid, ["correct"] * 4)
        self.assertFalse(db.wants_new_questions(mid, 18))
        self._answer(mid, ["correct"] * 5)
        self.assertTrue(db.wants_new_questions(mid, 18))
        self.assertEqual(db.learned_target(5, 18), 5)
        self.assertEqual(db.learned_target(40, 18), 18)

    def test_demo_and_unfinished_files_never_ask_for_new_questions(self):
        mid = self._material_with_questions(3, "/x/demo.md")
        db.finish_material(mid, "ready", 3, "demo")
        self._answer(mid, ["correct"] * 3)
        self.assertFalse(db.wants_new_questions(mid, 18))
        db.finish_material(mid, "processing", 3, "local AI")
        self.assertFalse(db.wants_new_questions(mid, 18))

    def test_regenerated_file_gets_different_questions_and_a_fresh_count(self):
        from tollgate.scanner import MaterialScanner
        folder = Path(tempfile.mkdtemp(prefix="tollgate-study-"))
        path = folder / "Bio" / "cells.md"
        path.parent.mkdir()
        path.write_text(SAMPLE, encoding="utf-8")
        scanner = MaterialScanner(Settings(study_folder=str(folder), questions_per_chunk=4))
        with mock.patch.object(llm, "available", return_value=False):
            scanner._process(path, "Bio", path.stat().st_mtime)
            mid = db.material_by_path(str(path))["id"]
            old = set(db.question_texts(mid))
            self._answer(mid, ["correct"] * len(old))
            self.assertTrue(db.wants_new_questions(mid, 18))
            with mock.patch.object(scanner, "scan"):    # process right here instead of in the background
                scanner.regenerate(mid)
            scanner._process(path, "Bio", path.stat().st_mtime)
        scanner.stop()
        row = db.material_by_path(str(path))
        new = set(db.question_texts(row["id"]))
        self.assertEqual(row["status"], "ready")
        self.assertTrue(new)
        self.assertFalse(old & new)
        self.assertEqual(db.learned_counts().get(row["id"], 0), 0)
        self.assertFalse(db.wants_new_questions(row["id"], 18))
        self.assertEqual(db.total_xp(), 10 * len(old))          # XP and history stay

    def test_regenerate_leaves_files_that_are_still_being_processed(self):
        from tollgate.scanner import MaterialScanner
        mid = self._material_with_questions(3, "/x/busy.md")
        scanner = MaterialScanner(Settings())
        scanner._busy.add("/x/busy.md")
        with mock.patch.object(scanner, "scan"):
            self.assertEqual(scanner.regenerate([mid]), 0)
        scanner.stop()
        self.assertEqual(len(db.question_texts(mid)), 3)

    def test_combined_folder_makes_questions_from_all_its_files(self):
        from tollgate.scanner import MaterialScanner
        folder = Path(tempfile.mkdtemp(prefix="tollgate-study-"))
        topic = folder / "Bio" / "Cells"
        topic.mkdir(parents=True)
        half = len(SAMPLE) // 2
        (topic / "lecture.md").write_text(SAMPLE[:half], encoding="utf-8")
        (topic / "notes.txt").write_text(SAMPLE[half:], encoding="utf-8")
        (folder / "Bio" / "other.md").write_text(SAMPLE, encoding="utf-8")   # not in the combined folder
        settings = Settings(study_folder=str(folder), combined_folders=[str(topic)], questions_per_chunk=6)
        scanner = MaterialScanner(settings)
        sources = {s.title: s for s in scanner.sources()}
        self.assertEqual(set(sources), {"Cells/", "other.md"})
        cells = sources["Cells/"]
        self.assertEqual((cells.subject, len(cells.files)), ("Bio", 2))

        seen = {}

        def fake_generate(chunks, subject, title, settings, progress=None, avoid=(), combined=False):
            seen.update(locations={c.location.split(" · ")[0] for c in chunks}, combined=combined, title=title)
            return generator.offline_questions(chunks, title, settings), "offline", None

        with mock.patch("tollgate.scanner.generate", side_effect=fake_generate):
            scanner._process(cells.path, cells.subject, cells.signature, cells.files)
        self.assertEqual(seen, {"locations": {"lecture.md", "notes.txt"}, "combined": True, "title": "Cells/"})
        row = db.material_by_path(str(topic))
        self.assertEqual(row["status"], "ready")
        self.assertGreater(row["n_questions"], 0)

        # editing one file changes the folder's signature, so the folder is made again
        before = cells.signature
        os.utime(topic / "notes.txt", (time.time() + 5, time.time() + 5))
        self.assertNotEqual({s.title: s for s in scanner.sources()}["Cells/"].signature, before)

        # separating the folder: the combined material goes, the files come back one by one
        settings.combined_folders = []
        self.assertEqual({s.title for s in scanner.sources()}, {"lecture.md", "notes.txt", "other.md"})
        db.forget_missing_materials({str(s.path) for s in scanner.sources()})
        self.assertIsNone(db.material_by_path(str(topic)))
        scanner.stop()

    def test_formulas_numbers_and_give_away_questions(self):
        material = "Newton's second law: the net force equals mass times acceleration (F = ma). g is about 9.8 m/s2."
        self.assertTrue(generator.grounded("F=ma", material))
        self.assertTrue(generator.grounded("9.8 m/s^2", material))
        self.assertFalse(generator.grounded("6.67", material))
        self.assertTrue(generator.grounded("целулоза", "Клітинна стінка рослин складається з целюлози."))   # a typo
        self.assertFalse(generator.grounded("хітин", "Клітинна стінка рослин складається з целюлози."))
        self.assertIsNone(generator.card({"question": "What property of objects is called inertia?", "answer": "Inertia",
                                          "wrong_answers": [], "explanation": "", "location": ""}, "f"))

    def test_self_check_compares_the_two_answers(self):
        self.assertTrue(generator.agrees("raises interest rates", "raises its policy interest rate"))
        self.assertTrue(generator.agrees("в мітохондріях", "Мітохондрії"))
        self.assertTrue(generator.agrees("1945", "in 1945"))
        self.assertTrue(generator.agrees("mitochondria", None))          # no second answer: keep
        self.assertFalse(generator.agrees("ні, не має власної ДНК", "-"))
        self.assertFalse(generator.agrees("Raycast", "Animation Event"))
        self.assertTrue(generator.agrees("фіксована довжина", "- Фіксована довжина"))   # a list dash, not "-"
        self.assertFalse(generator.agrees("Контракт", "- "))

    def test_settings_with_the_old_default_model_move_to_the_new_one(self):
        from tollgate import config, hardware
        import json
        with mock.patch.object(hardware, "total_memory", return_value=16 * hardware.GIB):
            for saved, expected in [("qwen3.5:2b-q4_K_M", config.DEFAULT_LOCAL_MODEL), ("llama3.2:3b", "llama3.2:3b")]:
                config.settings_path().write_text(json.dumps({"local_model": saved}), encoding="utf-8")
                self.assertEqual(Settings.load().local_model, expected)
        with mock.patch.object(hardware, "total_memory", return_value=8 * hardware.GIB):   # a laptop keeps the small one
            config.settings_path().write_text(json.dumps({"local_model": "qwen3.5:2b-q4_K_M"}), encoding="utf-8")
            self.assertEqual(Settings.load().local_model, "qwen3.5:2b-q4_K_M")
        config.settings_path().unlink()

    def test_first_start_picks_the_model_the_ram_can_run(self):
        from tollgate import config, hardware
        for gib, model in [(16, "qwen3.5:4b"), (7.5, "qwen3.5:2b-q4_K_M"), (4, "qwen3.5:2b-q4_K_M")]:
            if config.settings_path().exists():
                config.settings_path().unlink()
            with mock.patch.object(hardware, "total_memory", return_value=int(gib * hardware.GIB)):
                settings = Settings.load()
            self.assertEqual((settings.local_model, settings.ai_engine), (model, "neural"), gib)   # own network first
        config.settings_path().unlink()

    def test_cards_the_self_check_dashes_in_a_list_are_asked_again_alone(self):
        cards = [{"question": f"Q{i}?", "answer": a, "explanation": f"s{i}"} for i, a in enumerate(["alpha", "beta", "gamma"])]
        with mock.patch.object(llm, "verify_cards", side_effect=[["alpha", "-", "-"], ["beta"], ["-"]]) as verify:
            kept = generator._self_checked(Settings(), cards)
        self.assertEqual([c["answer"] for c in kept], ["alpha", "beta"])
        self.assertEqual(verify.call_count, 3)

    def test_a_self_check_that_answers_dash_to_everything_is_asked_card_by_card(self):
        cards = [{"question": "Q1?", "answer": "alpha", "explanation": "s1"},
                 {"question": "Q2?", "answer": "beta", "explanation": "s2"}]
        with mock.patch.object(llm, "verify_cards", side_effect=[["-", "-"], ["alpha"], ["-"]]) as verify:
            kept = generator._self_checked(Settings(), cards)
        self.assertEqual([c["answer"] for c in kept], ["alpha"])
        self.assertEqual(verify.call_count, 3)

    def test_one_card_per_quoted_sentence(self):
        quote = "Unity has UnityEngine.Pool.ObjectPool<T>."
        cards = [{"question": f"Q{i}?", "answer": a, "explanation": quote} for i, a in enumerate(["ObjectPool", "T"])]
        cards.append({"question": "Q3?", "answer": "x", "explanation": "Another sentence."})
        self.assertEqual([c["answer"] for c in generator.one_per_fact(cards)], ["ObjectPool", "x"])

    def test_filler_words_are_taken_off_answers(self):
        for raw, clean in [("Використовувати Mathf.Clamp", "Mathf.Clamp"), ("[inertia]", "inertia"),
                           ("Use FixedUpdate", "FixedUpdate"), ("«Руська правда»", "Руська правда")]:
            c = generator.card({"question": "Q?", "answer": raw, "wrong_answers": [], "explanation": "", "location": ""}, "f")
            self.assertEqual(c["answer"], clean)

    def test_locations_are_mapped_to_the_real_labels(self):
        labels = ["a.pdf · page 1", "a.pdf · page 9", "b.pdf · page 9", "b.pdf · page 10"]
        self.assertEqual(generator.place("[a.pdf · page 1]", labels), "a.pdf · page 1")
        self.assertEqual(generator.place("[b.pdf] page 10", labels), "b.pdf · page 10")
        self.assertEqual(generator.place("page 10", labels), "b.pdf · page 10")
        self.assertEqual(generator.place("page 9", labels), "")          # two files have a page 9
        self.assertEqual(generator.place("[Course notes] p. 12", labels), "")
        self.assertEqual(generator.place("page 3", []), "page 3")        # nothing to check against
        c = generator.card({"question": "Q?", "answer": "A", "wrong_answers": [], "explanation": "",
                            "location": "[a.pdf · page 1]"}, "Topic/", labels)
        self.assertEqual(c["source"], "Topic/ · a.pdf · page 1")

    def test_cards_that_copy_the_materials_own_exercises_are_dropped(self):
        material = ("Generic: any skeleton, for tanks and robots.\n"
                    "Q4.6. A tank with a turret and tracks: Humanoid or Generic? Why?")
        self.assertTrue(generator.exercise("Tank with turret and tracks: Humanoid or Generic?", material))
        self.assertFalse(generator.exercise("Which rig type suits any skeleton?", material))

    def test_repeated_questions_are_dropped(self):
        items = [{"kind": "text", "question": "What is ATP?", "answer": "a"},
                 {"kind": "text", "question": "What is  ATP", "answer": "a"},
                 {"kind": "text", "question": "What is DNA?", "answer": "b"}]
        self.assertEqual([i["question"] for i in generator.fresh(items, [])], ["What is ATP?", "What is DNA?"])
        two_files = [{"kind": "text", "question": "What is an empty container in a scene?", "answer": "GameObject"},
                     {"kind": "text", "question": "Which object is an empty container in a scene?", "answer": "GameObject"},
                     {"kind": "text", "question": "What does every GameObject in a scene have?", "answer": "Transform"},
                     {"kind": "text", "question": "Which method runs once when an object is created?", "answer": "Awake"},
                     {"kind": "text", "question": "Which method runs every time a component is enabled?", "answer": "OnEnable"}]
        self.assertEqual([i["answer"] for i in generator.fresh(two_files, [])],
                         ["GameObject", "Transform", "Awake", "OnEnable"])

    def test_ai_is_told_when_material_comes_from_several_files(self):
        with mock.patch.object(llm, "mode", return_value="local"), \
                mock.patch.object(llm, "_local", return_value={"cards": []}) as local:
            llm.generate_questions(Settings(), "Bio", "Cells/", "text", 4, "en", combined=True)
        self.assertIn("several files", local.call_args[0][2])

    def test_forget_missing_materials(self):
        db.start_material("/x/gone.pdf", "Bio", "gone.pdf", 1.0)
        keep = db.start_material("/x/kept.pdf", "Bio", "kept.pdf", 1.0)
        self.assertEqual(db.forget_missing_materials({"/x/kept.pdf"}), 1)
        self.assertEqual([m["id"] for m in db.list_materials()], [keep])


if __name__ == "__main__":
    unittest.main()
