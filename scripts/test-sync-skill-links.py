#!/usr/bin/env python3
"""Exercise skill installation without touching real user configuration."""

import json
import os
import pty
import select
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
import unittest


SOURCE_SCRIPT = Path(__file__).resolve().with_name("sync-skill-links.sh")
START = "<!-- ai-skills:get-to-the-point:start -->"
END = "<!-- ai-skills:get-to-the-point:end -->"


class SyncSkillLinksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = SOURCE_SCRIPT.read_text(encoding="utf-8")
        required = ("CODEX_HOME", "CLAUDE_CONFIG_DIR")
        if not all(variable in source for variable in required):
            raise RuntimeError(
                "Refusing to run an installer without isolated configuration support."
            )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ai-skills-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()  # macOS temp folders sit behind a link.
        self.repo = self.root / "repo with spaces"
        self.script = self.repo / "scripts" / SOURCE_SCRIPT.name
        self.script.parent.mkdir(parents=True)
        shutil.copy2(SOURCE_SCRIPT, self.script)
        shutil.copy2(SOURCE_SCRIPT.with_name("select-skills.py"), self.script.parent)
        for category in ("dev", "digital-me", "life", "productivity", "work"):
            (self.repo / category / "skills").mkdir(parents=True)
        self.skill = self.repo / "productivity/skills/get-to-the-point/SKILL.md"
        self.skill.parent.mkdir()
        self.skill.write_text(
            "---\nname: get-to-the-point\ndescription: Be concise.\n---\n\nBe concise.\n",
            encoding="utf-8",
        )
        other_skill = self.repo / "dev/skills/example/SKILL.md"
        other_skill.parent.mkdir()
        other_skill.write_text("Example skill.\n", encoding="utf-8")
        self.env = os.environ.copy()
        self.set_config_dirs(
            self.root / "custom codex config",
            self.root / "custom claude config",
        )

    def set_config_dirs(self, codex, claude):
        self.codex = codex
        self.claude = claude
        self.env.update(CODEX_HOME=str(codex), CLAUDE_CONFIG_DIR=str(claude))
        self.codex_rule = codex / "AGENTS.md"
        self.claude_md = claude / "CLAUDE.md"
        self.style_path = claude / "output-styles/get-to-the-point.md"
        self.settings_path = claude / "settings.json"

    def run_script(self, *args, success=True):
        result = subprocess.run(
            ["bash", str(self.script), *args],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def write_file(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def assert_managed_rule(self, path):
        content = path.read_text(encoding="utf-8")
        self.assertEqual(content.count(START), 1, content)
        self.assertEqual(content.count(END), 1, content)
        rule = content.split(START, 1)[1].split(END, 1)[0]
        self.assertIn("get-to-the-point", rule)
        self.assertIn("SKILL.md", rule)
        # The rule may use the canonical source or the installed discovery link.
        candidates = (
            self.skill,
            path.parent / "skills/get-to-the-point/SKILL.md",
        )
        self.assertTrue(any(str(candidate) in rule for candidate in candidates), rule)
        return content

    def assert_claude_style(self):
        style = (self.style_path).read_text(encoding="utf-8")
        self.assertTrue(style.startswith("---\nname: get-to-the-point\n"), style)
        frontmatter = style.split("\n---\n", 1)[0]
        self.assertIn("\ndescription: Be concise.", frontmatter)
        self.assertIn("\nkeep-coding-instructions: true", frontmatter)
        self.assertIn("\ngenerated-by: ai-skills", frontmatter)
        self.assertTrue(style.endswith("\n---\n\nBe concise.\n"), style)
        settings = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertEqual(settings["outputStyle"], "get-to-the-point")
        return settings

    def snapshot(self):
        files = {}
        for base in (self.codex, self.claude):
            if base.exists():
                for path in base.rglob("*"):
                    if path.is_file() and not path.is_symlink():
                        files[path] = path.read_bytes()
        return files

    def run_menu(self, keys):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        env = dict(self.env, TERM="xterm", LINES="24", COLUMNS="90")
        with subprocess.Popen(["bash", str(self.script), "--global"], cwd=self.repo,
                              env=env, stdin=slave, stdout=subprocess.PIPE, stderr=slave) as proc:
            try:
                display = b""
                while b"Space" not in display:
                    self.assertTrue(select.select([master], [], [], 5)[0], display)
                    display += os.read(master, 4096)
                os.write(master, keys)
                # macOS drains pending terminal output when curses restores the terminal.
                deadline = time.monotonic() + 5
                while proc.poll() is None:
                    self.assertLess(time.monotonic(), deadline, display)
                    if select.select([master], [], [], 0.05)[0]:
                        display += os.read(master, 4096)
                output, _ = proc.communicate(timeout=1)
                self.assertEqual(proc.returncode, 0, display)
                return output
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_menu_space_and_arrows_install_only_checked_skills(self):
        self.write_file(self.codex / "skills/get-to-the-point/existing", "keep")
        self.run_menu(b" \x1bOB  \r")
        for root in (self.codex, self.claude):
            self.assertTrue((root / "skills/example/SKILL.md").is_file())
        self.assertFalse(self.settings_path.exists())
        self.assertFalse(self.codex_rule.exists())
        self.assertEqual((self.codex / "skills/get-to-the-point/existing").read_text(), "keep")

    def test_menu_digital_me_only(self):
        names = {"digital-me", "digital-me-init", "llm-wiki"}
        for name in names:
            self.write_file(self.repo / "digital-me/skills" / name / "SKILL.md", name)
        self.run_menu(b"\x1b[B \x1b[B \x1b[B \r")
        for root in (self.codex, self.claude):
            self.assertEqual({p.name for p in (root / "skills").iterdir()}, names)
        self.assertFalse(self.settings_path.exists())
        self.assertFalse(self.codex_rule.exists())

    def test_menu_can_select_only_default_style(self):
        self.run_menu(b"\x1bOB \r")
        self.assertTrue(self.codex_rule.exists())
        self.assertTrue(self.style_path.exists())
        self.assertFalse((self.codex / "skills/example").exists())

    def test_menu_cancel_or_empty_does_not_write(self):
        for keys in (b" q", b"  \r", b"aa\r"):
            self.assertIn(b"Nothing changed", self.run_menu(keys))
            self.assertFalse(self.codex.exists())
            self.assertFalse(self.claude.exists())
            self.assertFalse((self.repo / ".agents").exists())

    def test_global_install_creates_rule_style_and_links(self):
        self.run_script("--global")
        self.assert_managed_rule(self.codex_rule)
        self.assert_claude_style()
        self.assertFalse(self.claude_md.exists())
        for base in (self.codex, self.claude):
            link = base / "skills/get-to-the-point"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), self.skill.parent)
        self.assertFalse((self.codex / "AGENTS.override.md").exists())
        self.assertFalse((self.claude / "AGENTS.md").exists())

    def test_links_from_another_copy_are_switched_but_foreign_links_are_kept(self):
        other = self.root / "older copy"
        shutil.copytree(self.repo, other)
        links = self.claude / "skills"
        links.mkdir(parents=True)
        (links / "get-to-the-point").symlink_to(other / "productivity/skills/get-to-the-point")
        self.assertIn(f"from {other}", self.run_script("--global").stdout)
        self.assertEqual((links / "get-to-the-point").resolve(), self.skill.parent)
        foreign = self.root / "foreign/dev/skills/example"
        foreign.mkdir(parents=True)
        (links / "example").unlink()
        (links / "example").symlink_to(foreign)
        (links / "get-to-the-point").unlink()
        (links / "get-to-the-point").symlink_to(other / "productivity/skills/get-to-the-point")
        refused = self.run_script("--global", success=False)
        self.assertIn("unmanaged symlink", refused.stderr)
        self.assertNotIn("switching", refused.stdout)
        self.assertEqual((links / "example").resolve(), foreign)
        # A refusal changes nothing, whichever link it meets first.
        self.assertEqual((links / "get-to-the-point").resolve(), other / "productivity/skills/get-to-the-point")
        (links / "example").unlink()
        shutil.rmtree(other / "productivity")
        (other / "scripts" / SOURCE_SCRIPT.name).unlink()  # Moved away, with the old folder still there.
        self.run_script("--global")
        self.assertEqual((links / "get-to-the-point").resolve(), self.skill.parent)

    def test_relative_links_do_not_depend_on_the_current_folder(self):
        mine = self.root / "dev/skills/example"
        mine.mkdir(parents=True)
        links = self.claude / "skills"
        links.mkdir(parents=True)
        (links / "example").symlink_to("../../dev/skills/example")
        self.assertEqual((links / "example").resolve(), mine)
        run = subprocess.run(["bash", str(self.script), "--global"], cwd=self.repo / "dev/skills", env=self.env,
                             capture_output=True, text=True, timeout=15)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual((links / "example").resolve(), mine)

    def test_existing_user_content_is_preserved(self):
        original_rule = "# User instructions\n\nNo trailing newline."
        self.write_file(self.codex_rule, original_rule)
        self.codex_rule.chmod(0o640)
        self.write_file(self.claude_md, "# Claude instructions\n")
        self.write_file(self.settings_path, '{"theme": "dark", "nested": {"a": 1}}')
        self.settings_path.chmod(0o640)
        self.run_script("--global")
        self.assertTrue(self.assert_managed_rule(self.codex_rule).startswith(original_rule))
        self.assertEqual(self.claude_md.read_text(), "# Claude instructions\n")
        settings = self.assert_claude_style()
        self.assertEqual(settings["theme"], "dark")
        self.assertEqual(settings["nested"], {"a": 1})
        for path in (self.codex_rule, self.settings_path):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_repeated_global_install_is_idempotent(self):
        self.run_script("--global")
        before = self.snapshot()
        self.run_script("--global")
        self.assertEqual(self.snapshot(), before)

    def test_skill_changes_refresh_generated_style(self):
        self.run_script("--global")
        self.skill.write_text(
            "---\nname: get-to-the-point\ndescription: Be brief.\n---\n\nBe brief.\n",
            encoding="utf-8",
        )
        self.run_script("--global")
        style = self.style_path.read_text(encoding="utf-8")
        self.assertIn("\ndescription: Be brief.\n", style)
        self.assertTrue(style.endswith("\n\nBe brief.\n"), style)

    def test_existing_codex_block_updates_and_preserves_surrounding_content(self):
        before = "# User instructions\n\nBefore block.\n\n"
        after = "\n\nAfter block.\n"
        self.write_file(
            self.codex_rule,
            before + START + "\nObsolete managed instruction.\n" + END + after,
        )
        self.run_script("--global")
        content = self.assert_managed_rule(self.codex_rule)
        self.assertEqual(content.split(START, 1)[0], before)
        self.assertEqual(content.split(END, 1)[1], after)
        self.assertNotIn("Obsolete managed instruction.", content)

    def test_legacy_claude_block_is_removed(self):
        cases = {
            "# Keep\n\n" + START + "\nOld rule.\n" + END + "\n": "# Keep\n",
            "# Keep\n" + START + "\nOld rule.\n" + END + "\n\nAfter.\n": "# Keep\n\nAfter.\n",
            START + "\nOld rule.\n" + END + "\n": "",
        }
        for original, expected in cases.items():
            with self.subTest(original=original):
                self.write_file(self.claude_md, original)
                self.run_script("--global")
                self.assertEqual(self.claude_md.read_text(encoding="utf-8"), expected)

    def test_previous_output_style_is_replaced_and_reported(self):
        self.write_file(self.settings_path, '{"outputStyle": "Concise"}\n')
        result = self.run_script("--global")
        self.assert_claude_style()
        self.assertIn("'Concise'", result.stdout)

    def test_unmanaged_output_style_is_not_replaced(self):
        original = "---\nname: get-to-the-point\n---\n\nMine.\n"
        self.write_file(self.style_path, original)
        self.write_file(self.codex_rule, "Keep.\n")
        result = self.run_script("--global", success=False)
        self.assertIn("unmanaged output style", result.stderr)
        self.assertEqual(self.style_path.read_text(), original)
        self.assertEqual(self.codex_rule.read_text(), "Keep.\n")
        self.assertFalse(self.settings_path.exists())

    def test_invalid_settings_leave_all_files_unchanged(self):
        for content in ("{not json", "[]"):
            with self.subTest(content=content):
                self.write_file(self.settings_path, content)
                self.write_file(self.codex_rule, "Keep.\n")
                self.run_script("--global", success=False)
                self.assertEqual(self.settings_path.read_text(), content)
                self.assertEqual(self.codex_rule.read_text(), "Keep.\n")
                self.assertFalse(self.style_path.exists())

    def test_local_mode_does_not_write_global_configuration(self):
        for path in (self.codex_rule, self.settings_path):
            self.write_file(path, "Keep existing configuration.\n")
        self.run_script()
        for path in (self.codex_rule, self.settings_path):
            self.assertEqual(path.read_text(), "Keep existing configuration.\n")
            self.assertFalse((path.parent / "skills").exists())
        self.assertFalse(self.style_path.exists())
        for index in (".agents", ".claude"):
            link = self.repo / index / "skills/get-to-the-point"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), self.skill.parent)

    def test_custom_configuration_directories_are_respected(self):
        old_dirs = (self.codex, self.claude)
        self.set_config_dirs(
            self.root / "another nested config" / "codex",
            self.root / "another nested config" / "claude",
        )
        self.run_script("--global")
        self.assert_managed_rule(self.codex_rule)
        self.assert_claude_style()
        for old_dir in old_dirs:
            self.assertFalse(old_dir.exists())

    def test_missing_required_skill_fails_before_global_writes(self):
        self.skill.unlink()
        for path in (self.codex_rule, self.settings_path):
            self.write_file(path, "Keep existing configuration.\n")
        self.run_script("--global", success=False)
        for path in (self.codex_rule, self.settings_path):
            self.assertEqual(path.read_text(), "Keep existing configuration.\n")
            self.assertFalse((path.parent / "skills").exists())
        self.assertFalse((self.repo / ".agents").exists())
        self.assertFalse((self.repo / ".claude").exists())

    def test_nonempty_codex_override_also_receives_rule(self):
        override = self.codex / "AGENTS.override.md"
        original = "# Override\n\nKeep this override.\n"
        self.write_file(override, original)
        self.run_script("--global")
        self.assertTrue(self.assert_managed_rule(override).startswith(original))
        self.assert_managed_rule(self.codex_rule)
        before = override.read_bytes()
        self.run_script("--global")
        self.assertEqual(override.read_bytes(), before)

    def test_empty_codex_override_remains_empty(self):
        override = self.codex / "AGENTS.override.md"
        self.write_file(override, "")
        self.run_script("--global")
        self.assertEqual(override.read_bytes(), b"")
        self.assert_managed_rule(self.codex_rule)

    def test_config_symlinks_and_their_targets_are_preserved(self):
        contents = {
            self.codex_rule: "# Shared user instructions\n\nKeep this content.\n",
            self.settings_path: '{"theme": "dark"}\n',
        }
        targets = {}
        for index, (path, content) in enumerate(contents.items()):
            target = self.root / "shared" / f"config-{index}"
            self.write_file(target, content)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
            targets[path] = target
        self.run_script("--global")
        for path, target in targets.items():
            self.assertTrue(path.is_symlink())
            self.assertEqual(path.resolve(), target)
        self.assertTrue(
            self.assert_managed_rule(self.codex_rule).startswith(contents[self.codex_rule])
        )
        self.assertEqual(self.assert_claude_style()["theme"], "dark")

    def test_malformed_block_leaves_all_files_unchanged(self):
        originals = {
            self.codex_rule: "# Keep my existing Codex instructions.\n",
            self.claude_md: START + "\nIncomplete managed block.\n",
        }
        for path, original in originals.items():
            self.write_file(path, original)
        self.run_script("--global", success=False)
        for path, original in originals.items():
            self.assertEqual(path.read_text(encoding="utf-8"), original)
        self.assertFalse(self.style_path.exists())
        self.assertFalse(self.settings_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
