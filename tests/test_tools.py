import tempfile
import unittest
from pathlib import Path

from codezer0.config import Config
from codezer0.tools import ToolContext, execute_tool, tool_schemas


class ToolTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        self.config = Config(workspace=self.workspace, approval="never")
        self.ctx = ToolContext(self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def tool(self, name, **args):
        return execute_tool(self.ctx, name, args)


class TestReadWriteEdit(ToolTestCase):
    def test_write_then_read_with_line_numbers(self):
        result = self.tool("write", path="a/b.txt", content="one\ntwo\nthree\n")
        self.assertIn("Wrote", result)
        out = self.tool("read", path="a/b.txt")
        self.assertIn("1\tone", out)
        self.assertIn("3\tthree", out)

    def test_read_offset_and_limit(self):
        self.tool("write", path="f.txt", content="\n".join(str(i) for i in range(1, 21)))
        out = self.tool("read", path="f.txt", offset=5, limit=3)
        self.assertIn("5\t5", out)
        self.assertIn("7\t7", out)
        self.assertNotIn("8\t8", out)
        self.assertIn("more lines", out)

    def test_read_missing_file(self):
        self.assertIn("Error", self.tool("read", path="nope.txt"))

    def test_edit_unique_replace_and_diff(self):
        self.tool("write", path="f.py", content="x = 1\ny = 2\n")
        out = self.tool("edit", path="f.py", old_text="x = 1", new_text="x = 42")
        self.assertIn("Edited", out)
        self.assertIn("-x = 1", out)
        self.assertIn("+x = 42", out)
        self.assertEqual((self.workspace / "f.py").read_text(), "x = 42\ny = 2\n")

    def test_edit_rejects_missing_and_ambiguous(self):
        self.tool("write", path="f.txt", content="same\nsame\n")
        self.assertIn("not found", self.tool("edit", path="f.txt", old_text="zzz", new_text="q"))
        out = self.tool("edit", path="f.txt", old_text="same", new_text="diff")
        self.assertIn("occurs 2 times", out)


class TestConfinement(ToolTestCase):
    def test_escape_rejected(self):
        for path in ("../outside.txt", "../../etc/passwd", "/etc/passwd"):
            out = self.tool("read", path=path)
            self.assertIn("escapes the workspace", out, path)

    def test_write_escape_rejected(self):
        out = self.tool("write", path="../evil.txt", content="x")
        self.assertIn("escapes the workspace", out)
        self.assertFalse((self.workspace.parent / "evil.txt").exists())

    def test_full_access_allows_outside(self):
        self.config.sandbox = "full-access"
        outside = Path(self.tmp.name).parent / "codezer0-outside-test.txt"
        try:
            out = self.tool("write", path=str(outside), content="hi")
            self.assertIn("Wrote", out)
            self.assertEqual(outside.read_text(), "hi")
        finally:
            outside.unlink(missing_ok=True)


class TestBashGrepList(ToolTestCase):
    def test_bash_exit_code_and_output(self):
        out = self.tool("bash", command="echo hello-from-bash")
        self.assertIn("exit code: 0", out)
        self.assertIn("hello-from-bash", out)

    def test_bash_failure(self):
        out = self.tool("bash", command="exit 3")
        self.assertIn("exit code: 3", out)

    def test_bash_timeout(self):
        out = self.tool("bash", command="sleep 5", timeout=1)
        self.assertIn("timed out", out)

    def test_grep_and_list_files(self):
        self.tool("write", path="src/main.py", content="# TODO fix this\nprint('hi')\n")
        self.tool("write", path="README.md", content="nothing here\n")
        out = self.tool("grep", pattern="TODO")
        self.assertIn("src/main.py:1", out)
        self.assertIn("TODO fix this", out)
        listing = self.tool("list_files")
        self.assertIn("src/main.py", listing)
        self.assertIn("README.md", listing)
        only_py = self.tool("list_files", glob="*.py")
        self.assertNotIn("README.md", only_py)


class TestModesAndApprovals(ToolTestCase):
    def test_plan_mode_blocks_mutations(self):
        self.config.mode = "plan"
        self.assertIn("plan mode", self.tool("write", path="x.txt", content="x"))
        self.assertIn("plan mode", self.tool("bash", command="echo hi"))
        names = [s["function"]["name"] for s in tool_schemas(read_only=True)]
        self.assertEqual(names, ["read", "grep", "list_files"])

    def test_read_only_sandbox_blocks_mutations(self):
        self.config.sandbox = "read-only"
        self.assertIn("read-only", self.tool("edit", path="x", old_text="a", new_text="b"))

    def test_approval_denied(self):
        self.config.approval = "ask"
        ctx = ToolContext(self.config, approve=lambda action, detail: False)
        out = execute_tool(ctx, "bash", {"command": "echo hi"})
        self.assertIn("denied approval", out)

    def test_approval_missing_noninteractive(self):
        self.config.approval = "ask"
        ctx = ToolContext(self.config, approve=None)
        out = execute_tool(ctx, "write", {"path": "x.txt", "content": "x"})
        self.assertIn("needs approval", out)
        self.assertFalse((self.workspace / "x.txt").exists())

    def test_unknown_tool(self):
        self.assertIn("unknown tool", self.tool("frobnicate"))


if __name__ == "__main__":
    unittest.main()
