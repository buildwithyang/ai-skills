#!/usr/bin/env python3
"""Run digital-me-init in temporary folders, with a fake weknora CLI for that backend."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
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
        return subprocess.run([sys.executable, str(INIT), "--target", str(self.root), "--backend", "weknora", *args], text=True,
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


class MarkdownTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "me"

    def init(self, *args):
        return subprocess.run([sys.executable, str(INIT), "--target", str(self.root), *args], text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})

    def next(self):
        return json.loads(self.init("--status").stdout)["next"]

    def tool(self, name, *args, **env):
        return subprocess.run([sys.executable, "tools/" + name, *args], cwd=self.root, text=True, capture_output=True,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.base), **env})

    def export(self):
        data = self.base / "export"
        (data / "system").mkdir(parents=True)
        (data / "system/IDENTITY.md").write_text("---\ntitle: IDENTITY\nsummary: me\n---\nreal\n")
        (data / "sources").mkdir()
        (data / "sources/a b.md").write_text("firmware upgrade lost network\n")
        (data / "project").mkdir()
        (data / "project/car.md").write_text(
            "---\ntitle: Car\nsummary: when fixing the car\n---\nfirmware\n\n## 来源\n- [a](<../sources/a b.md>)\n")
        return data

    def test_asks_before_creating(self):
        self.assertEqual(self.next(), "choose")
        run = self.init()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("--start", run.stderr)
        self.assertFalse(self.root.exists())

    def test_new_creates_templates_and_asks_for_identity(self):
        run = self.init("--start", "new")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.next(), "identity")
        page = self.root / "wiki/system/IDENTITY.md"
        page.write_text(page.read_text().replace("## 长期目标", "- 我是测试用户\n\n## 长期目标"))
        self.assertEqual(self.next(), "schema")
        (self.root / "wiki/system/SCHEMA.md").write_text("---\ntitle: SCHEMA\nsummary: x\n---\nmine\n")
        self.assertEqual(self.next(), "ready")

    def test_join_never_creates_pages_that_could_replace_real_ones(self):
        self.assertEqual(self.init("--start", "join").returncode, 0)
        self.assertEqual([p.name for p in (self.root / "wiki").iterdir()], [".stignore"])
        self.assertEqual(self.next(), "wait_sync")

    def test_import_folder_and_archive(self):
        data = self.export()
        archive = self.base / "export.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(data, arcname=".")
        for source in (data, archive):
            with self.subTest(source.name):
                self.root = self.base / ("from-" + source.name)
                run = self.init("--start", "import", "--from", str(source))
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIn("real", (self.root / "wiki/system/IDENTITY.md").read_text())
                self.assertEqual(self.next(), "ready")
                self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)

    def test_bad_imports_leave_nothing_behind(self):
        (self.base / "empty").mkdir()
        evil = self.base / "evil.tar.gz"
        with tarfile.open(evil, "w:gz") as tar:
            tar.add(self.export() / "system/IDENTITY.md", arcname="../outside.md")
        for source in ("empty", "evil.tar.gz", "missing"):
            with self.subTest(source):
                run = self.init("--start", "import", "--from", str(self.base / source))
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse((self.root / "config.yaml").exists())
                self.assertEqual([p.name for p in (self.root / "wiki").iterdir()], [])
        self.assertFalse((self.base / "outside.md").exists())

    def test_existing_data_is_not_overwritten(self):
        page = self.root / "wiki/system/IDENTITY.md"
        page.parent.mkdir(parents=True)
        page.write_text("keep me\n")
        self.assertNotEqual(self.init("--start", "new").returncode, 0)
        self.assertNotEqual(self.init("--start", "import", "--from", str(self.export())).returncode, 0)
        self.assertEqual(self.init("--start", "join").returncode, 0)
        self.assertEqual(page.read_text(), "keep me\n")
        self.assertNotEqual(self.init("--start", "new").returncode, 0)

    def test_search_ranks_and_check_reports(self):
        self.init("--start", "import", "--from", str(self.export()))
        found = self.tool("notes.py", "search", "firmware", "network", "--flag").stdout
        self.assertLess(found.index("project/car.md"), found.index("sources/a b.md"))
        self.assertIn("命中 2/3", found)
        self.assertIn("没有命中", self.tool("notes.py", "search", "nothing-here").stdout)
        wiki = self.root / "wiki"
        (wiki / "life/x.md").write_text("[gone](nope.md)\nappKey: abc123def456\n")
        (wiki / "life/x.sync-conflict-20260101-000000-AAAAAAA.md").write_text("old")
        (wiki / ".stversions").mkdir()
        (wiki / ".stversions/old.md").write_text("firmware")
        report = self.tool("notes.py", "check").stdout
        for text in ("断链 nope.md", "缺 title", "缺来源", "明文凭据", "同步冲突"):
            self.assertIn(text, report)
        self.assertNotIn("abc123def456", report)
        self.assertNotIn("stversions", report + self.tool("notes.py", "search", "firmware").stdout)
        self.assertEqual(self.next(), "conflicts")

    def test_file_moves_inbox_only_and_keeps_originals(self):
        self.init("--start", "import", "--from", str(self.export()))
        note = self.root / "wiki/inbox/note.md"
        note.write_text("new")
        self.assertEqual(self.tool("notes.py", "file", "wiki/inbox/note.md").returncode, 0)
        self.assertEqual((self.root / "wiki/sources/note.md").read_text(), "new")
        note.write_text("other")
        self.assertNotEqual(self.tool("notes.py", "file", "wiki/inbox/note.md").returncode, 0)
        self.assertNotEqual(self.tool("notes.py", "file", "wiki/system/IDENTITY.md").returncode, 0)
        self.assertNotEqual(self.tool("notes.py", "file", "wiki/inbox/../system/IDENTITY.md").returncode, 0)
        self.assertEqual((self.root / "wiki/sources/note.md").read_text(), "new")

    def test_snapshot_is_private_and_complete(self):
        self.init("--start", "import", "--from", str(self.export()))
        path = Path(self.tool("notes.py", "snapshot").stdout.strip())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with tarfile.open(path) as tar:
            self.assertIn("sources/a b.md", tar.getnames())

    def test_chats_need_consent_but_not_codex(self):
        self.init("--start", "join")
        self.assertNotEqual(self.tool("conversations.py").returncode, 0)
        self.assertEqual(self.tool("conversations.py", "--enable").returncode, 0)
        folder = self.base / ".claude/projects" / "".join(c if c.isascii() and c.isalnum() else "-" for c in str(self.root))
        folder.mkdir(parents=True)
        now = json.loads((self.root / ".local/digest.json").read_text())["consent"]
        stamp = now[:19] + "." + "999999" + "+00:00"
        rows = [dict(type="user", cwd=str(self.root), timestamp=stamp, message=dict(role="user", content="remember tea"))]
        (folder / "11111111-2222-3333-4444-555555555555.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        import time
        time.sleep(1.1)
        run = self.tool("conversations.py")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("remember tea", run.stdout, (stamp, (folder / "11111111-2222-3333-4444-555555555555.jsonl").stat().st_mtime, str(self.root)))

    def test_sync_explains_install_and_cron_needs_workspace(self):
        self.assertNotEqual(self.init("--cron").returncode, 0)
        self.init("--start", "join")
        if not Path("/usr/bin/syncthing").exists():
            self.assertIn("syncthing", self.init("--sync").stderr)


if __name__ == "__main__":
    unittest.main()
