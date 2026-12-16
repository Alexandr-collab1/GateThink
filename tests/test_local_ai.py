"""Free mode: local AI through Ollama (HTTP mocked) and the improved offline generator."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("XDG_DATA_HOME", tempfile.mkdtemp(prefix="tollgate-local-test-"))

from tollgate import generator, llm, local_ai  # noqa: E402
from tollgate.config import Settings  # noqa: E402
from tollgate.extract import Chunk  # noqa: E402


class FakeResponse:
    def __init__(self, status: int, body: dict | str):
        self.status_code = status
        self._body = body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        if isinstance(self._body, str):
            raise ValueError("not json")
        return self._body


QUESTIONS = {"cards": [{"question": "What makes ATP?", "answer": "mitochondria",
                        "wrong_answers": ["ribosomes", "nucleus", "vacuole"], "explanation": "", "location": "page 1"}]}


class LocalAITests(unittest.TestCase):
    def setUp(self):
        local_ai._cache.clear()
        local_ai._requests_since_unload = 0
        self.settings = Settings(ai_engine="ollama", local_model="qwen3.5:4b", api_key="", questions_per_chunk=1)
        self.own_key = mock.patch.object(llm, "has_own_key", return_value=False)
        self.own_key.start()
        # plenty of RAM, so the memory guard sends no unload requests of its own
        self.memory = mock.patch.object(local_ai, "available_memory", return_value=8 * 2**30)
        self.memory.start()

    def tearDown(self):
        self.own_key.stop()
        self.memory.stop()

    def test_model_is_unloaded_regularly_to_free_ollamas_prompt_cache(self):
        reply = FakeResponse(200, {"message": {"content": '{"verdict": "correct", "feedback": "Yes"}'}})
        with mock.patch("httpx2.post", return_value=reply) as post:
            for _ in range(local_ai.UNLOAD_EVERY + 1):
                local_ai.chat_json(self.settings, "sys", "user", llm.GRADE_SCHEMA, timeout=5)
        urls = [c.args[0] for c in post.call_args_list]
        self.assertEqual(urls.count("http://localhost:11434/api/generate"), 1)
        self.assertTrue(urls[local_ai.UNLOAD_EVERY].endswith("/api/generate"))
        unload = post.call_args_list[local_ai.UNLOAD_EVERY].kwargs["json"]
        self.assertEqual(unload, {"model": "qwen3.5:4b", "keep_alive": 0})

    def test_low_memory_unloads_the_model_first_and_refuses_if_still_low(self):
        reply = FakeResponse(200, {"message": {"content": '{"verdict": "correct", "feedback": "Yes"}'}})
        self.memory.stop()
        freed = [local_ai.LOW_MEMORY - 1, local_ai.LOW_MEMORY + 1]       # unloading freed enough
        with mock.patch.object(local_ai, "available_memory", side_effect=freed), \
             mock.patch.object(local_ai.time, "sleep"), \
             mock.patch("httpx2.post", return_value=reply) as post:
            local_ai.chat_json(self.settings, "sys", "user", llm.GRADE_SCHEMA, timeout=5)
        self.assertEqual([c.args[0].rsplit("/", 1)[1] for c in post.call_args_list], ["generate", "chat"])
        with mock.patch.object(local_ai, "available_memory", return_value=local_ai.MIN_MEMORY - 1), \
             mock.patch.object(local_ai.time, "sleep"), \
             mock.patch("httpx2.post", return_value=reply) as post:
            with self.assertRaises(local_ai.LocalAIError):
                local_ai.chat_json(self.settings, "sys", "user", llm.GRADE_SCHEMA, timeout=5)
        self.assertNotIn("/api/chat", [c.args[0][-9:] for c in post.call_args_list])
        self.memory.start()

    def test_status_when_ollama_is_off(self):
        with mock.patch("httpx2.get", side_effect=local_ai.httpx2.ConnectError("refused")):
            self.assertEqual(local_ai.status(self.settings)["running"], False)
            self.assertEqual(llm.mode(self.settings), "offline")

    def test_status_model_missing_then_ready(self):
        tags = {"models": [{"name": "llama3.2:3b"}]}
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)):
            s = local_ai.status(self.settings, fresh=True)
        self.assertEqual((s["running"], s["model_ready"]), (True, False))
        tags["models"].append({"name": "qwen3.5:4b"})
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)):
            self.assertTrue(local_ai.status(self.settings, fresh=True)["model_ready"])
            self.assertEqual(llm.mode(self.settings), "local")
            self.assertEqual(llm.mode(Settings(ai_engine="neural", api_key="")), "offline")

    def test_generation_through_ollama(self):
        tags = {"models": [{"name": "qwen3.5:4b"}]}
        reply = FakeResponse(200, {"message": {"content": json.dumps(QUESTIONS)}})
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)), \
             mock.patch("httpx2.post", return_value=reply) as post:
            items, by, note = generator.generate([Chunk("page 1", "Mitochondria make ATP.")], "Bio", "a.pdf",
                                                 self.settings)
        self.assertEqual((by, note, items[0]["answer"]), ("local AI", None, "mitochondria"))
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["model"], "qwen3.5:4b")
        self.assertIn("properties", sent["format"])      # the JSON schema is passed to Ollama

    def test_self_check_removes_unsupported_cards(self):
        tags = {"models": [{"name": "qwen3.5:4b"}]}
        cards = {"cards": [
            # in the material word for word, but the question is paired with the wrong fact:
            # only the model's own check of each card against its sentence can catch this
            {"question": "What do ribosomes read to make ATP?", "answer": "messenger RNA",
             "wrong_answers": ["DNA", "lipids", "glucose"], "explanation": "", "location": "page 1"},
            {"question": "What makes ATP?", "answer": "mitochondria",
             "wrong_answers": ["ribosomes", "nucleus", "vacuole"], "explanation": "", "location": "page 1"},
        ]}
        check = {"results": [{"card": 1, "answer": "proteins"}, {"card": 2, "answer": "Mitochondria"}]}
        replies = [FakeResponse(200, {"message": {"content": json.dumps(cards)}}),
                   FakeResponse(200, {"message": {"content": json.dumps(check)}}),
                   # card 1 failed in the list: asked again alone before it is dropped
                   FakeResponse(200, {"message": {"content": json.dumps({"results": [{"card": 1, "answer": "proteins"}]})}}),
                   FakeResponse(200, {"message": {"content": json.dumps({"results": []})}})]     # the test check
        material = "Mitochondria make ATP. Ribosomes read messenger RNA to make proteins."
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)), \
             mock.patch("httpx2.post", side_effect=replies) as post:
            items, by, _ = generator.generate([Chunk("page 1", material)], "Bio", "a.pdf", self.settings)
        self.assertEqual([i["answer"].casefold() for i in items], ["mitochondria"])
        self.assertEqual(post.call_args.kwargs["json"]["options"]["temperature"], 0.0)   # checking is deterministic
        self.assertEqual(post.call_args.kwargs["json"]["options"]["num_ctx"], local_ai.NUM_CTX)

    def test_cards_whose_question_and_answer_come_from_different_places_are_dropped(self):
        material = ("Mitochondria are organelles that make most of the cell's ATP.\n" + "Filler sentence here. " * 6 +
                    "\nRibosomes read messenger RNA to build proteins.")
        right = {"question": "Which organelles make most of the ATP?", "answer": "mitochondria",
                 "explanation": "Mitochondria are organelles that make most of the cell's ATP."}
        mixed = {"question": "Which organelles make most of the ATP?", "answer": "messenger RNA", "explanation": ""}
        made_up_quote = {**right, "explanation": "Mitochondria are powered by sunlight in every animal."}
        self.assertTrue(generator.supported(right, material))
        self.assertFalse(generator.supported(mixed, material))
        self.assertFalse(generator.supported(made_up_quote, material))
        self.assertTrue(generator.grounded("ядрі", "Ядро зберігає ДНК."))       # word forms still match

    def test_distractors_that_mix_alphabets_are_dropped(self):
        # a real 4B reply: Greek and Russian letters inside a Ukrainian word
        c = generator.card({"question": "Що таке клітина?", "answer": "Найменша одиниця життя",
                            "wrong_answers": ["Тканина", "Оргάνизм", "XML-файл"]}, "bio.md")
        self.assertEqual(c["wrong"], ["Тканина", "XML-файл"])
        self.assertFalse(generator.garbled("Update'і та α-спіраль"))

    def test_a_wrong_answer_from_the_answers_own_sentence_is_dropped(self):
        # a real 4B card: "Build Settings" is part of the right path, so it is not a wrong answer
        c = generator.card({"question": "Де сцену потрібно додати, щоб LoadScene не давав помилок?",
                            "answer": "Scenes In Build",
                            "wrong_answers": ["File Profiles", "Build Settings", "Game Objects"],
                            "explanation": "Сцена має бути додана в File → Build Profiles / Build Settings → "
                                           "Scenes In Build, інакше LoadScene видасть помилку."}, "a.pdf")
        self.assertEqual(c["wrong"], ["File Profiles", "Game Objects"])

    def test_a_cut_off_reply_keeps_its_complete_cards(self):
        cut = '{"cards": [{"question": "A?", "answer": "a"}, {"question": "B?", "answer": "b"}, {"question": "C'
        self.assertEqual(local_ai.salvage(cut), {"cards": [{"question": "A?", "answer": "a"},
                                                           {"question": "B?", "answer": "b"}]})
        self.assertIsNone(local_ai.salvage('{"cards": [{"quest'))

    def test_a_model_that_stops_early_gets_a_second_try(self):
        tags = {"models": [{"name": "qwen3.5:4b"}]}
        one = {"cards": [QUESTIONS["cards"][0]]}
        replies = [FakeResponse(200, {"message": {"content": json.dumps(one)}})] * 2 + \
                  [FakeResponse(200, {"message": {"content": json.dumps({"results": []})}})] * 2
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)), \
             mock.patch("httpx2.post", side_effect=replies) as post:
            generator.generate([Chunk("page 1", "Mitochondria make ATP.")], "Bio", "a.pdf",
                               Settings(ai_engine="ollama", local_model="qwen3.5:4b", questions_per_chunk=6))
        temps = [c.kwargs["json"]["options"]["temperature"] for c in post.call_args_list]
        self.assertEqual(temps, [0.2, 0.5, 0.0, 0.0])    # generate, retry, self-check, test check

    def test_think_flag_is_dropped_for_models_without_it(self):
        replies = [FakeResponse(400, '{"error":"model does not support thinking (think)"}'),
                   FakeResponse(200, {"message": {"content": '{"verdict": "correct", "feedback": "Yes"}'}})]
        with mock.patch("httpx2.post", side_effect=replies) as post:
            data = local_ai.chat_json(self.settings, "sys", "user", llm.GRADE_SCHEMA, timeout=5)
        self.assertEqual(data["verdict"], "correct")
        self.assertNotIn("think", post.call_args.kwargs["json"])

    def test_pull_reports_progress(self):
        lines = ['{"status":"pulling manifest"}', '{"status":"pulling","total":2097152,"completed":1048576}',
                 '{"status":"success"}']
        stream = mock.MagicMock()
        stream.__enter__.return_value.status_code = 200
        stream.__enter__.return_value.iter_lines.return_value = lines
        seen = []
        with mock.patch("httpx2.stream", return_value=stream):
            local_ai.pull(self.settings, seen.append)
        self.assertIn("1 / 2 MB (50%)", seen[1])
        self.assertTrue(seen[-1].startswith("✓"))

    def test_pull_error(self):
        stream = mock.MagicMock()
        stream.__enter__.return_value.status_code = 200
        stream.__enter__.return_value.iter_lines.return_value = ['{"error":"pull model manifest: file does not exist"}']
        with mock.patch("httpx2.stream", return_value=stream):
            with self.assertRaises(local_ai.LocalAIError):
                local_ai.pull(self.settings, lambda _: None)

    def test_missing_model_message(self):
        with mock.patch("httpx2.post", return_value=FakeResponse(404, '{"error":"model not found"}')):
            with self.assertRaises(local_ai.LocalAIError) as err:
                local_ai.chat_json(self.settings, "sys", "user", llm.GRADE_SCHEMA, timeout=5)
        self.assertIn("ollama pull qwen3.5:4b", str(err.exception))


class OfflineDefinitionTests(unittest.TestCase):
    UK = ("Клітина — найменша структурна і функціональна одиниця живого організму.\n"
          "Мітохондрії — органели, які виробляють більшість енергії клітини у формі АТФ.\n"
          "Рибосоми — органели, що синтезують білки з амінокислот.\n"
          "Ядро — це частина клітини, що зберігає генетичну інформацію.\n"
          "Фотосинтез — процес утворення органічних речовин на світлі.")

    def test_finds_definitions_and_writes_ukrainian_questions(self):
        chunks = [Chunk("page 1", self.UK)]
        terms = [d[0] for d in generator.definitions(chunks)]
        self.assertEqual(terms, ["Клітина", "Мітохондрії", "Рибосоми", "Ядро", "Фотосинтез"])
        nucleus = [d for d in generator.definitions(chunks) if d[0] == "Ядро"][0]
        self.assertFalse(nucleus[1].lower().startswith("це "))

        items = generator.offline_questions(chunks, "bio.pdf", Settings(questions_per_chunk=4, choice_ratio=0.5))
        self.assertEqual({q["kind"] for q in items}, {"text", "choice"})
        self.assertTrue(all("відповідає опису" in q["question"] or "Що таке" in q["question"] for q in items))
        for q in items:
            if q["kind"] == "choice":
                self.assertEqual(len(set(q["options"])), 4)
                self.assertEqual(q["options"][q["correct_index"]], q["answer"])

    def test_language_detection(self):
        self.assertEqual(generator.language(self.UK), "uk")
        self.assertEqual(generator.language("Inflation is the rate at which prices rise."), "en")


if __name__ == "__main__":
    unittest.main()
