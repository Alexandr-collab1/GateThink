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
        self.settings = Settings(local_model="qwen3.5:2b-q4_K_M", api_key="")
        self.own_key = mock.patch.object(llm, "has_own_key", return_value=False)
        self.own_key.start()

    def tearDown(self):
        self.own_key.stop()

    def test_status_when_ollama_is_off(self):
        with mock.patch("httpx2.get", side_effect=local_ai.httpx2.ConnectError("refused")):
            self.assertEqual(local_ai.status(self.settings)["running"], False)
            self.assertEqual(llm.mode(self.settings), "offline")

    def test_status_model_missing_then_ready(self):
        tags = {"models": [{"name": "llama3.2:3b"}]}
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)):
            s = local_ai.status(self.settings, fresh=True)
        self.assertEqual((s["running"], s["model_ready"]), (True, False))
        tags["models"].append({"name": "qwen3.5:2b-q4_K_M"})
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)):
            self.assertTrue(local_ai.status(self.settings, fresh=True)["model_ready"])
            self.assertEqual(llm.mode(self.settings), "local")
            self.assertEqual(llm.mode(Settings(use_local_ai=False, api_key="")), "offline")

    def test_generation_through_ollama(self):
        tags = {"models": [{"name": "qwen3.5:2b-q4_K_M"}]}
        reply = FakeResponse(200, {"message": {"content": json.dumps(QUESTIONS)}})
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)), \
             mock.patch("httpx2.post", return_value=reply) as post:
            items, by, note = generator.generate([Chunk("page 1", "Mitochondria make ATP.")], "Bio", "a.pdf",
                                                 self.settings)
        self.assertEqual((by, note, items[0]["answer"]), ("local AI", None, "mitochondria"))
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["model"], "qwen3.5:2b-q4_K_M")
        self.assertIn("properties", sent["format"])      # the JSON schema is passed to Ollama

    def test_self_check_removes_unsupported_cards(self):
        tags = {"models": [{"name": "qwen3.5:2b-q4_K_M"}]}
        cards = {"cards": [
            {"question": "What carries the code for respiration?", "answer": "messenger RNA",
             "wrong_answers": ["DNA", "lipids", "glucose"], "explanation": "", "location": "page 1"},
            {"question": "What makes ATP?", "answer": "mitochondria",
             "wrong_answers": ["ribosomes", "nucleus", "vacuole"], "explanation": "", "location": "page 1"},
        ]}
        check = {"results": [{"card": 1, "supported": False}, {"card": 2, "supported": True}]}
        replies = [FakeResponse(200, {"message": {"content": json.dumps(cards)}}),
                   FakeResponse(200, {"message": {"content": json.dumps(check)}})]
        material = "Mitochondria make ATP. Ribosomes read messenger RNA to make proteins."
        with mock.patch("httpx2.get", return_value=FakeResponse(200, tags)), \
             mock.patch("httpx2.post", side_effect=replies) as post:
            items, by, _ = generator.generate([Chunk("page 1", material)], "Bio", "a.pdf", self.settings)
        self.assertEqual([i["answer"].casefold() for i in items], ["mitochondria"])
        self.assertEqual(post.call_args.kwargs["json"]["options"]["temperature"], 0.0)   # checking is deterministic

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
        self.assertIn("ollama pull qwen3.5:2b-q4_K_M", str(err.exception))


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
