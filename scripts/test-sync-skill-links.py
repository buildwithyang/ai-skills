#!/usr/bin/env python3
"""Exercise skill installation without touching real user configuration."""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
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
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo with spaces"
        self.script = self.repo / "scripts" / SOURCE_SCRIPT.name
        self.script.parent.mkdir(parents=True)
        shutil.copy2(SOURCE_SCRIPT, self.script)
        for category in ("dev", "life", "productivity", "work"):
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
        self.codex = self.root / "custom codex config"
        self.claude = self.root / "custom claude config"
        self.env = os.environ.copy()
        self.env.update(
            CODEX_HOME=str(self.codex),
            CLAUDE_CONFIG_DIR=str(self.claude),
        )
        self.instruction_files = (
            self.codex / "AGENTS.md",
            self.claude / "CLAUDE.md",
        )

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

    def test_global_install_creates_rules_and_links(self):
        self.run_script("--global")
        for path in self.instruction_files:
            self.assert_managed_rule(path)
        for base in (self.codex, self.claude):
            link = base / "skills/get-to-the-point"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), self.skill.parent)
        self.assertFalse((self.codex / "AGENTS.override.md").exists())
        self.assertFalse((self.claude / "AGENTS.md").exists())

    def test_existing_user_content_is_preserved(self):
        originals = {
            self.instruction_files[0]: "# User instructions\n\nKeep my preferences.\n",
            self.instruction_files[1]: "# User instructions\n\nNo trailing newline.",
        }
        for path, original in originals.items():
            self.write_file(path, original)
            path.chmod(0o640)
        self.run_script("--global")
        for path, original in originals.items():
            self.assertTrue(self.assert_managed_rule(path).startswith(original))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)

    def test_repeated_global_install_is_idempotent(self):
        self.run_script("--global")
        before = {path: path.read_bytes() for path in self.instruction_files}
        self.run_script("--global")
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
            self.assert_managed_rule(path)

    def test_existing_block_updates_and_preserves_surrounding_content(self):
        before = "# User instructions\n\nBefore block.\n\n"
        after = "\n\nAfter block.\n"
        for path in self.instruction_files:
            self.write_file(
                path,
                before + START + "\nObsolete managed instruction.\n" + END + after,
            )
        self.run_script("--global")
        for path in self.instruction_files:
            content = self.assert_managed_rule(path)
            self.assertEqual(content.split(START, 1)[0], before)
            self.assertEqual(content.split(END, 1)[1], after)
            self.assertNotIn("Obsolete managed instruction.", content)

    def test_local_mode_does_not_write_global_configuration(self):
        for path in self.instruction_files:
            self.write_file(path, "Keep existing configuration.\n")
        self.run_script()
        for path in self.instruction_files:
            self.assertEqual(path.read_text(), "Keep existing configuration.\n")
            self.assertFalse((path.parent / "skills").exists())
        for index in (".agents", ".claude"):
            link = self.repo / index / "skills/get-to-the-point"
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), self.skill.parent)

    def test_custom_configuration_directories_are_respected(self):
        self.codex = self.root / "another nested config" / "codex"
        self.claude = self.root / "another nested config" / "claude"
        self.env.update(CODEX_HOME=str(self.codex), CLAUDE_CONFIG_DIR=str(self.claude))
        self.run_script("--global")
        self.assert_managed_rule(self.codex / "AGENTS.md")
        self.assert_managed_rule(self.claude / "CLAUDE.md")
        for old_path in self.instruction_files:
            self.assertFalse(old_path.parent.exists())

    def test_missing_required_skill_fails_before_global_writes(self):
        self.skill.unlink()
        for path in self.instruction_files:
            self.write_file(path, "Keep existing configuration.\n")
        self.run_script("--global", success=False)
        for path in self.instruction_files:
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
        self.assert_managed_rule(self.codex / "AGENTS.md")
        before = override.read_bytes()
        self.run_script("--global")
        self.assertEqual(override.read_bytes(), before)

    def test_empty_codex_override_remains_empty(self):
        override = self.codex / "AGENTS.override.md"
        self.write_file(override, "")
        self.run_script("--global")
        self.assertEqual(override.read_bytes(), b"")
        self.assert_managed_rule(self.codex / "AGENTS.md")

    def test_instruction_symlinks_and_their_targets_are_preserved(self):
        original = "# Shared user instructions\n\nKeep this content.\n"
        targets = []
        for index, path in enumerate(self.instruction_files):
            target = self.root / "shared" / f"instructions-{index}.md"
            self.write_file(target, original)
            path.parent.mkdir(parents=True)
            path.symlink_to(target)
            targets.append(target)
        self.run_script("--global")
        for path, target in zip(self.instruction_files, targets):
            self.assertTrue(path.is_symlink())
            self.assertEqual(path.resolve(), target)
            self.assertTrue(self.assert_managed_rule(path).startswith(original))

    def test_malformed_block_leaves_all_instruction_files_unchanged(self):
        originals = {
            self.instruction_files[0]: "# Keep my existing Codex instructions.\n",
            self.instruction_files[1]: START + "\nIncomplete managed block.\n",
        }
        for path, original in originals.items():
            self.write_file(path, original)
        self.run_script("--global", success=False)
        for path, original in originals.items():
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
