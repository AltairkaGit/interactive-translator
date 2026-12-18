import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import app
import engine


class EditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db_path = Path(temp.name) / "test.sqlite"
        override = patch.object(app, "db_path", db_path)
        override.start()
        self.addCleanup(override.stop)
        self.initial = [{"gap": "", "source": "Тест.", "target": "🚀 Go. Go now.", "locked": 0},
                        {"gap": "\n", "source": "Далее.", "target": "Next.", "locked": 0}]
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, revision INTEGER, body TEXT)")
            db.execute("INSERT INTO documents VALUES ('doc',1,?)", (app.pack(self.initial, ""),))

    def selection(self, **kwargs):
        return app.Apply(**dict({"revision": 1, "segment": 0, "start": 6, "end": 8,
                                 "selected": "Go", "replacement": "Start"}, **kwargs))

    def test_repeated_word_after_emoji_and_normalization_fallback(self):
        with patch.object(engine, "translate", return_value="Go. Start now."), \
             patch.object(engine, "contextual_translation", return_value="Next."):
            result = app.apply("doc", self.selection())
        self.assertEqual(result["segments"][0]["target"], "🚀 Go. Start now.")
        self.assertEqual(result["segments"][0]["locked"], len("🚀 Go. Start"))
        self.assertTrue(result["notice"])
        with self.assertRaises(HTTPException) as exc:
            app.apply("doc", self.selection())
        self.assertEqual(exc.exception.status_code, 409)

    def test_spanning_sentences_and_failed_inference_do_not_change_document(self):
        with self.assertRaises(HTTPException):
            app.checked("doc", self.selection(start=2, selected="Go. Go"))
        with patch.object(engine, "translate", return_value="🚀 Go. Start now."), \
             patch.object(engine, "contextual_translation", side_effect=engine.ModelError("unavailable")):
            with self.assertRaises(engine.ModelError):
                app.apply("doc", self.selection())
        self.assertEqual(app.read("doc"), (1, self.initial, ""))


if __name__ == "__main__":
    unittest.main()
