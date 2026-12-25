#!/usr/bin/env python3
"""Run digital-me-init in temporary folders, with a fake weknora CLI for that backend."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile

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
        schema = self.root / "wiki/system/SCHEMA.md"
        schema.write_text("\n".join(l for l in schema.read_text().split("\n") if "待用户确认" not in l))
        self.assertEqual(self.next(), "ready")
        self.assertTrue((self.root / "wiki/总览.base").is_file())
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)

    def test_new_copies_existing_notes_and_leaves_them_alone(self):
        notes = self.base / "vault"
        for name in ("a/README.md", "b/README.md", ".obsidian/app.json", "node_modules/x.md"):
            (notes / name).parent.mkdir(parents=True, exist_ok=True)
            (notes / name).write_text(name)
        (notes / "link.md").symlink_to("/etc/hostname")
        before = sorted(p.as_posix() for p in notes.rglob("*"))
        run = self.init("--start", "new", "--from", str(notes))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("已复制 2 份", run.stdout)
        copied = self.root / "wiki/sources/vault"
        self.assertEqual(sorted(p.relative_to(copied).as_posix() for p in copied.rglob("*.md")), ["a/README.md", "b/README.md"])
        self.assertEqual(before, sorted(p.as_posix() for p in notes.rglob("*")))
        self.assertEqual(self.next(), "identity")
        self.assertIn("vault/a/README.md", self.tool("notes.py", "search", "a/README").stdout)
        self.root = notes / "me"
        self.assertIn("不能包含工作区", self.init("--start", "new", "--from", str(notes)).stderr)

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
                self.assertEqual(list(self.root.iterdir()), [])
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
        (wiki / "life/x.md").write_text("[gone](nope.md)\nappKey: abc123def456\n## A\n## A\n")
        (wiki / "life/x.sync-conflict-20260101-000000-AAAAAAA.md").write_text("old")
        (wiki / ".stversions").mkdir()
        (wiki / ".stversions/old.md").write_text("firmware")
        report = self.tool("notes.py", "check").stdout
        for text in ("断链 nope.md", "缺 title", "缺来源", "重复小节 A", "明文凭据", "同步冲突"):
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
        time.sleep(1.1)
        run = self.tool("conversations.py")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("remember tea", run.stdout, (stamp, (folder / "11111111-2222-3333-4444-555555555555.jsonl").stat().st_mtime, str(self.root)))

    def chatgpt_export(self):
        def node(parent, role, parts, when, **extra):
            return dict(parent=parent, message=dict(author=dict(role=role), create_time=when, metadata=extra.pop("metadata", {}),
                        content=dict(content_type=extra.pop("kind", "text"), parts=parts, **extra)))
        return [{}, dict(conversation_id="aaaaaaaa-1111-2222-3333-444444444444", title="Shop", create_time=1790000000, update_time=1790000100,
            current_node="n4", mapping=dict(
                n0=dict(parent=None, message=None),
                p=node("n0", "user", None, 1760000000, kind="user_editable_context", user_profile="I run a shop"),
                n1=node("p", "user", [dict(content_type="image_asset_pointer"), "stop ads, cost 38. api_key: abcd1234efgh"], 1760000001),
                n2=node("n1", "assistant", ["old draft"], 1760000002),
                h=node("n1", "user", ["hidden"], 1760000002, metadata=dict(is_visually_hidden_from_conversation=True)),
                n4=node("h", "assistant", ["ok \ue200cite\ue201" + "x" * 2000], 1760000003))),
            dict(id="bbbbbbbb-1111-2222-3333-444444444444", title="none", mapping=dict(a=node(None, "assistant", ["hi"], 1)))]

    def claude_export(self):
        def say(ident, parent, sender, text, when, kind="text"):
            return dict(uuid=ident, parent_message_uuid=parent, sender=sender, text="", created_at=when,
                        content=[dict(type="injected_prompt_block", prompt="injected"), dict(type=kind, text=text)], attachments=[])
        return [dict(uuid="cccccccc-1111-2222-3333-444444444444", name="", created_at="2026-10-01T08:00:00Z", updated_at="2026-10-02T08:00:00Z",
                     chat_messages=[say("m1", "00000000", "human", "learn Spanish", "2026-10-01T08:00:00Z"),
                                    say("m2", "m1", "assistant", "abandoned", "2026-10-01T08:00:01Z"),
                                    say("m3", "m1", "assistant", "chosen", "2026-10-01T08:00:02Z")])]

    def test_chat_exports_stay_local_and_readable(self):
        self.init("--start", "join")
        inner = self.base / "Conversations__1.zip"
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("conversations-000.json", json.dumps(self.chatgpt_export()))
        outer, chats, memory = (self.base / n for n in ("chatgpt.zip", "conversations-000.zip", "memories-000.zip"))
        with zipfile.ZipFile(outer, "w") as z:
            z.write(inner, inner.name)
            z.writestr("../../evil.json", "{}")
        with zipfile.ZipFile(chats, "w") as z:
            z.writestr("conversations.json", json.dumps(self.claude_export()))
            z.writestr("users.json", json.dumps([dict(email_address="someone@example.com")]))
        with zipfile.ZipFile(memory, "w") as z:
            z.writestr("memories/a1.json", json.dumps(dict(account_uuid="a1", conversations_memory="Likes tea")))
            z.writestr("projects/p1.json", json.dumps(dict(uuid="p1", name="Thesis", docs=[dict(filename="plan.md", content="Plan A")])))
        run = self.tool("chats.py", "import", str(outer), str(chats), str(memory))
        self.assertEqual(run.returncode, 0, run.stderr)
        for text in ("ChatGPT: 1", "Claude: 1", "记忆-ChatGPT", "记忆-Claude", "项目-Thesis", "跳过 1 段"):
            self.assertIn(text, run.stdout)
        shop = self.tool("chats.py", "read", "aaaaaaaa11112222").stdout
        self.assertIn("- ChatGPT · 2025-10-09 · aaaaaaaa11112222", shop)
        self.assertIn("stop ads, cost 38", shop)
        for text in ("old draft", "hidden", "abcd1234efgh", "cite"):
            self.assertNotIn(text, shop)
        self.assertLess(len(shop), 2000)
        self.assertGreater(len(self.tool("chats.py", "read", "--full", "aaaaaaaa11112222").stdout), 2000)
        spanish = self.tool("chats.py", "read", "cccccccc11112222").stdout
        self.assertIn("chosen", spanish)
        self.assertNotIn("abandoned", spanish)
        self.assertNotIn("injected", spanish)
        folder = self.root / ".local/chats"
        self.assertEqual({p.stat().st_mode & 0o777 for p in folder.glob("*.md")}, {0o600})
        self.assertNotIn("someone@example.com", "".join(p.read_text() for p in folder.glob("*.md")))
        self.assertIn("aaaaaaaa11112222", self.tool("chats.py", "search", "ads").stdout)
        self.tool("chats.py", "done", "aaaaaaaa11112222")
        self.tool("chats.py", "import", str(outer))
        self.assertNotIn("aaaaaaaa11112222", self.tool("chats.py", "list").stdout)
        self.assertEqual([p.name for p in (self.root / "wiki").iterdir()], [".stignore"])

    def test_chat_import_explains_wrong_files(self):
        self.init("--start", "join")
        manifest = self.base / "manifest.json"
        manifest.write_text(json.dumps(dict(data_files=[dict(export_url="x")])))
        self.assertIn("下载清单", self.tool("chats.py", "import", str(manifest)).stderr)
        broken = self.base / "conversations.json"
        broken.write_text("[{")
        self.assertIn("重新下载", self.tool("chats.py", "import", str(broken)).stderr)
        self.assertIn("找不到", self.tool("chats.py", "import", "nope.zip").stderr)
        notes = self.base / "memory.zip"
        with zipfile.ZipFile(notes, "w") as z:
            z.writestr("work.md", "I write code")
        self.assertEqual(self.tool("chats.py", "import", str(notes)).returncode, 0)
        self.assertIn("I write code", (self.root / ".local/chats/记忆-Claude.md").read_text())

    def workspace_with(self, **pages):
        self.init("--start", "import", "--from", str(self.export()))
        for name, data in pages.items():
            path = self.root / "wiki/sources" / name.replace("__", ".")
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return self.root / "wiki"

    def test_credentials_are_found_and_never_shown(self):
        samples = ["**密码**: abcd1234efgh", "| 密码 | abcd1234efgh |", "密码是 abcd1234efgh", "password: Ab$1234567",
                   "aws_secret_access_key = abcd1234efgh", "github_pat_abcd1234efgh5678", "AIzaabcd1234efgh5678",
                   "Authorization: Bearer abcd1234efgh5678ijkl", "postgres://u:abcd1234@host", "password: abcd1234$efgh"]
        self.workspace_with(a__md="\n".join(f"needle {s}" for s in samples),
                            b__md="token: 2026-01-31\ntoken: see below\nneedle 密码忘了, 2026 年再说\n")
        report = self.tool("notes.py", "check").stdout
        for n in range(1, len(samples) + 1):
            self.assertIn(f"a.md:{n}:", report, samples[n - 1])
        self.assertNotIn("b.md:", report)
        for sample in samples:
            shown = self.tool("notes.py", "search", sample.split()[0]).stdout
            for part in ("abcd1234", "1234567", "efgh"):
                self.assertNotIn(part, shown, sample)

    def test_check_never_cuts_credentials(self):
        wiki = self.workspace_with(z__md="password: abcd1234efgh")
        for n in range(80):
            (wiki / f"sources/{n}.pdf").write_bytes(b"%PDF")
            (wiki / f"life/{n}.md").write_text("[x](gone.md)")
        report = self.tool("notes.py", "check").stdout
        self.assertIn("z.md:1:", report)
        self.assertIn("80 份 PDF", report)

    def test_real_world_files_are_readable_and_links_resolve(self):
        wiki = self.workspace_with(old__txt="装修合同".encode("gb18030"), **{"report(1)__md": "x", "pic__png": b"x"})
        self.assertIn("old.txt", self.tool("notes.py", "search", "装修合同").stdout)
        (wiki / "life/x.md").write_text("---\ntitle: x\nsummary: x\n---\n[a](../sources/report(1).md) [[pic.png]] [[car.md]] "
                                        "[[car\\|b]]\n\n## 来源\n- [t](../sources/report(1).md \"t\")\n")
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)

    def test_snapshots_keep_the_earlier_one(self):
        wiki = self.workspace_with(a__md="GOOD")
        first = Path(self.tool("notes.py", "snapshot").stdout.strip())
        (wiki / "sources/a.md").write_text("BAD")
        time.sleep(1.1)
        self.tool("notes.py", "snapshot")
        with tarfile.open(first) as tar:
            self.assertEqual(tar.extractfile("sources/a.md").read(), b"GOOD")
        for n in range(1, 20):
            (first.parent / f"wiki-2020-01-{n:02}-000000.tar.gz").write_text("")
        self.tool("notes.py", "snapshot")
        self.assertEqual(len({p.name[5:15] for p in first.parent.iterdir()}), 14)

    def test_linked_and_hidden_note_folders(self):
        notes = self.base / ".hidden"
        notes.mkdir()
        (notes / "a.md").write_text("a")
        link = self.base / "link"
        link.symlink_to(notes)
        self.root = link / "me"
        self.assertIn("不能包含工作区", self.init("--start", "new", "--from", str(notes)).stderr)
        self.assertEqual([p.name for p in notes.iterdir()], ["a.md"])
        self.root = self.base / "ok"
        self.assertEqual(self.init("--start", "new", "--from", str(notes)).returncode, 0)
        self.assertIn("sources/hidden/a.md", self.tool("notes.py", "search", "a").stdout)
        self.assertFalse(list(self.root.glob(".setup-*")))

    def test_odd_and_repeated_chat_exports(self):
        self.init("--start", "join")
        base = self.root / ".local/chats"
        good = self.chatgpt_export()[1]
        bad = [dict(good, conversation_id="dddddddd-1111-2222-3333-444444444444", title="cut \ud83d"),
               dict(id="eeeeeeee-1", mapping=dict(a=None)), dict(id="ffffffff-1", mapping=[1]), dict(what=1)]
        def pack(name, **files):
            path = self.base / name
            with zipfile.ZipFile(path, "w") as z:
                for key, value in files.items():
                    z.writestr(key.replace("__", "/") + ".json", value if isinstance(value, str) else json.dumps(value))
            return str(path)
        first = pack("1.zip", conversations=[good, *bad], shared_conversations=[dict(id="s", title="s")],
                     **{"__MACOSX/x/._conversations": "junk", "memories": [dict(conversations_memory="FIRST")]},
                     projects=[dict(uuid="1", name="Plan", description="one"), dict(uuid="2", name="Plan", description="two")])
        run = self.tool("chats.py", "import", first)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("ChatGPT: 2", run.stdout)
        self.assertIn("2 段格式不认识", run.stdout)
        self.assertEqual(len(list(base.glob("项目-*"))), 2)
        self.tool("chats.py", "done", "aaaaaaaa11112222")
        folder = self.base / "memory"
        folder.mkdir()
        (folder / "work.md").write_text("SECOND")
        newer = json.loads(json.dumps(good))
        newer["mapping"]["n5"] = dict(parent="n4", message=dict(author=dict(role="user"), content=dict(content_type="text", parts=["NEW"])))
        newer["current_node"] = "n5"
        run = self.tool("chats.py", "import", str(folder), pack("2.zip", conversations=[newer]))
        self.assertEqual(run.returncode, 0, run.stderr)
        memory = (base / "记忆-Claude.md").read_text()
        self.assertIn("FIRST", memory)
        self.assertIn("SECOND", memory)
        self.assertIn("aaaaaaaa11112222", self.tool("chats.py", "list").stdout)

    def test_opt_out_lasts_and_a_cut_line_does_not_block(self):
        self.init("--start", "join")
        self.tool("conversations.py", "--enable")
        settings = self.root / ".local/digest.json"
        config = json.loads(settings.read_text())
        config.update(consent="2026-01-01T00:00:00+00:00", cursor="2026-01-02T00:00:00+00:00")
        settings.write_text(json.dumps(config))
        folder = self.base / ".claude/projects" / re.sub("[^a-zA-Z0-9]", "-", str(self.root))
        folder.mkdir(parents=True)
        def chat(ident, *rows, tail=""):
            file = folder / f"{ident * 8}-2222-3333-4444-555555555555.jsonl"
            file.write_text("".join(json.dumps(dict(type="user", cwd=str(self.root), timestamp=when, message=dict(role="user", content=text))) + "\n"
                                    for when, text in rows) + tail)
            return file
        chat("1", ("2026-01-01T10:00:00Z", "这段对话不要记"), ("2026-01-03T10:00:00Z", "PRIVATE"))
        cut = chat("2", ("2026-01-03T10:00:00Z", "KEEP"), tail='{"type": "us')
        self.assertIn("仍在写入", self.tool("conversations.py").stderr)
        old = time.time() - 3600
        os.utime(cut, (old, old))
        run = self.tool("conversations.py")
        self.assertIn("KEEP", run.stdout, run.stderr)
        self.assertNotIn("PRIVATE", run.stdout)

    def test_sync_explains_install_and_cron_needs_workspace(self):
        self.assertNotEqual(self.init("--cron").returncode, 0)
        self.init("--start", "join")
        if not Path("/usr/bin/syncthing").exists():
            self.assertIn("syncthing", self.init("--sync").stderr)


if __name__ == "__main__":
    unittest.main()
