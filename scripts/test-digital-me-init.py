#!/usr/bin/env python3
"""Run digital-me-init against a fake weknora CLI in every connection state."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

INIT = Path(__file__).resolve().parents[1] / "digital-me/skills/digital-me-init/scripts/init.py"
KB = "11111111-2222-3333-4444-555555555555"
FAKE = """#!{python}
import json, os, sys
state, args = os.environ["FAKE"], sys.argv[3:]
if args[:2] == ["profile", "list"]:
    data = [] if state == "connect" else [dict(name="remote", host="https://kb.example.com", current=True)]
elif args[0] == "doctor":
    data = dict(checks=[dict(name="base_url_reachable", status="fail" if state == "unreachable" else "ok"),
                        dict(name="auth_credential", status="ok" if state == "ready" else "fail")])
else:
    data = [dict(id="{kb}", name="Notes")]
print(json.dumps(dict(ok=True, data=data)))
"""


class InitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "me"
        self.bin = Path(temp.name) / "bin"
        self.bin.mkdir()

    def run_init(self, state, *args):
        cli = self.bin / "weknora"
        if state != "install":
            cli.write_text(FAKE.format(python=sys.executable, kb=KB))
            cli.chmod(0o755)
        return subprocess.run([sys.executable, str(INIT), "--target", str(self.root), *args], text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, env={"PATH": str(self.bin), "FAKE": state})

    def test_status_reports_each_state_without_writing(self):
        for state, step in (("install", "install"), ("connect", "connect"), ("unreachable", "unreachable"),
                            ("login", "login"), ("ready", "configure")):
            with self.subTest(state):
                run = self.run_init(state, "--status")
                self.assertEqual(json.loads(run.stdout)["next"], step)
                self.assertFalse(self.root.exists())

    def test_missing_cli_asks_where_weknora_runs(self):
        run = self.run_init("install")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("--mode local", run.stderr)
        self.assertNotIn("docker compose", run.stderr)

    def test_remote_needs_no_server_install(self):
        run = self.run_init("install", "--mode", "remote")
        self.assertIn("go build", run.stderr)
        self.assertIn("profile add remote", run.stderr)
        self.assertNotIn("docker compose", run.stderr)
        self.assertFalse(self.root.exists())

    def test_connected_cli_is_not_reinstalled(self):
        run = self.run_init("connect", "--mode", "remote")
        self.assertNotIn("go build", run.stderr)

    def test_configure_writes_workspace_once(self):
        run = self.run_init("ready", "--kb", KB, "--web", "https://kb.example.com/")
        self.assertEqual(run.returncode, 0, run.stderr)
        config = self.root / "config.yaml"
        text = config.read_text()
        self.assertIn(f"knowledge_base_id: {KB}\n", text)
        self.assertIn("wiki_web: https://kb.example.com\n", text)
        self.assertNotIn(": <", text)
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertTrue((self.root / "tools/wiki.py").is_file())
        self.assertIn("tools/wiki.py list --brief", (self.root / "AGENTS.md").read_text())
        (self.root / "AGENTS.md").write_text("mine\n")
        again = self.run_init("ready", "--kb", KB, "--web", "https://other.example.com")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(config.read_text(), text)
        self.assertEqual((self.root / "AGENTS.md").read_text(), "mine\n")

    def test_unknown_knowledge_base_is_rejected(self):
        run = self.run_init("ready", "--kb", "nope", "--web", "https://kb.example.com")
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(self.root.exists())

    def test_local_markdown_needs_no_weknora(self):
        self.root.mkdir()
        (self.root / "config.yaml").write_text("wiki_backend: Markdown\nwiki_index: wiki/index.md\n")
        run = self.run_init("install")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("`wiki/index.md`", (self.root / "AGENTS.md").read_text())


if __name__ == "__main__":
    unittest.main()
