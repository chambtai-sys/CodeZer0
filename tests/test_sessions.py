import tempfile
import unittest
from pathlib import Path

from codezer0.sessions import Session, find_session, latest_session, list_sessions


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "sessions"
        self.workspace = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_record_and_load(self):
        session = Session.create(self.dir, self.workspace, "test-model")
        session.record_message({"role": "user", "content": "hello zer0"})
        session.record_message({"role": "assistant", "content": "hi!"})
        loaded = Session.open(session.path).load_messages()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["content"], "hello zer0")

    def test_clear_event_drops_history(self):
        session = Session.create(self.dir, self.workspace, "m")
        session.record_message({"role": "user", "content": "before"})
        session.record_event("clear")
        session.record_message({"role": "user", "content": "after"})
        loaded = session.load_messages()
        self.assertEqual([m["content"] for m in loaded], ["after"])

    def test_list_find_latest(self):
        first = Session.create(self.dir, self.workspace, "m1")
        first.record_message({"role": "user", "content": "first prompt"})
        second = Session.create(self.dir, self.workspace, "m2")
        second.record_message({"role": "user", "content": "second prompt"})

        infos = list_sessions(self.dir)
        self.assertEqual(len(infos), 2)
        previews = {info.preview for info in infos}
        self.assertEqual(previews, {"first prompt", "second prompt"})

        found = find_session(self.dir, first.id)
        self.assertIsNotNone(found)
        self.assertEqual(found.id, first.id)
        self.assertIsNone(find_session(self.dir, "does-not-exist"))
        self.assertIsNotNone(latest_session(self.dir))

    def test_torn_last_line_tolerated(self):
        session = Session.create(self.dir, self.workspace, "m")
        session.record_message({"role": "user", "content": "ok"})
        with session.path.open("a", encoding="utf-8") as fh:
            fh.write('{"type": "message", "message": {"role": "user", "con')
        self.assertEqual(len(session.load_messages()), 1)


if __name__ == "__main__":
    unittest.main()
