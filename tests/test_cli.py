import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from codezer0.cli import _extract_subcommand, main


class TestSubcommandParsing(unittest.TestCase):
    def test_subcommand_first(self):
        self.assertEqual(_extract_subcommand(["doctor"]), ("doctor", []))
        self.assertEqual(
            _extract_subcommand(["run", "fix it"]), ("run", ["fix it"])
        )

    def test_flags_before_subcommand(self):
        self.assertEqual(
            _extract_subcommand(["--demo", "doctor"]), ("doctor", ["--demo"])
        )
        self.assertEqual(
            _extract_subcommand(["--model", "x", "--plan", "run", "go"]),
            ("run", ["--model", "x", "--plan", "go"]),
        )

    def test_plain_prompt_is_not_a_subcommand(self):
        self.assertEqual(
            _extract_subcommand(["fix", "the", "bug"]),
            (None, ["fix", "the", "bug"]),
        )


class TestCliEndToEnd(unittest.TestCase):
    def test_demo_run_and_doctor_and_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            workspace.mkdir()
            env = {"CODEZER0_HOME": str(Path(tmp) / "home")}
            with mock.patch.dict(os.environ, env):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(
                        ["--demo", "-C", str(workspace), "run", "show me"]
                    )
                self.assertEqual(code, 0)
                self.assertIn("Demo complete", out.getvalue())
                self.assertTrue((workspace / "codezer0-demo" / "hello.py").is_file())

                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["--demo", "-C", str(workspace), "doctor"])
                self.assertEqual(code, 0)
                self.assertIn("[PASS] python", out.getvalue())
                self.assertIn("All good.", out.getvalue())

                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["sessions"])
                self.assertEqual(code, 0)
                self.assertIn("show me", out.getvalue())


if __name__ == "__main__":
    unittest.main()
