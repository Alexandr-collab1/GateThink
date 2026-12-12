"""Repeated facts, "wrong" options that are right, answers checked wrongly, the same question again and again.

Every case comes from a real run with the local model (qwen3.5:4b). No network, no display."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest import mock

if "tollgate-" not in os.environ.get("XDG_DATA_HOME", ""):     # never the real app data
    os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="tollgate-quality-test-")

from tollgate import db, extract, generator, grader, llm  # noqa: E402
from tollgate.config import Settings  # noqa: E402
from tollgate.db import Question  # noqa: E402
from tollgate.difficulty import EASY, HARD, MEDIUM  # noqa: E402

ECONOMICS = ("Inflation is a general rise in the price level of an economy over a period of time.\n"
             "When the price level rises, each unit of currency buys fewer goods and services, so inflation reduces "
             "the purchasing power of money.\n"
             "Central banks usually raise interest rates to slow inflation, because higher rates make borrowing more "
             "expensive.\n"
             "When borrowing becomes more expensive, households and firms spend less, and lower spending reduces demand.\n"
             "Deflation is a general fall in the price level; it can make consumers delay purchases because they "
             "expect lower prices.")
IMMUNE = ("The immune system protects the body from pathogens such as bacteria, viruses and fungi.\n"
          "Antibiotics kill bacteria but have no effect on viruses.\n"
          "B cells are lymphocytes that produce antibodies.")
RATES = ("Central banks usually raise interest rates to slow inflation, because higher rates make borrowing more "
         "expensive.")


def card(question, answer, quote, wrong=("taxes", "wages", "exports"), level="easy"):
    return generator.card({"question": question, "answer": answer, "wrong_answers": list(wrong),
                           "explanation": quote, "location": "", "level": level}, "notes.md")


class OneQuestionPerFactTests(unittest.TestCase):
    def test_the_same_sentence_is_asked_once(self):
        cards = [card("Why do central banks raise interest rates?", "to slow inflation", RATES),
                 card("What do central banks raise to slow inflation?", "interest rates", RATES)]
        self.assertEqual(len(generator.one_per_fact(cards)), 1)

    def test_a_hard_card_replaces_the_easy_card_on_its_sentence(self):
        easy = card("What do central banks raise to slow inflation?", "interest rates", RATES)
        other = card("What is deflation?", "general fall in the price level",
                     "Deflation is a general fall in the price level; it can make consumers delay purchases because "
                     "they expect lower prices.")
        hard = card("What do central banks raise when they want households and firms to spend less?", "interest rates",
                    RATES + " When borrowing becomes more expensive, households and firms spend less, and lower "
                            "spending reduces demand.", level="hard")
        self.assertEqual(generator.level_of(hard["question"], hard["answer"], hard["explanation"]), HARD)
        kept = generator.one_per_fact([easy, other, hard])
        self.assertEqual([c["question"] for c in kept], [other["question"], hard["question"]])   # order kept

    def test_same_answer_is_one_fact(self):
        a = card("What do ribosomes translate?", "messenger RNA", "Ribosomes translate messenger RNA into proteins.")
        b = card("Which molecule is read by ribosomes?", "messenger RNA", "Ribosomes read messenger RNA in the cytoplasm.")
        self.assertEqual(len(generator.one_per_fact([a, b])), 1)

    def test_different_facts_stay(self):
        cards = [card("What is inflation?", "general rise in the price level", ECONOMICS.split("\n")[0]),
                 card("What do households and firms do when borrowing becomes more expensive?", "spend less",
                      ECONOMICS.split("\n")[3])]
        self.assertEqual(len(generator.one_per_fact(cards)), 2)

    def test_generate_returns_no_repeated_fact(self):
        raw = [{"location": "part 1", "level": "easy", "question": "Why do central banks raise interest rates?",
                "answer": "to slow inflation", "wrong_answers": ["to raise wages", "to lower taxes", "to cut exports"],
                "explanation": RATES},
               {"location": "part 1", "level": "medium", "question": "What do central banks raise to slow inflation?",
                "answer": "interest rates", "wrong_answers": ["taxes", "wages", "exports"], "explanation": RATES},
               {"location": "part 1", "level": "easy", "question": "What is inflation?",
                "answer": "a general rise in the price level", "wrong_answers": ["a fall in wages", "a rise in taxes",
                                                                                  "a fall in exports"],
                "explanation": ECONOMICS.split("\n")[0]}]
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "mode", return_value="local"), \
                mock.patch.object(llm, "generate_questions", return_value=raw), \
                mock.patch.object(llm, "generate_hard_cards", return_value=[]), \
                mock.patch.object(generator, "_self_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(generator, "links_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(llm, "correct_options", side_effect=lambda settings, items: [None] * len(items)):
            items, _, _ = generator.generate([extract.Chunk("part 1", ECONOMICS)], "Eco", "notes.md", Settings())
        self.assertEqual(len(items), 2)
        self.assertEqual(sum("central banks" in i["question"] for i in items), 1)


class WrongOptionsThatAreRightTests(unittest.TestCase):
    def test_a_wrong_option_inside_the_answer_is_dropped(self):
        c = card("What does the immune system protect the body from?", "pathogens such as bacteria, viruses and fungi",
                 IMMUNE.split("\n")[0], wrong=["Diseases", "Viruses", "Germs only"])
        self.assertEqual(c["wrong"], ["Diseases", "Germs only"])         # real run: "Viruses" was a "wrong" option

    def test_a_wrong_option_containing_the_answer_is_dropped(self):
        c = card("What do B cells produce?", "antibodies", IMMUNE.split("\n")[2],
                 wrong=["antibodies and hormones", "enzymes", "hormones"])
        self.assertEqual(c["wrong"], ["enzymes", "hormones"])

    def test_a_wrong_option_the_material_states_about_the_subject(self):
        sentences = generator._sentences_of(ECONOMICS)
        self.assertTrue(generator.stated("What is inflation?", "Decrease in purchasing power", sentences))   # real run
        self.assertFalse(generator.stated("What is inflation?", "Fall in prices", sentences))     # that is deflation
        self.assertFalse(generator.stated("What is inflation?", "Increase in money supply", sentences))

    def test_a_card_that_lost_options_becomes_a_typed_answer(self):
        raw = [{"location": "part 1", "level": "easy", "question": "What is inflation?",
                "answer": "general rise in prices",
                "wrong_answers": ["Decrease in purchasing power", "Fall in prices", "Increase in money supply"],
                "explanation": ECONOMICS.split("\n")[0]}]
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "mode", return_value="local"), \
                mock.patch.object(llm, "generate_questions", return_value=raw), \
                mock.patch.object(llm, "generate_hard_cards", return_value=[]), \
                mock.patch.object(generator, "_self_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(generator, "links_checked", side_effect=lambda settings, cards: cards), \
                mock.patch.object(llm, "correct_options", side_effect=lambda settings, items: [None] * len(items)):
            items, _, _ = generator.generate([extract.Chunk("part 1", ECONOMICS)], "Eco", "notes.md",
                                             Settings(choice_ratio=1.0))
        self.assertEqual([i["kind"] for i in items], ["text"])
        self.assertNotIn("Decrease in purchasing power", str(items))


class TestTakenByTheModelTests(unittest.TestCase):
    BORROW = "When borrowing becomes more expensive, households and firms spend less, and lower spending reduces demand."

    def _cards(self):
        return [card("What is the result of higher borrowing costs for households?", "They spend less money",
                     self.BORROW, wrong=["Buy fewer goods", "Save all their income", "Borrow more quickly"]),
                card("What do central banks raise to slow inflation?", "interest rates", RATES),
                card("Which tax do households pay?", "income tax", RATES, wrong=["VAT", "tariffs", "duties"])]

    def _answer(self, right_for):
        """A fake model that marks as correct the options listed in right_for[question]."""
        def correct_options(settings, items):
            return [{i for i, o in enumerate(options) if o in right_for[question]} for _, question, options in items]
        return correct_options

    def test_a_synonym_of_the_answer_is_removed_and_a_card_without_its_answer_dropped(self):
        cards = self._cards()
        right = {cards[0]["question"]: {"They spend less money", "Buy fewer goods"},          # real run
                 cards[1]["question"]: {"interest rates"},
                 cards[2]["question"]: {"VAT"}}                       # the sentences do not give "income tax"
        with mock.patch.object(llm, "correct_options", side_effect=self._answer(right)):
            kept = generator.tests_taken(Settings(), cards, __import__("random").Random(1))
        self.assertEqual([c["answer"] for c in kept], ["They spend less money", "interest rates"])
        self.assertEqual(kept[0]["wrong"], ["Save all their income", "Borrow more quickly"])
        self.assertEqual(kept[1]["wrong"], ["taxes", "wages", "exports"])

    def test_no_result_or_an_error_keeps_the_cards(self):
        with mock.patch.object(llm, "correct_options", return_value=[None, None, None]):
            self.assertEqual(len(generator.tests_taken(Settings(), self._cards(), __import__("random").Random(1))), 3)
        with mock.patch.object(llm, "correct_options", side_effect=llm.LLMError("timeout")):
            self.assertEqual(len(generator.tests_taken(Settings(), self._cards(), __import__("random").Random(1))), 3)

    def test_the_model_sees_the_options_as_a_student_would(self):
        with mock.patch.object(llm, "_local", return_value={"results": [{"item": 1, "correct": ["B", "D"]}]}) as call, \
                mock.patch.object(llm, "mode", return_value="local"):
            picked = llm.correct_options(Settings(), [(self.BORROW, "Q?", ["a", "b", "c", "d"])])
        self.assertEqual(picked, [{1, 3}])
        self.assertIn("   B. b", call.call_args.args[2])


class LinkCheckTests(unittest.TestCase):
    QUOTE = ("The adaptive immune system responds more slowly but targets one specific pathogen. "
             "Lymphocytes are the white blood cells of the adaptive immune system.")

    def test_an_invented_link_is_dropped_and_a_real_one_kept(self):
        made_up = card("What targets a specific pathogen in the adaptive immune system?", "Lymphocytes", self.QUOTE,
                       level="hard")                                                   # real run, several times
        real = card("Which white blood cells belong to the system that targets one specific pathogen?", "Lymphocytes",
                    self.QUOTE, level="hard")
        easy = card("What do B cells produce?", "antibodies", IMMUNE.split("\n")[2])
        seen = []

        def verify(settings, cards):
            seen.extend(c["explanation"] for c in cards)
            return ["one specific pathogen" if "targets" in c["question"] and "white" not in c["question"] else "-"
                    for c in cards]
        with mock.patch.object(llm, "verify_cards", side_effect=verify):
            kept = generator.links_checked(Settings(), [made_up, real, easy])
        self.assertEqual(kept, [real, easy])
        # asked from the sentence without the answer only; the one that fails is asked again alone
        self.assertEqual(seen, ["The adaptive immune system responds more slowly but targets one specific pathogen."] * 3)


class BorrowedAnswerTests(unittest.TestCase):
    def test_a_question_without_the_answers_own_fact_is_not_supported(self):
        quote = ("The adaptive immune system responds more slowly but targets one specific pathogen. "
                 "Lymphocytes are the white blood cells of the adaptive immune system.")
        material = quote.replace(". ", ".\n")
        made_up = card("What targets a specific pathogen in the adaptive immune system?", "Lymphocytes", quote, level="hard")
        real = card("Which white blood cells belong to the system that targets one specific pathogen?", "Lymphocytes",
                    quote, level="hard")
        self.assertFalse(generator.supported(made_up, material))      # real run, three times
        self.assertTrue(generator.supported(real, material))

    def test_good_hard_cards_from_real_runs_pass(self):
        for question, answer, quote in [
            ("Which molecule stores the chemical energy generated by mitochondria?", "adenosine triphosphate (ATP)",
             "Mitochondria are membrane-bound organelles that generate most of the chemical energy needed by the cell. "
             "This energy is stored in a molecule called adenosine triphosphate (ATP)."),
            ("Which lymphocytes produce antibodies as part of the adaptive immune system?", "B cells",
             "Lymphocytes are the white blood cells of the adaptive immune system. B cells are lymphocytes that produce antibodies."),
            ("Де відбувається розщеплення глюкози і виробляються молекули з енергією?", "мітохондріях",
             "Клітинне дихання відбувається в мітохондріях і розщеплює глюкозу. Енергія, що вивільняється під час "
             "клітинного дихання, запасається в молекулах АТФ."),
        ]:
            c = generator.card({"question": question, "answer": answer, "wrong_answers": [], "explanation": quote,
                                "location": "", "level": "hard"}, "notes.md")
            self.assertTrue(generator.supported(c, quote.replace(". ", ".\n")), question)


class ShiftedAnswersTests(unittest.TestCase):
    """Real run: in a list of 9 history cards the model gave every card the answer of the next one."""
    CARDS = [{"question": "What did Louis XVI call in May 1789?", "answer": "Estates-General", "explanation": "s1"},
             {"question": "What did the Third Estate declare itself?", "answer": "National Assembly", "explanation": "s2"},
             {"question": "What did crowds storm on 14 July 1789?", "answer": "the Bastille", "explanation": "s3"},
             {"question": "In what year did France become a republic?", "answer": "1789", "explanation": "s4"}]

    def test_cards_failing_in_the_list_are_asked_again_alone(self):
        alone = {"s1": "the Estates-General", "s2": "the National Assembly", "s3": "the Bastille", "s4": "1792"}

        def verify(settings, cards):
            if len(cards) > 1:            # shifted by one; no answer for the last card
                return ["National Assembly", "the Bastille", "1792", None]
            return [alone[cards[0]["explanation"]]]
        with mock.patch.object(llm, "verify_cards", side_effect=verify):
            kept = generator._self_checked(Settings(), [dict(c) for c in self.CARDS])
        # the right cards stay; the wrong one ("1789" for 1792) that the list left unanswered is caught
        self.assertEqual([c["answer"] for c in kept], ["Estates-General", "National Assembly", "the Bastille"])

    def test_double_questions_are_dropped(self):
        self.assertIsNone(card("When was France in a deep financial crisis and did it mark the beginning of something?",
                               "1789", "The French Revolution began in 1789, when France was in a deep financial crisis."))
        self.assertIsNone(card("Коли почалася революція і чи була криза?", "1789", "x"))
        self.assertIsNone(card("Де відбувається розщеплення глюкози і яка органела відповідає за це?", "мітохондріях", "x"))
        self.assertIsNone(card("Which cells produce antibodies and what do they bind to?", "B cells", "x"))
        self.assertIsNotNone(card("Які речовини та явища необхідні для фотосинтезу?", "вуглекислий газ, вода і світло", "x"))
        self.assertIsNotNone(card("What did crowds in Paris storm on 14 July 1789?", "the Bastille",
                                  "On 14 July 1789 crowds in Paris stormed the Bastille, a royal fortress and prison."))


class QuotedSpanTests(unittest.TestCase):
    def test_a_compressed_answer_takes_the_quotes_words(self):
        golgi = "The Golgi apparatus modifies, sorts and packages proteins for transport out of the cell."
        self.assertEqual(generator.quoted_span("modifies sorts packs", golgi), "modifies, sorts and packages")  # real run
        self.assertEqual(generator.quoted_span("хімічну енергія", "енергія світла перетворюється на хімічну енергію глюкози"),
                         "хімічну енергію")

    def test_short_words_are_not_lost(self):
        self.assertEqual(generator.quoted_span("B cells", "B cells are lymphocytes that produce antibodies."), "B cells")
        self.assertEqual(generator.quoted_span("Cells", "B cells are lymphocytes that produce antibodies."), "Cells")
        antibiotics = "Antibiotics kill bacteria but have no effect on viruses."
        self.assertEqual(generator.quoted_span("No effect on viruses", antibiotics), "No effect on viruses")  # real run
        self.assertEqual(generator.quoted_span("no effect viruses", antibiotics), "no effect on viruses")

    def test_brackets_stay_whole(self):
        quote = "This energy is stored in a molecule called adenosine triphosphate (ATP)."
        self.assertEqual(generator.quoted_span("adenosine triphosphate (ATP)", quote), "adenosine triphosphate (ATP)")
        self.assertEqual(generator.quoted_span("adenosine triphosphate ATP", quote), "adenosine triphosphate (ATP)")

    def test_an_answer_not_in_order_or_too_long_stays(self):
        cpi = "The CPI measures the average change in prices paid by households for a basket of goods."
        self.assertEqual(generator.quoted_span("Average change in households prices", cpi),
                         "Average change in households prices")
        self.assertEqual(generator.quoted_span("general rise in prices", "Inflation is a general rise in the price level."),
                         "general rise in prices")       # the span would be 5 words


class RelationQuestionsTests(unittest.TestCase):
    def test_why_and_what_effect_are_medium(self):
        quote = "Deflation is a general fall in the price level; it can make consumers delay purchases because they expect lower prices."
        self.assertEqual(generator.level_of("Why might consumers delay purchases during deflation?", "they expect lower prices",
                                            quote), MEDIUM)
        self.assertEqual(generator.level_of("What effect does fever have on bacterial growth?", "slows it",
                                            "Fever raises body temperature, which slows the growth of many bacteria."), MEDIUM)
        self.assertEqual(generator.level_of("Яку функцію виконує компонент Rigidbody?", "передає об'єкт фізичному рушію",
                                            "Компонент Rigidbody передає об'єкт під керування фізичного рушія Unity."), MEDIUM)

    def test_amounts_times_and_terms_stay_easy(self):
        self.assertEqual(generator.level_of("How quickly does the innate immune system respond?", "within hours",
                                            "If pathogens get past these barriers, the innate immune system responds within hours."),
                         EASY)
        self.assertEqual(generator.level_of("Як часто викликається метод Update?", "один раз на кожен кадр",
                                            "Метод Update викликається один раз на кожен кадр гри."), EASY)
        self.assertEqual(generator.level_of("What did crowds in Paris storm on 14 July 1789?", "the Bastille",
                                            "On 14 July 1789 crowds in Paris stormed the Bastille, a royal fortress and prison."),
                         EASY)


class SpellingTests(unittest.TestCase):
    def test_the_answer_takes_the_quotes_spelling(self):
        quote = "Фотосинтез відбувається в хлоропластах рослинних клітин"
        self.assertEqual(generator.spelled_as_quote("В хлоропластих", quote), "В хлоропластах")    # real run
        self.assertEqual(generator.spelled_as_quote("Mitochondira", "Mitochondria generate energy."), "Mitochondria")

    def test_other_words_stay(self):
        quote = "Inflation reduces the purchasing power of money."
        self.assertEqual(generator.spelled_as_quote("Reduces its purchasing power", quote), "Reduces its purchasing power")
        self.assertEqual(generator.spelled_as_quote("deflation", quote), "deflation")      # another word, not a typo
        material = "Під час фотосинтезу енергія світла перетворюється на хімічну енергію глюкози.\nКлітинне дихання розщеплює глюкозу."
        self.assertEqual(generator.spelled_as_quote("Перетворення в глюкозу", material.split("\n")[0], material),
                         "Перетворення в глюкозу")       # real run: became "в глюкози"


def question(text, answer):
    return Question(1, 1, "S", "text", text, answer, None, None, None, None, 0.0, 0.0, 2.5, 0, 0, None)


class GradingTests(unittest.TestCase):
    def test_a_similar_word_is_not_a_typo(self):
        self.assertIsNone(grader.local_verdict("adenosine diphosphate", "adenosine triphosphate"))   # real run: "correct"
        self.assertIsNone(grader.local_verdict("hypothyroidism", "hyperthyroidism"))
        self.assertIsNone(grader.local_verdict("1944", "1945"))
        self.assertIsNone(grader.local_verdict("T cells", "B cells"))

    def test_typos_still_count(self):
        for student, reference in [("mitochondira", "mitochondria"), ("у хлоропластах", "в хлоропластах"),
                                   ("the Mitochondria", "mitochondria"), ("adenosine triphosphat", "adenosine triphosphate"),
                                   ("целулоза", "целюлоза")]:
            self.assertEqual(grader.local_verdict(student, reference), "correct", student)

    def test_part_of_the_answer_is_partial_even_if_the_ai_says_correct(self):
        ai = {"verdict": "correct", "feedback": "Great job! Ribosomes indeed translate mRNA."}
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "grade_answer", return_value=ai):
            self.assertEqual(grader.grade_text(question("What do ribosomes translate?", "messenger RNA"), "RNA",
                                               Settings()).verdict, "partial")
            self.assertEqual(grader.grade_text(question("What do ribosomes translate?", "messenger RNA"), "mRNA",
                                               Settings()).verdict, "correct")

    def test_the_ais_own_words_are_never_shown(self):
        ai = {"verdict": "wrong", "feedback": "The correct answer is glucose."}      # made up
        with mock.patch.object(llm, "available", return_value=True), \
                mock.patch.object(llm, "grade_answer", return_value=ai):
            grade = grader.grade_text(question("What stores the chemical energy?", "adenosine triphosphate"),
                                      "starch", Settings())
        self.assertEqual((grade.verdict, grade.feedback), ("wrong", ""))


class NextQuestionTests(unittest.TestCase):
    def setUp(self):
        db.init()
        with db.connect() as conn:
            conn.executescript("DELETE FROM reviews; DELETE FROM questions; DELETE FROM materials;")
        mid = db.start_material("/s/notes.md", "S", "notes.md", 1.0)
        self.now = time.time()
        self.ids = {}
        for name, level in [("easy1", EASY), ("easy2", EASY), ("medium", MEDIUM)]:
            db.add_questions(mid, "S", [{"kind": "text", "question": name, "answer": "a", "level": level}], now=self.now)
        with db.connect() as conn:
            for row in conn.execute("SELECT id, question FROM questions"):
                self.ids[row["question"]] = row["id"]

    def _set(self, name, due_in, asked_ago=None):
        with db.connect() as conn:
            conn.execute("UPDATE questions SET due_at = ?, last_review_at = ? WHERE id = ?",
                         (self.now + due_in, None if asked_ago is None else self.now - asked_ago, self.ids[name]))

    def test_a_due_question_comes_before_easy_ones_that_are_not_due(self):
        self._set("easy1", 86400, 60)
        self._set("easy2", 1800, 30)
        self._set("medium", -60)
        q = db.next_question(self.now, force=True, level=EASY)
        self.assertEqual(q.question, "medium")          # used to be easy2 again and again

    def test_not_due_the_one_asked_longest_ago(self):
        self._set("easy1", 86400, 3600)      # answered right an hour ago
        self._set("easy2", 1800, 30)         # answered wrong half a minute ago
        self._set("medium", 86400, 60)
        self.assertEqual(db.next_question(self.now, force=True, level=EASY).question, "easy1")
        self.assertEqual(db.next_question(self.now, force=True, level=EASY, strict=True).question, "easy1")
        self.assertEqual(db.next_question(self.now, force=True).question, "easy1")

    def test_without_force_only_due_questions(self):
        for name in ("easy1", "easy2", "medium"):
            self._set(name, 600)
        self.assertIsNone(db.next_question(self.now, level=EASY))


if __name__ == "__main__":
    unittest.main()
