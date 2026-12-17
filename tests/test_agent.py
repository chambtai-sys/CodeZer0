import tempfile
import unittest
from pathlib import Path

from codezer0.agent import Agent, expand_mentions, system_prompt
from codezer0.client import AssistantMessage, ToolCall
from codezer0.config import Config
from codezer0.demo import DemoModel
from codezer0.tools import ToolContext


class FakeModel:
    """Plays back a script of AssistantMessages, recording what it saw."""

    def __init__(self, script):
        self.script = list(script)
        self.seen_tools = []
        self.seen_messages = []

    def complete(self, messages, tools):
        self.seen_messages.append(messages)
        self.seen_tools.append([t["function"]["name"] for t in tools])
        if self.script:
            return self.script.pop(0)
        return AssistantMessage(content="(done)")


def make_agent(workspace, model, **config_kwargs):
    config = Config(workspace=workspace, approval="never", **config_kwargs)
    return Agent(config, model, ToolContext(config)), config


class TestAgentLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_tool_loop_until_final_answer(self):
        model = FakeModel(
            [
                AssistantMessage(
                    tool_calls=[
                        ToolCall("1", "write", {"path": "hi.txt", "content": "hello\n"})
                    ]
                ),
                AssistantMessage(
                    tool_calls=[ToolCall("2", "read", {"path": "hi.txt"})]
                ),
                AssistantMessage(content="Wrote and verified hi.txt."),
            ]
        )
        agent, _ = make_agent(self.workspace, model)
        answer = agent.run_turn("create hi.txt")
        self.assertEqual(answer, "Wrote and verified hi.txt.")
        self.assertEqual((self.workspace / "hi.txt").read_text(), "hello\n")
        # system + user + assistant + tool + assistant + tool + assistant
        self.assertEqual(len(agent.messages), 6)
        tool_results = [m for m in agent.messages if m["role"] == "tool"]
        self.assertIn("hello", tool_results[1]["content"])

    def test_plan_mode_offers_only_read_only_tools(self):
        model = FakeModel([AssistantMessage(content="Here is my plan.")])
        agent, _ = make_agent(self.workspace, model, mode="plan")
        agent.run_turn("plan something")
        self.assertEqual(model.seen_tools[0], ["read", "grep", "list_files"])

    def test_max_steps_stops_loop(self):
        looping = AssistantMessage(
            tool_calls=[ToolCall("x", "list_files", {"path": "."})]
        )
        model = FakeModel([looping] * 10)
        agent, _ = make_agent(self.workspace, model, max_steps=3)
        answer = agent.run_turn("loop forever")
        self.assertIn("Stopped after 3 steps", answer)

    def test_agents_md_loaded_into_system_prompt(self):
        (self.workspace / "AGENTS.md").write_text("Always use tabs. Project codename: Zer0.")
        config = Config(workspace=self.workspace)
        prompt = system_prompt(config)
        self.assertIn("Always use tabs", prompt)
        self.assertIn("AGENTS.md", prompt)

    def test_mention_inlines_file(self):
        (self.workspace / "notes.md").write_text("secret sauce recipe")
        out = expand_mentions("look at @notes.md please", self.workspace)
        self.assertIn("secret sauce recipe", out)
        # Unknown mentions and escapes are left alone.
        self.assertIn("@missing.md", expand_mentions("see @missing.md", self.workspace))
        self.assertIn("@../etc", expand_mentions("see @../etc/passwd", self.workspace))


class TestDemoModel(unittest.TestCase):
    def test_demo_exercises_real_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            agent, _ = make_agent(workspace, DemoModel())
            answer = agent.run_turn("show me what you can do")
            self.assertIn("Demo complete", answer)
            hello = workspace / "codezer0-demo" / "hello.py"
            self.assertTrue(hello.is_file())
            self.assertIn("def greet", hello.read_text())
            tool_results = [m["content"] for m in agent.messages if m["role"] == "tool"]
            self.assertTrue(
                any("hello, world" in result for result in tool_results),
                tool_results,
            )

    def test_demo_plan_mode_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            agent, _ = make_agent(workspace, DemoModel(), mode="plan")
            answer = agent.run_turn("plan it")
            self.assertIn("read-only", answer)
            self.assertFalse((workspace / "codezer0-demo").exists())


if __name__ == "__main__":
    unittest.main()
