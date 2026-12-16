"""Server tests and app→server round trips, with the Claude call mocked out (no network, no cost)."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

TMP = tempfile.mkdtemp(prefix="tollgate-server-test-")
os.environ["TOLLGATE_SERVER_DB"] = os.path.join(TMP, "codes.db")
os.environ.setdefault("XDG_DATA_HOME", TMP)

from fastapi.testclient import TestClient  # noqa: E402

from server import codes  # noqa: E402
from server.app import app  # noqa: E402
from tollgate import generator, llm  # noqa: E402
from tollgate.config import Settings  # noqa: E402
from tollgate.extract import Chunk  # noqa: E402

BASE = "http://tollgate.test"
FAKE_CARDS = {"cards": [
    {"question": "Which organelle makes ATP?", "answer": "mitochondria",
     "wrong_answers": ["ribosomes", "nucleus", "vacuole"], "explanation": "Mitochondria make ATP in every cell.",
     "location": "page 1"},
    {"question": "What does a ribosome make?", "answer": "proteins",
     "wrong_answers": ["lipids", "sugars", "DNA"], "explanation": "Ribosomes make proteins from amino acids.",
     "location": "page 2"},
]}
MATERIAL = "Mitochondria make ATP in every cell. Ribosomes make proteins from amino acids. " * 10


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.code = codes.create("test", files=1, checks=2, days=1)
        self.auth = {"Authorization": f"Bearer {self.code}"}
        self.body = {"subject": "Bio", "title": "a.pdf", "material": "Mitochondria make ATP.", "n": 2, "language": "en"}

    def test_health(self):
        self.assertTrue(self.client.get("/health").json()["ok"])

    def test_unknown_code_is_rejected(self):
        r = self.client.post("/v1/generate", json=self.body, headers={"Authorization": "Bearer TG-NOPE-NOPE"})
        self.assertEqual(r.status_code, 401)

    def test_generate_counts_and_enforces_the_limit(self):
        with mock.patch.object(llm, "_structured_call", return_value=FAKE_CARDS):
            first = self.client.post("/v1/generate", json=self.body, headers=self.auth)
            second = self.client.post("/v1/generate", json=self.body, headers=self.auth)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(first.json()["cards"]), 2)
        self.assertEqual(first.json()["remaining"]["files"], 0)
        self.assertEqual(second.status_code, 402)

    def test_failed_claude_call_is_refunded(self):
        with mock.patch.object(llm, "_structured_call", side_effect=llm.LLMError("boom")):
            r = self.client.post("/v1/generate", json=self.body, headers=self.auth)
        self.assertEqual(r.status_code, 502)
        self.assertEqual(codes.get(self.code)["used_files"], 0)

    def test_material_size_is_limited(self):
        r = self.client.post("/v1/generate", json={**self.body, "material": "x" * 20000}, headers=self.auth)
        self.assertEqual(r.status_code, 422)

    def test_disabled_code(self):
        codes.set_disabled(self.code)
        r = self.client.get("/v1/status", headers=self.auth)
        self.assertEqual(r.status_code, 401)


class AppThroughServerTests(unittest.TestCase):
    """The desktop app's llm/generator code talking to the server (HTTP routed into the test client)."""

    def setUp(self):
        self.client = TestClient(app)
        self.code = codes.create("round trip", files=1, checks=5, days=1)
        self.settings = Settings(access_code=self.code.lower(), server_url=BASE + "/", api_key="")
        def route(method, url, timeout=None, **kw):
            return self.client.request(method, url.replace(BASE, ""), **kw)

        self.patches = [mock.patch("httpx2.request", side_effect=route),
                        mock.patch.object(llm, "has_own_key", return_value=False),
                        mock.patch("tollgate.local_ai.ready", return_value=False)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_mode(self):
        self.assertEqual(llm.mode(self.settings), "server")
        self.assertEqual(llm.mode(Settings(api_key="")), "offline")

    def test_check_access(self):
        left = llm.check_access(self.settings)
        self.assertEqual((left["files"], left["checks"]), (1, 5))

    def test_generation_via_server_then_offline_when_the_limit_is_used(self):
        chunks = [Chunk("page 1", MATERIAL)]
        with mock.patch.object(llm, "_structured_call", return_value=FAKE_CARDS):
            items, by, note = generator.generate(chunks, "Bio", "a.pdf", self.settings)
            self.assertEqual((by, note), ("claude", None))
            self.assertEqual({i["kind"] for i in items}, {"text", "choice"})
            self.assertEqual([i["answer"].casefold() for i in items], ["mitochondria", "proteins"])

            items, by, note = generator.generate(chunks, "Bio", "a.pdf", self.settings)
        self.assertEqual(by, "neural")          # Tollgate's own network instead
        self.assertIn("limit", note)

    def test_grading_via_server(self):
        with mock.patch.object(llm, "_structured_call", return_value={"verdict": "partial", "feedback": "Close."}):
            result = llm.grade_answer(self.settings, "Q?", "mitochondria", "mitochondrion thing")
        self.assertEqual(result["verdict"], "partial")

    def test_bad_code_message(self):
        settings = Settings(access_code="TG-BAD0-CODE", server_url=BASE, api_key="")
        with self.assertRaises(llm.LLMError) as err:
            llm.check_access(settings)
        self.assertIn("not found", str(err.exception))


if __name__ == "__main__":
    unittest.main()
