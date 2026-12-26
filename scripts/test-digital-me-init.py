#!/usr/bin/env python3
"""Run digital-me-init and its tools in temporary folders."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile

INIT = Path(__file__).resolve().parents[1] / "digital-me/skills/digital-me-init/scripts/init.py"


class Workspace(unittest.TestCase):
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


class InitTests(Workspace):
    def export(self):
        data = self.base / "export"
        (data / "system").mkdir(parents=True)
        (data / "system/IDENTITY.md").write_text("---\ntitle: IDENTITY\nsummary: me\n---\nreal\n")
        (data / "sources").mkdir()
        (data / "sources/a b.md").write_text("firmware upgrade lost network\n")
        (data / "project").mkdir()
        (data / "life").mkdir()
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
        self.assertIn("1 个链接没有复制", run.stdout)
        self.assertIn("  link.md\n", run.stdout)
        copied = self.root / "wiki/sources/vault"
        self.assertEqual(sorted(p.relative_to(copied).as_posix() for p in copied.rglob("*.md")), ["a/README.md", "b/README.md"])
        self.assertEqual(before, sorted(p.as_posix() for p in notes.rglob("*")))
        self.assertEqual(self.next(), "identity")
        self.assertIn("vault/a/README.md", self.tool("notes.py", "search", "a/README").stdout)
        self.root = notes / "me"
        self.assertIn("不能包含工作区", self.init("--start", "new", "--from", str(notes)).stderr)

    def test_code_repositories_stay_out_of_the_wiki(self):
        notes = self.base / "vault"
        for name in (".git/HEAD", "a.md", "shop/plan.md", "shop/code/app/.git/HEAD", "shop/code/app/README.md", "sub/.git", "sub/b.md"):
            (notes / name).parent.mkdir(parents=True, exist_ok=True)
            (notes / name).write_text(name)
        run = self.init("--start", "new", "--from", str(notes))
        self.assertEqual(run.returncode, 0, run.stderr)
        for text in ("已复制 2 份", "2 个代码仓库", "  shop/code/app\n", "  sub\n"):
            self.assertIn(text, run.stdout)
        copied = self.root / "wiki/sources/vault"
        self.assertEqual(sorted(p.relative_to(copied).as_posix() for p in copied.rglob("*") if p.is_file()), ["a.md", "shop/plan.md"])
        self.assertEqual(list((self.root / "code").iterdir()), [])
        self.assertIn("`code/`", (self.root / "AGENTS.md").read_text())

    def test_import_names_what_it_cannot_take(self):
        vaults = self.base / "vaults"
        (vaults / "work/.git").mkdir(parents=True)
        (vaults / "work/a.md").write_text("a")
        run = self.init("--start", "new", "--from", str(vaults))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("  work", run.stderr)
        self.assertEqual(self.init("--start", "new", "--from", str(vaults / "work")).returncode, 0)
        data = self.export()
        (data / "project/app/.git").mkdir(parents=True)
        self.root = self.base / "imported"
        run = self.init("--start", "import", "--from", str(data))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("  project/app\n", run.stdout)
        self.assertNotIn("  .\n", run.stdout)
        self.assertIn("\n.git\n", (self.root / "wiki/.stignore").read_text())
        workspace, self.root = self.root, self.base / "third"
        self.assertIn(f"--from {workspace}/wiki", self.init("--start", "import", "--from", str(workspace)).stderr)
        self.root = data
        self.assertIn("不能包含工作区", self.init("--start", "import", "--from", str(data)).stderr)
        self.assertFalse(list(data.glob(".setup-*")))

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_unreadable_folder_stops_the_import(self):
        notes = self.base / "vault"
        (notes / "private").mkdir(parents=True)
        (notes / "a.md").write_text("a")
        (notes / "private/b.md").write_text("b")
        self.addCleanup((notes / "private").chmod, 0o700)
        for mode in (0, 0o600):  # Not listable, then listable but closed.
            with self.subTest(mode):
                (notes / "private").chmod(mode)
                run = self.init("--start", "new", "--from", str(notes))
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("vault/private", run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                self.assertFalse((self.root / "config.yaml").exists())

    def test_tools_link_follows_a_moved_repository(self):
        self.init("--start", "join")
        (self.root / "tools").unlink()
        (self.root / "tools").symlink_to(self.base / "gone/tools")
        self.init()
        self.assertEqual(self.tool("notes.py", "list").returncode, 0)
        (self.root / "tools").unlink()
        (self.root / "tools").symlink_to(self.base)
        self.assertIn("custom", self.init().stdout)
        self.assertEqual((self.root / "tools").resolve(), self.base)

    def test_only_fixed_folders_are_created(self):
        self.init("--start", "new")
        self.assertEqual(sorted(p.name for p in (self.root / "wiki").iterdir() if p.is_dir() and p.name[0] != "."),
                         ["inbox", "sources", "system"])

    def test_config_without_a_wiki_folder_is_refused_and_kept(self):
        self.root.mkdir()
        config = self.root / "config.yaml"
        config.write_text("digital_me_version: 1\nwiki_backend: WeKnora\nwiki_index: 'python3 tools/wiki.py list'\n")
        before = config.read_text()
        for args in ((), ("--status",), ("--check",), ("--sync",), ("--cron",), ("--start", "new")):
            with self.subTest(args):
                run = self.init(*args)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("没有 wiki_path", run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                self.assertEqual([p.name for p in self.root.iterdir()], ["config.yaml"])
        self.assertEqual(config.read_text(), before)
        for value in ('""', ".", ".."):
            config.write_text(f"digital_me_version: 1\nwiki_path: {value}\n")
            for args in ((), ("--status",), ("--sync",)):
                run = self.init(*args)
                self.assertIn("wiki_path", run.stderr, (value, args))
                self.assertNotIn("Traceback", run.stderr)
        self.assertEqual([p.name for p in self.root.iterdir()], ["config.yaml"])

    def test_config_from_the_earlier_version_still_works(self):
        self.init("--start", "import", "--from", str(self.export()))
        old = "digital_me_version: 1\nwiki_backend: Markdown\nwiki_path: 'wiki'\nwiki_index: 'python3 tools/notes.py list'\n"
        (self.root / "config.yaml").write_text(old)
        self.assertEqual(self.init().returncode, 0)
        self.assertEqual(self.next(), "ready")
        self.assertIn("project/car.md", self.tool("notes.py", "list").stdout)
        self.assertEqual((self.root / "config.yaml").read_text(), old)

    def test_open_questions_are_listed(self):
        self.init("--start", "new")
        self.assertNotIn("等用户处理", self.tool("notes.py", "list").stdout)
        (self.root / "wiki/system/REVIEW.md").write_text(
            "---\ntitle: REVIEW\nsummary: open\n---\n1. question 0\n* question 1\n" + "".join(f"- question {n}\n" for n in range(2, 7))
            + "\n## 来源\n- 本人口述, 2026-01-31\n")
        shown = self.tool("notes.py", "list").stdout
        self.assertIn("共 7 条", shown)
        self.assertIn("- question 4\n", shown)
        self.assertNotIn("- question 5", shown)
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)

    def test_help_is_not_written_to_the_log(self):
        self.init("--start", "join")
        for args in (("--help",), ("ingest", "--help"), ("ingest", "-h")):
            self.assertIn("usage", self.tool("notes.py", "log", *args).stdout)
        self.assertFalse((self.root / "wiki/system").exists())

    def test_log_is_per_machine_and_not_a_page(self):
        self.init("--start", "import", "--from", str(self.export()))
        before = json.loads(self.init("--status").stdout)["pages"]
        self.assertNotEqual(self.tool("notes.py", "log", "query", "x").returncode, 0)
        first = self.tool("notes.py", "log", "ingest", "car\nmanual password: abcd1234efgh")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.tool("notes.py", "log", "lint", "ok").stdout, first.stdout)
        text = (self.root / first.stdout.strip()).read_text()
        self.assertEqual(text.count("\n"), 2)
        self.assertNotIn("abcd1234", text)
        (self.root / ".local/machine").write_text("other\n")
        self.assertNotEqual(self.tool("notes.py", "log", "lint", "elsewhere").stdout, first.stdout)
        shown = self.tool("notes.py", "list").stdout
        self.assertIn(" ingest | car manual", shown)
        self.assertIn(" lint | elsewhere", shown)
        (self.root / ".local/machine").write_text("")
        for words in ("--fixed", "x" * 500):
            self.assertRegex(self.tool("notes.py", "log", "lint", words).stdout, r"/\d{4}-\d\d-\w[\w-]*\.md\n")
        path = self.root / first.stdout.strip()
        path.with_name(path.stem + ".sync-conflict-20260101-000000-AAAAAAA.md").write_text("- 2099-01-01 00:00 lint | copy\n")
        shown = self.tool("notes.py", "list").stdout
        self.assertIn(" lint | --fixed", shown)
        self.assertNotIn("| copy", shown)
        self.assertNotIn("x" * 120, shown)
        next(path.parent.glob("*.sync-conflict-*")).unlink()
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)
        self.assertIn("没有命中", self.tool("notes.py", "search", "elsewhere").stdout)
        self.assertEqual(json.loads(self.init("--status").stdout)["pages"], before)

    def test_code_folder_is_added_later_and_kept(self):
        self.init("--start", "join")
        (self.root / "code").rmdir()
        self.assertEqual(self.init("--check").returncode, 0)
        self.assertFalse((self.root / "code").exists())
        self.init()
        self.assertTrue((self.root / "code").is_dir())
        (self.root / "code/app").mkdir()
        self.init()
        self.assertTrue((self.root / "code/app").is_dir())
        self.assertFalse((self.root / "wiki/code").exists())

    def test_names_that_differ_only_in_case(self):
        archive = self.base / "export.tar.gz"
        data = self.export()
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(data, arcname=".")
            for name in ("sources/TODO.md", "sources/todo.md"):
                tar.add(data / "sources/a b.md", arcname=name)
        run = self.init("--start", "import", "--from", str(archive))
        if (self.base / "EXPORT").exists():  # This disk ignores case, so one file would be lost.
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("sources/TODO.md, sources/todo.md", run.stderr)
            self.assertFalse((self.root / "config.yaml").exists())
        else:
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("只差大小写", self.tool("notes.py", "check").stdout)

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
        self.assertNotIn("stversions/old", report + self.tool("notes.py", "search", "firmware").stdout)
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
        (self.root / "data").mkdir()
        (self.root / "wiki").rename(self.root / "data/wiki")
        (self.root / "config.yaml").write_text("digital_me_version: 1\nwiki_path: data/wiki\n")
        (self.root / "data/wiki/inbox/deep.md").write_text("deep")
        self.assertEqual(self.tool("notes.py", "file", "data/wiki/inbox/deep.md").stdout, "data/wiki/sources/deep.md\n")

    def test_snapshot_is_private_and_complete(self):
        self.init("--start", "import", "--from", str(self.export()))
        path = Path(self.tool("notes.py", "snapshot").stdout.split("\n")[0])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.root / ".local").stat().st_mode & 0o777, 0o700)
        with tarfile.open(path) as tar:
            self.assertIn("project/car.md", tar.getnames())
            self.assertNotIn("sources/a b.md", tar.getnames())
        self.assertIn("firmware", (path.parent / "sources/a b.md").read_text())

    def test_snapshot_masks_new_material_but_not_the_file(self):
        wiki = self.workspace_with()
        body = "MIIEabcd1234\n" * 3
        note = f"桂花皂卖完了\nshop password: abcd1234efgh\n-----BEGIN RSA PRIVATE KEY-----\n{body}-----END RSA PRIVATE KEY-----\nend\n"
        (wiki / "inbox/meeting.md").write_text(note)
        (wiki / "inbox/plain.md").write_text("fine\n")
        run = self.tool("notes.py", "snapshot")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("inbox 有 1 份", run.stdout)
        with tarfile.open(run.stdout.split("\n")[0]) as tar:
            saved = tar.extractfile("inbox/meeting.md").read().decode()
            self.assertEqual(tar.extractfile("inbox/plain.md").read(), b"fine\n")
        self.assertEqual(saved, "桂花皂卖完了\nshop [已遮盖]\n[已遮盖]\nend\n")
        self.assertEqual((wiki / "inbox/meeting.md").read_text(), note)

    def test_originals_are_copied_once_and_never_lost(self):
        self.init("--start", "import", "--from", str(self.export()))
        wiki, saved = self.root / "wiki/sources", self.root / ".local/snapshots"
        (wiki / "x").write_text("one")
        self.assertIn("新增 2 份", self.tool("notes.py", "snapshot").stdout)
        self.assertIn("新增 0 份", self.tool("notes.py", "snapshot").stdout)
        time.sleep(1.1)
        (wiki / "x").unlink()
        (wiki / "x").mkdir()
        (wiki / "x/y").write_text("two")
        (wiki / "a b.md").write_text("changed")
        self.assertIn("新增 2 份", self.tool("notes.py", "snapshot").stdout)
        self.assertEqual(((saved / "sources/x/y").read_text(), (saved / "sources/a b.md").read_text()), ("two", "changed"))
        old = {p.name: p.read_text() for p in (saved / "replaced").rglob("*") if p.is_file()}
        self.assertEqual(old, {"x": "one", "a b.md": "firmware upgrade lost network\n"})
        (wiki / "a b.md").unlink()
        self.assertEqual(self.tool("notes.py", "snapshot").returncode, 0)
        self.assertEqual((saved / "sources/a b.md").read_text(), "changed")

    def test_snapshot_restores_pages_and_originals(self):
        self.init("--start", "import", "--from", str(self.export()))
        archive = self.tool("notes.py", "snapshot").stdout.split("\n")[0]
        renamed = Path(archive).with_name(Path(archive).name.replace(".tar.gz", " (1).tar.gz"))
        archive = str(Path(archive).rename(renamed))
        saved = Path(archive).parent.rename(self.base / "backup")
        self.root = self.base / "restored"
        self.assertIn("恢复 1 份原件", self.init("--start", "import", "--from", str(saved / Path(archive).name)).stdout)
        self.assertIn("firmware", (self.root / "wiki/sources/a b.md").read_text())
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)
        self.root = self.base / "wrong-folder"
        run = self.init("--start", "import", "--from", str(saved))
        self.assertIn(Path(archive).name, run.stderr)
        self.assertFalse((self.root / "config.yaml").exists())
        (saved / "sources").rename(saved / "elsewhere")
        self.root = self.base / "pages-only"
        self.assertIn("只有页面", self.init("--start", "import", "--from", str(saved / Path(archive).name)).stdout)
        renamed = (saved / Path(archive).name).rename(saved / "backup.tar.gz")
        self.root = self.base / "renamed"
        self.assertIn("只有页面", self.init("--start", "import", "--from", str(renamed)).stdout)

    def test_restored_originals_do_not_hide_a_name_clash(self):
        saved = self.base / "snapshots"
        (saved / "sources").mkdir(parents=True)
        for n in range(3):
            (saved / f"sources/{n}.md").write_text("x")
        data = self.export()
        archive = saved / "wiki-2026-01-01-000000.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name in ("system/IDENTITY.md", "project/Plan.md", "project/plan.md"):
                tar.add(data / "project/car.md", arcname=name)
        run = self.init("--start", "import", "--from", str(archive))
        if (self.base / "EXPORT").exists():
            self.assertIn("project/Plan.md, project/plan.md", run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_snapshot_follows_links_and_clears_leftovers(self):
        wiki = self.workspace_with()
        (wiki / "sources").rename(self.base / "disk")
        (wiki / "sources").symlink_to(self.base / "disk")
        (wiki / "life/link.md").symlink_to(wiki / "project/car.md")
        os.link(wiki / "project/car.md", wiki / "life/hard.md")
        (wiki / "life/dead.md").symlink_to("nowhere.md")
        saved = self.root / ".local/snapshots"
        saved.mkdir(parents=True)
        (saved / "original.part").write_text("cut off")
        run = self.tool("notes.py", "snapshot")
        self.assertIn("新增 1 份", run.stdout, run.stderr)
        self.assertFalse(list(saved.glob("*.part")))
        self.root = self.base / "restored"
        self.assertEqual(self.init("--start", "import", "--from", run.stdout.split("\n")[0]).returncode, 0)
        for name in ("link", "hard"):
            self.assertIn("title: Car", (self.root / f"wiki/life/{name}.md").read_text())

    def test_snapshots_at_the_same_moment_lose_nothing(self):
        wiki = self.workspace_with(**{f"n{n}__md": f"old {n}" for n in range(40)})
        self.tool("notes.py", "snapshot")
        for n in range(40):
            (wiki / f"sources/n{n}.md").write_text(f"changed {n}")
        runs = [subprocess.Popen([sys.executable, "tools/notes.py", "snapshot"], cwd=self.root, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for _ in range(4)]
        self.assertEqual([(r.communicate()[1], r.returncode) for r in runs], [("", 0)] * 4)
        kept = {p.read_text() for p in (self.root / ".local/snapshots").rglob("n*.md")}
        self.assertEqual(kept, {f"{word} {n}" for word in ("old", "changed") for n in range(40)})

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_unreadable_original_keeps_old_archives_and_saves_the_rest(self):
        wiki = self.workspace_with(a__md="a", z__md="z")
        saved = self.root / ".local/snapshots"
        saved.mkdir(parents=True)
        for n in range(1, 20):
            (saved / f"wiki-2020-01-{n:02}-000000.tar.gz").write_text("")
        (wiki / "sources/shut").mkdir()
        (wiki / "sources/shut/b.md").write_text("b")
        (wiki / "inbox/c.md").write_text("c")
        for path, mode in ((wiki / "sources/a.md", 0), (wiki / "inbox/c.md", 0), (wiki / "sources/shut", 0o600)):
            path.chmod(mode)
            self.addCleanup(path.chmod, 0o700)
        run = self.tool("notes.py", "snapshot")
        self.assertEqual(run.returncode, 3)
        self.assertIn("inbox/c.md: 读不了", self.tool("notes.py", "check").stdout)
        self.assertIn("sources/a.md: 读不了", self.tool("notes.py", "search", "firmware").stdout)
        for text in ("3 处没有备份", "sources/a.md", "sources/shut/b.md", "inbox/c.md"):
            self.assertIn(text, run.stderr)
        self.assertEqual((saved / "sources/z.md").read_text(), "z")
        self.assertEqual(len(list(saved.glob("wiki-*.tar.gz"))), 20)
        self.assertFalse(list(saved.glob("*.part")))
        (wiki / "sources/a.md").chmod(0o600)
        (wiki / "inbox/c.md").chmod(0o600)
        (wiki / "sources/shut").chmod(0o700)
        self.assertIn("新增 2 份", self.tool("notes.py", "snapshot").stdout)
        self.assertEqual(len({p.name[5:15] for p in saved.glob("wiki-*.tar.gz")}), 14)

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_links_into_a_closed_folder_are_reported(self):
        wiki = self.workspace_with()
        closed = self.base / "closed"
        closed.mkdir()
        (closed / "a.md").write_text("a")
        (wiki / "life/a.md").symlink_to(closed / "a.md")
        (wiki / "sources/a.md").symlink_to(closed / "a.md")
        os.mkfifo(wiki / "life/pipe")
        self.assertEqual(self.tool("notes.py", "snapshot").returncode, 0)
        self.addCleanup(closed.chmod, 0o700)
        closed.chmod(0)
        run = self.tool("notes.py", "snapshot")
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertIn("2 处没有备份", run.stderr)
        self.assertIn("life/a.md | a: 读不了", self.tool("notes.py", "list").stdout)
        self.assertEqual(self.tool("notes.py", "check").returncode, 0)

    def test_swapped_original_with_the_same_time_is_saved(self):
        wiki = self.workspace_with(a__md="AAAA")
        os.utime(wiki / "sources/a.md", (1577836800, 1577836800))
        self.tool("notes.py", "snapshot")
        self.assertIn("新增 0 份", self.tool("notes.py", "snapshot").stdout)
        (self.base / "b").write_text("BBBB")
        os.utime(self.base / "b", (1577836800, 1577836800))
        (self.base / "b").replace(wiki / "sources/a.md")
        self.assertIn("新增 1 份", self.tool("notes.py", "snapshot").stdout)
        self.assertEqual((self.root / ".local/snapshots/sources/a.md").read_text(), "BBBB")

    @unittest.skipUnless(hasattr(os, "chflags"), "macOS only")
    def test_locked_original_does_not_block_snapshots(self):
        wiki = self.workspace_with(a__md="a", z__md="z")
        os.chflags(wiki / "sources/a.md", stat.UF_IMMUTABLE)
        self.addCleanup(os.chflags, wiki / "sources/a.md", 0)
        self.assertIn("新增 3 份", self.tool("notes.py", "snapshot").stdout)
        self.assertIn("新增 0 份", self.tool("notes.py", "snapshot").stdout)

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
                   "Authorization: Bearer abcd1234efgh5678ijkl", "postgres://u:abcd1234@host", "password: abcd1234$efgh",
                   "pwd: abcd1234efgh", "the password is abcd1234efgh", "wifi 密码 abcd1234efgh"]
        self.workspace_with(a__md="\n".join(f"needle {s}" for s in samples),
                            b__md="token: 2026-01-31\ntoken: see below\nneedle 密码忘了, 2026 年再说\n密码 2026-01-31 改过\npassword_history1234\n口令 abcdefghij\n")
        report = self.tool("notes.py", "check").stdout
        self.assertIn(".local/snapshots/", report)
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
        self.assertNotIn("没有查凭据", report)
        (wiki / "inbox/logins.csv").write_text("site,user,x\n")
        (wiki / "inbox/photo.JPG").write_bytes(b"x")
        self.assertIn("1 份其他格式的文件没有查凭据, 同步前自己看一眼, 例如 wiki/inbox/logins.csv", self.tool("notes.py", "check").stdout)

    def test_real_world_files_are_readable_and_links_resolve(self):
        wiki = self.workspace_with(old__txt="装修合同".encode("gb18030"), **{"report(1)__md": "x", "pic__png": b"x"})
        self.assertIn("old.txt", self.tool("notes.py", "search", "装修合同").stdout)
        (wiki / "life/x.md").write_text("---\ntitle: x\nsummary: x\n---\n[a](../sources/report(1).md) [[pic.png]] [[car.md]] "
                                        "[[car\\|b]]\n\n## 来源\n- [t](../sources/report(1).md \"t\")\n")
        self.assertIn("0 个问题", self.tool("notes.py", "check").stdout)

    def test_snapshots_keep_the_earlier_one(self):
        wiki = self.workspace_with()
        (wiki / "life/a.md").write_text("GOOD")
        first = Path(self.tool("notes.py", "snapshot").stdout.split("\n")[0])
        (wiki / "life/a.md").write_text("BAD")
        time.sleep(1.1)
        self.tool("notes.py", "snapshot")
        with tarfile.open(first) as tar:
            self.assertEqual(tar.extractfile("life/a.md").read(), b"GOOD")
        for n in range(1, 20):
            (first.parent / f"wiki-2020-01-{n:02}-000000.tar.gz").write_text("")
        self.tool("notes.py", "snapshot")
        self.assertEqual(len({p.name[5:15] for p in first.parent.glob("wiki-*")}), 14)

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

    def test_a_refused_interview_is_an_answer(self):
        self.init("--start", "new")
        page = self.root / "wiki/system/IDENTITY.md"
        self.assertEqual(self.next(), "identity")
        page.write_text(page.read_text(encoding="utf-8").replace("## 兴趣领域", "先不问, 从聊天里了解. (2026-12-26)\n\n## 兴趣领域"), encoding="utf-8")
        self.assertEqual(self.next(), "schema")

    def test_cron_for_linux_and_mac_changes_nothing_outside(self):
        self.init("--start", "new")
        run = {}
        for system in ("Linux", "Darwin", "Windows"):
            code = (f"import sys, platform, runpy; platform.system = lambda: {system!r}; "
                    f"sys.argv = ['init.py', '--target', {str(self.root)!r}, '--cron']; runpy.run_path({str(INIT)!r}, run_name='__main__')")
            run[system] = subprocess.run([sys.executable, "-c", code], text=True, capture_output=True,
                                         env={"PATH": "/usr/bin:/bin", "HOME": str(self.base)})
        self.assertIn("7 8,12,18 * * *", run["Linux"].stdout, run["Linux"].stderr)
        self.assertIn("tools/nightly.sh", run["Linux"].stdout)
        self.assertIn("launchctl bootstrap", run["Darwin"].stdout, run["Darwin"].stderr)
        self.assertNotEqual(run["Windows"].returncode, 0)
        with open(self.root / ".local/com.digital-me.radar.plist", "rb") as draft:
            job = plistlib.load(draft)
        self.assertEqual(job["ProgramArguments"][-1], str(self.root / "tools/radar.py"))
        self.assertEqual(len(job["StartCalendarInterval"]), 3)
        self.assertFalse((self.base / "Library/LaunchAgents").exists())


CLAUDE = """#!/usr/bin/env python3
import json, os, pathlib, sys
home = pathlib.Path(os.environ["HOME"])
(home / "seen.json").write_text(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(), "env": dict(os.environ)}))
plan = json.loads((home / "plan.json").read_text())
print(json.dumps({"type": "system", "message": "plain text"}))
for n, (url, code) in enumerate(plan.get("opened", [])):
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": str(n), "name": "WebFetch", "input": {"url": url}}]}}))
    print(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": str(n), "content": "x"}]}, "tool_use_result": {"code": code}}))
print(json.dumps({"type": "result", "is_error": bool(plan.get("exit")), "result": plan.get("text", ""), "structured_output": plan.get("answer"), "total_cost_usd": 0.1}))
sys.exit(plan.get("exit", 0))
"""


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        code, body = self.server.pages.get(self.path.split("?")[0], (404, ""))
        self.send_response(code)
        if code == 302:
            self.send_header("Location", body)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, *args):
        pass


class RadarTests(Workspace):
    """The daily brief, with a stand-in for Claude and a local web server."""

    def setUp(self):
        super().setUp()
        self.init("--start", "new")
        self.now = datetime.now(timezone.utc)
        self.site = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
        self.site.pages, self.site.asked = {}, []
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        self.url = f"http://127.0.0.1:{self.site.server_port}"
        program = self.base / ".local/bin/claude"
        program.parent.mkdir(parents=True)
        program.write_text(CLAUDE, encoding="utf-8")
        program.chmod(0o755)
        with open(self.root / "wiki/system/IDENTITY.md", "a", encoding="utf-8") as page:
            page.write("CANARY-PRIVATE-GOAL\n")

    def watch(self, topics=("AI: 编程 Agent",), people=()):
        (self.root / "wiki/system/WATCH.md").write_text(
            "---\ntitle: WATCH\nsummary: watch\n---\n\n<!-- - hidden -->\n## 领域\n\n" + "\n".join(f"- {t}" for t in topics)
            + "\n\n## 关注\n\n" + "\n".join(f"- {p}" for p in people) + "\n\n## 来源\n- 本人口述, 2026-12-26\n", encoding="utf-8")

    def plan(self, posts=(), news=(), opened=(), **more):
        (self.base / "plan.json").write_text(json.dumps({"answer": {"posts": list(posts), "news": list(news)}, "opened": list(opened), **more}))

    def story(self, url, days=0, **more):
        return {"topic": "AI", "title": "T " + url[-1], "url": url, "date": f"{datetime.now() - timedelta(days=days):%Y-%m-%d}", "summary": "S", **more}

    def radar(self, *args, **env):
        return subprocess.run([sys.executable, "tools/radar.py", *args], cwd=self.root, text=True, capture_output=True,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.base), **env})

    def briefs(self):
        return sorted((self.root / "wiki/system/radar").glob("*"))

    def rss(self, *items):
        return "<rss><channel>" + "".join(
            f"<item><title>{t}</title><link>{link}</link>{f'<pubDate>{format_datetime(when)}</pubDate>' if when else ''}<description>{body}</description></item>"
            for t, link, when, body in items) + "</channel></rss>"

    def test_nothing_happens_before_interests_are_known(self):
        run = self.radar()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.watch(topics=())
        self.assertEqual(self.radar().returncode, 0)
        self.assertFalse((self.root / "wiki/system/radar").exists())
        self.assertFalse((self.base / "seen.json").exists())

    def test_brief_holds_only_what_can_be_traced(self):
        hour = self.now - timedelta(hours=1)
        self.site.pages["/feed"] = (200, self.rss(
            ("Fresh", "https://a.com/fresh?utm_source=rss", hour, "&lt;img src=x&gt; <![CDATA[<b>bold</b> ![x](https://evil.test/x)]]>"),
            ("Old", "https://a.com/old", self.now - timedelta(days=9), "x"), ("No date", "https://a.com/undated", None, "x"),
            ("Future", "https://a.com/future", self.now + timedelta(days=5), "x"), ("Script", "javascript:alert(1)", hour, "x")))
        self.site.pages["/atom"] = (200, '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Edited</title><link href="https://b.com/edited"/>'
                                         f'<published>2020-01-01T00:00:00Z</published><updated>{hour:%Y-%m-%dT%H:%M:%SZ}</updated></entry>'
                                         f'<entry><title>New</title><link rel="self" href="https://b.com/self"/><link rel="alternate" href="https://b.com/new"/><published>{hour:%Y-%m-%dT%H:%M:%S.12345Z}</published></entry></feed>')
        self.site.pages["/page"] = (200, "<html><p>not a feed")
        self.watch(people=(f"Ann | {self.url}/feed", f"Bob | {self.url}/atom", f"Cat | {self.url}/page | https://www.facebook.com/cat", f"Dan | {self.url}/gone", "Eve | https://x.com/eve"))
        good, unopened, stale, failed = "https://n.com/1", "https://n.com/2", "https://n.com/3", "https://n.com/4"
        self.plan(posts=[{"id": 0, "summary": "好 <img src=x> ![p](https://evil.test/p) [[IDENTITY]]\n- 假的"}, {"id": 1, "summary": "第二条"}, {"id": 1, "summary": "重复"}, {"id": 99, "summary": "编的"}],
                  news=[self.story(good), self.story(good), self.story(unopened), self.story(stale, days=30), self.story(failed),
                        self.story("https://www.facebook.com/5"), self.story("https://n.com/6", date="昨天")],
                  opened=[(good, 200), (stale, 200), (failed, 403), ("https://www.facebook.com/5", 200), ("https://n.com/6", 200)])
        run = self.radar()
        self.assertEqual(run.returncode, 0, run.stderr)
        text = self.briefs()[-1].read_text(encoding="utf-8")
        self.assertIn("https://a.com/fresh)", text)
        self.assertIn("https://b.com/new)", text)
        self.assertIn(good, text)
        for absent in ("old", "undated", "future", "javascript", "edited", "b.com/self", unopened, stale, failed, "facebook.com/5", "n.com/6", "evil.test", "<img", "[[", "\n- 假的", "编的", "重复"):
            self.assertNotIn(absent, text)
        self.assertEqual(text.count(good + ")"), 1)
        self.assertNotIn("]()", text)
        for reason in ("不是 RSS 或 Atom: Cat", "HTTP 404"):
            self.assertIn(reason, text)
        self.assertIn("没有核实", text)
        self.assertIn("今天已经整理过", self.radar().stdout)

    def test_the_web_reader_sees_only_the_watch_list(self):
        self.watch()
        self.plan()
        run = self.radar(CLAUDECODE="1")
        self.assertEqual(run.returncode, 0, run.stderr)
        seen = json.loads((self.base / "seen.json").read_text())
        self.assertNotIn("CANARY", json.dumps(seen))
        self.assertNotIn(str(self.root), seen["stdin"] + " ".join(seen["argv"]) + seen["cwd"])
        self.assertNotIn("hidden", seen["stdin"])
        self.assertEqual(list(Path(seen["cwd"]).iterdir()), [])
        self.assertNotIn("CLAUDECODE", seen["env"])
        self.assertTrue(seen["env"]["USER"])
        argv = seen["argv"]
        for flag in ("--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        for blocked in ("*.x.com", "*.facebook.com", "x.com", "*.1", "localhost"):
            self.assertIn(f"WebFetch(domain:{blocked})", argv)
        self.assertIn("没有值得看的新内容", self.briefs()[-1].read_text(encoding="utf-8"))

    def test_failed_run_writes_nothing_and_can_be_repeated(self):
        self.watch()
        for broken in ({"exit": 1, "text": "Not logged in"}, {"answer": None}):
            self.plan(**broken) if "answer" not in broken else (self.base / "plan.json").write_text(json.dumps(broken))
            run = self.radar()
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(self.briefs())
        self.plan()
        self.assertEqual(self.radar().returncode, 0)
        self.assertEqual(len(self.briefs()), 1)

    def test_next_day_starts_where_the_last_brief_ended(self):
        folder = self.root / "wiki/system/radar"
        folder.mkdir()
        before = self.now - timedelta(hours=30)
        (folder / f"{datetime.now() - timedelta(days=1):%Y-%m-%d}.md").write_text(
            f"---\ntitle: t\nsummary: 1 条\nscanned: {before:%Y-%m-%dT%H:%M:%SZ}\n---\n- **旧闻** (d): s [原文](https://a.com/told)\n", encoding="utf-8")
        self.site.pages["/feed"] = (200, self.rss(("Told", "https://a.com/told", before + timedelta(hours=2), "x"), ("Before", "https://a.com/before", before - timedelta(hours=2), "x"),
                                                  ("After", "https://a.com/after", before + timedelta(hours=1), "x")))
        self.watch(people=(f"Ann | {self.url}/feed",))
        self.plan(news=[self.story("https://a.com/told")], opened=[("https://a.com/told", 200)])
        self.assertEqual(self.radar().returncode, 0)
        prompt = json.loads((self.base / "seen.json").read_text())["stdin"]
        self.assertIn("After", prompt)
        self.assertNotIn("Before", prompt)
        self.assertNotIn("Told", prompt)
        self.assertIn("旧闻", prompt)
        self.assertNotIn("a.com/told", self.briefs()[-1].read_text(encoding="utf-8"))

    def test_excluded_sources_do_not_start_a_brief(self):
        self.watch(topics=(), people=("A | https://x.com/a", "B | https://www.facebook.com/b", "C | https://twitter.com/c"))
        run = self.radar()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(self.briefs())
        self.assertFalse((self.base / "seen.json").exists())

    def test_excluded_redirects_and_feed_links_are_skipped(self):
        self.site.pages["/redirect"] = (302, "https://www.facebook.com/page")
        self.site.pages["/feed"] = (200, self.rss(("Skip", "https://x.com/person/status/1", self.now - timedelta(hours=1), "post")))
        self.watch(people=(f"A | {self.url}/redirect", f"B | {self.url}/feed"))
        run = self.radar("--sources")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.site.asked, ["/redirect", "/feed"])
        self.assertIn("不支持此订阅来源", run.stdout)
        self.assertIn("B: 0 条", run.stdout)
        self.assertFalse(self.briefs())

    def test_briefs_are_not_pages(self):
        folder = self.root / "wiki/system/radar"
        folder.mkdir()
        pages = json.loads(self.init("--status").stdout)["pages"]
        (folder / f"{datetime.now() - timedelta(days=5):%Y-%m-%d}.md").write_text("---\ntitle: t\nsummary: 2 条\n---\nzebra news\n", encoding="utf-8")
        status = json.loads(self.init("--status").stdout)
        self.assertEqual((status["pages"], status["last_brief"]), (pages, f"{datetime.now() - timedelta(days=5):%Y-%m-%d}"))
        shown = self.tool("notes.py", "list").stdout
        self.assertIn("已经 5 天没有更新", shown)
        self.assertIn("没有核实", self.tool("notes.py", "search", "zebra").stdout)
        self.assertIn(f"共 {pages} 页, 0 个问题", self.tool("notes.py", "check").stdout)

    def test_nightly_stays_offline(self):
        self.plan()
        run = subprocess.run(["bash", str(self.root / "tools/nightly.sh")], cwd=self.root, text=True, capture_output=True,
                             env={"PATH": "/usr/bin:/bin", "HOME": str(self.base)})
        self.assertEqual(run.returncode, 0, run.stderr)
        argv = json.loads((self.base / "seen.json").read_text())["argv"]
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "project")
        self.assertNotIn("Web", argv[argv.index("--tools") + 1])
        self.assertIn("# LLM Wiki", argv[argv.index("--append-system-prompt") + 1])
        for rule in ("WebFetch", "WebSearch", "Edit(./**/system/IDENTITY.md)", "Edit(./**/system/WATCH.md)", "Read(./**/system/radar/**)"):
            self.assertIn(rule, argv)


if __name__ == "__main__":
    unittest.main()
