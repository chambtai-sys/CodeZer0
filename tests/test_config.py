import json
import tempfile
import unittest
from pathlib import Path

from codezer0.config import ConfigError, load_config


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults(self):
        cfg = load_config(self.workspace, env={})
        self.assertEqual(cfg.base_url, "https://api.openai.com/v1")
        self.assertEqual(cfg.mode, "build")
        self.assertEqual(cfg.sandbox, "workspace-write")
        self.assertIsNone(cfg.api_key)
        self.assertFalse(cfg.read_only)

    def test_file_then_env_then_flags_precedence(self):
        (self.workspace / "codezer0.json").write_text(
            json.dumps({"model": "file-model", "max_steps": 7, "mode": "plan"})
        )
        cfg = load_config(
            self.workspace,
            env={"CODEZER0_MODEL": "env-model"},
            overrides={"model": "flag-model"},
        )
        self.assertEqual(cfg.model, "flag-model")
        self.assertEqual(cfg.max_steps, 7)
        self.assertEqual(cfg.mode, "plan")
        self.assertTrue(cfg.read_only)

    def test_env_api_key_fallbacks(self):
        cfg = load_config(self.workspace, env={"OPENAI_API_KEY": "sk-test"})
        self.assertEqual(cfg.api_key, "sk-test")
        cfg = load_config(
            self.workspace,
            env={"OPENAI_API_KEY": "sk-openai", "CODEZER0_API_KEY": "sk-zero"},
        )
        self.assertEqual(cfg.api_key, "sk-zero")

    def test_home_env(self):
        cfg = load_config(self.workspace, env={"CODEZER0_HOME": "/tmp/cz-home"})
        self.assertEqual(cfg.sessions_dir, Path("/tmp/cz-home/sessions"))

    def test_invalid_values_rejected(self):
        with self.assertRaises(ConfigError):
            load_config(self.workspace, env={}, overrides={"mode": "yolo"})
        with self.assertRaises(ConfigError):
            load_config(self.workspace, env={}, overrides={"sandbox": "none"})
        (self.workspace / "codezer0.json").write_text("{not json")
        with self.assertRaises(ConfigError):
            load_config(self.workspace, env={})

    def test_base_url_trailing_slash_stripped(self):
        cfg = load_config(
            self.workspace, env={"CODEZER0_BASE_URL": "http://localhost:11434/v1/"}
        )
        self.assertEqual(cfg.base_url, "http://localhost:11434/v1")


if __name__ == "__main__":
    unittest.main()
