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
        self.assertEqual(gamify.xp_for("wrong", fast=True), 0)
        self.assertEqual(gamify.xp_for("partial", fast=True), 0)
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
        with mock.patch.object(llm, "available", return_value=False):
            items, by, note = generator.generate(chunks, "Biology", "cells.md", settings)
        self.assertEqual((by, note), ("offline", None))
        kinds = {i["kind"] for i in items}
        self.assertEqual(kinds, {"text", "choice"})
        for item in items:
            self.assertTrue(any(s in item["question"] for s in ("_____", "matches this description", "What is")))
            if item["kind"] == "choice":
                self.assertEqual(len(item["options"]), 4)
                self.assertEqual(item["options"][item["correct_index"]], item["answer"])


    def test_generate_reports_each_part(self):
        chunks = [extract.Chunk(f"page {i}", "Mitochondria make ATP. " * 200) for i in range(1, 4)]  # 3 parts
        calls = []
        with mock.patch.object(llm, "available", return_value=True), \
             mock.patch.object(llm, "mode", return_value="direct"), \
             mock.patch.object(llm, "generate_questions", return_value=[]):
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

        def fake_generate(chunks, subject, title, settings, progress=None):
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

    def test_forget_missing_materials(self):
        db.start_material("/x/gone.pdf", "Bio", "gone.pdf", 1.0)
        keep = db.start_material("/x/kept.pdf", "Bio", "kept.pdf", 1.0)
        self.assertEqual(db.forget_missing_materials({"/x/kept.pdf"}), 1)
        self.assertEqual([m["id"] for m in db.list_materials()], [keep])


if __name__ == "__main__":
    unittest.main()
