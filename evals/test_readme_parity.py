"""Tests for evals/readme_parity.py. They use plain unittest,
because evals/pyproject.toml does not configure pytest.

Run with: uv run --project evals python -m unittest evals.test_readme_parity -v
(or `python3 evals/test_readme_parity.py` from the evals/ directory).
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import readme_parity  # noqa: E402

SKILL_TEXT = """\
---
name: minimal-setup
description: fixture only
---

# Minimal setup and boxes

## Install

Install with the shell installer (Linux x86_64/aarch64, macOS Apple Silicon):

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/preview/skill | sh
```

Verify with `min --version`.

## Onboard a project

1. Run `min auth login` and install the Minimal GitHub App.
2. Run `min` in the repository root. It starts a box for the directory and
   attaches the terminal to it.

## Providers on Linux

Not relevant to this fixture.
"""

README_INSTALL = """\
Intro text.

## Install

```shell
curl --proto "=https" --tlsv1.2 -fsSL 'https://go.minimal.dev/stable/gh' | sh
```

This command removes Minimal:

```shell
curl --proto "=https" --tlsv1.2 -fsSL 'https://go.minimal.dev/stable' | sh -s -- --uninstall
```

## Onboard a project

### Start in two commands

"""

README_PARITY = README_INSTALL + """\
```shell
min auth login
min
```

`min auth login` asks you to install the Minimal GitHub App.
"""

README_THREE_COMMANDS = README_INSTALL + """\
```shell
min auth login
min
min init
```
"""

README_WRONG_ORDER = README_INSTALL + """\
```shell
min
min auth login
```
"""

README_DRIFTED = README_INSTALL + """\
```shell
min auth signin
min
```
"""

README_HTTP = README_PARITY.replace(
    "'https://go.minimal.dev/stable/gh'", "'http://go.minimal.dev/stable/gh'"
)
README_DIGIT_HEADING = README_PARITY.replace("Start in two commands", "Start in 2 commands")
README_THREE_HEADING = README_PARITY.replace("Start in two commands", "Start in three commands")
README_PREVIEW = README_PARITY.replace("/stable/gh'", "/preview/gh'")

README_INSTALLER = (
    "curl --proto \"=https\" --tlsv1.2 -fsSL 'https://go.minimal.dev/stable/gh' | sh"
)
EXPECTED_COMMANDS = [README_INSTALLER, "min auth login", "min"]
EXPECTED_SKILL_COMMANDS = [readme_parity.SKILL_INSTALLER, "min auth login", "min"]
REAL_SKILL = Path(readme_parity.DEFAULT_SKILL_PATH)


class ReadmeCommandsTests(unittest.TestCase):
    def test_parity_readme(self):
        self.assertEqual(readme_parity.readme_commands(README_PARITY), EXPECTED_COMMANDS)

    def test_extra_command_is_included(self):
        commands = readme_parity.readme_commands(README_THREE_COMMANDS)
        self.assertEqual(len(commands), 4)
        self.assertEqual(commands[3], "min init")

    def test_ignores_comments_and_blank_lines(self):
        text = README_PARITY.replace(
            "min auth login\n", "# a comment, not a command\n\nmin auth login\n"
        )
        commands = readme_parity.readme_commands(text)
        self.assertEqual(commands, EXPECTED_COMMANDS)

    def test_missing_heading_raises(self):
        with self.assertRaises(ValueError):
            readme_parity.readme_commands(
                README_PARITY.replace("### Start in two commands", "### Begin")
            )

    def test_missing_install_raises(self):
        with self.assertRaises(ValueError):
            readme_parity.readme_commands(README_PARITY.replace("## Install", "## Setup"))


class SkillCommandsTests(unittest.TestCase):
    def test_skill_commands_ordered(self):
        self.assertEqual(readme_parity.skill_commands(SKILL_TEXT), EXPECTED_SKILL_COMMANDS)

    def test_missing_onboard_command_raises(self):
        for span in ("`min auth login`", "`min`"):
            broken = SKILL_TEXT.replace(span, span.strip("`"))
            with self.assertRaises(ValueError, msg=span):
                readme_parity.skill_commands(broken)

    def test_missing_install_heading_raises(self):
        broken = SKILL_TEXT.replace("## Install", "## Setup")
        with self.assertRaises(ValueError):
            readme_parity.skill_commands(broken)

    def test_skill_prose_order_does_not_matter(self):
        reordered = SKILL_TEXT.replace(
            "1. Run `min auth login`", "1. Run `min` after `min auth login`"
        )
        self.assertEqual(
            readme_parity.skill_commands(reordered), EXPECTED_SKILL_COMMANDS
        )


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.skill = readme_parity.skill_commands(SKILL_TEXT)

    def diffs(self, readme_text: str) -> list[str]:
        readme = readme_parity.readme_commands(readme_text)
        return readme_parity.compare(readme, self.skill)

    def test_parity_has_no_diff(self):
        self.assertEqual(self.diffs(README_PARITY), [])

    def test_extra_command_is_flagged(self):
        self.assertTrue(any(d.startswith("command 4:") for d in self.diffs(README_THREE_COMMANDS)))

    def test_wrong_order_is_flagged(self):
        diffs = self.diffs(README_WRONG_ORDER)
        self.assertEqual([d.split(":")[0] for d in diffs], ["command 2", "command 3"])

    def test_drifted_command_is_flagged(self):
        diffs = self.diffs(README_DRIFTED)
        self.assertEqual([d.split(":")[0] for d in diffs], ["command 2"])

    def test_non_https_installer_is_flagged(self):
        diffs = self.diffs(README_HTTP)
        self.assertEqual([d.split(":")[0] for d in diffs], ["command 1"])


class InstallUrlTests(unittest.TestCase):
    """The comparison ignores quotes, the channel and the origin of the URL."""

    def test_channel_and_origin_are_ignored(self):
        for readme_text in (README_PARITY, README_PREVIEW):
            readme = readme_parity.readme_commands(readme_text)
            skill = readme_parity.skill_commands(SKILL_TEXT)
            self.assertEqual(readme_parity.compare(readme, skill), [])
        go = "https://go.minimal.dev"
        cases = [
            (f"curl -fsSL '{go}/stable/gh' | sh", f"curl -fsSL {go} | sh"),
            (f'curl -fsSL "{go}/preview/skill" | sh', f"curl -fsSL {go} | sh"),
            (f"curl -fsSL {go}/preview/skill | sh", f"curl -fsSL {go} | sh"),
            (f"curl -fsSL {go}/nightly | sh", f"curl -fsSL {go} | sh"),
            (f"curl -fsSL {go}/stable/skill/ | sh", f"curl -fsSL {go} | sh"),
            (f"curl -fsSL {go}/stable/gh", f"curl -fsSL {go}"),
            (f"curl -fsSL {go} | sh", f"curl -fsSL {go} | sh"),
            # Mismatched quotes and a third segment are not an install URL.
            (f"curl -fsSL '{go}/stable/gh\" | sh",) * 2,
            (f"curl -fsSL {go}/a/b/c | sh",) * 2,
            ("curl -fsSL http://go.minimal.dev/stable/gh | sh",) * 2,
            ("curl -fsSL https://example.com/stable/gh | sh",) * 2,
            ("min auth login", "min auth login"),
        ]
        for command, expected in cases:
            self.assertEqual(readme_parity.comparable(command), expected, command)

    def test_skill_installer_is_pinned(self):
        self.assertIn("https://go.minimal.dev/preview/skill", readme_parity.SKILL_INSTALLER)
        self.assertIn('--proto "=https" --tlsv1.2', readme_parity.SKILL_INSTALLER)
        self.assertIsNone(readme_parity.skill_origin_problem(readme_parity.SKILL_INSTALLER))
        wrong = [
            'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable/skill | sh',
            'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/preview | sh',
            'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/preview/gh | sh',
            'curl --proto "=https" -fsSL https://go.minimal.dev/preview/skill | sh',
            "curl -fsSL https://go.minimal.dev/preview/skill | sh",
            'curl --proto "=https" --tlsv1.2 -fsSL http://go.minimal.dev/preview/skill | sh',
        ]
        for command in wrong:
            self.assertIsNotNone(readme_parity.skill_origin_problem(command), command)
            skill_text = SKILL_TEXT.replace(readme_parity.SKILL_INSTALLER, command)
            code, out, _ = MainTests._run_main_with(README_PARITY, skill_text)
            self.assertEqual(code, 1, command)
            self.assertIn("skill origin", out)

    def test_real_skill_uses_the_pinned_installer(self):
        real = readme_parity.skill_commands(REAL_SKILL.read_text())
        self.assertEqual(real, EXPECTED_SKILL_COMMANDS)


class MainTests(unittest.TestCase):
    @staticmethod
    def _run_main_with(readme_text: str, skill_text: str) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            readme_path = Path(tmp) / "README.md"
            skill_path = Path(tmp) / "SKILL.md"
            readme_path.write_text(readme_text)
            skill_path.write_text(skill_text)
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = readme_parity.main(
                    ["--readme-file", str(readme_path), "--skill", str(skill_path)]
                )
            return code, stdout.getvalue(), stderr.getvalue()

    def _run_main(self, readme_text: str, skill_text: str = SKILL_TEXT) -> tuple[int, str, str]:
        return self._run_main_with(readme_text, skill_text)

    def test_parity_exits_zero(self):
        code, out, _ = self._run_main(README_PARITY)
        self.assertEqual(code, 0)
        self.assertIn("agree", out)

    def test_preview_readme_exits_zero(self):
        code, out, _ = self._run_main(README_PREVIEW)
        self.assertEqual(code, 0)
        self.assertIn("agree", out)

    def test_extra_command_exits_one(self):
        code, out, _ = self._run_main(README_THREE_COMMANDS)
        self.assertEqual(code, 1)
        self.assertIn("command 4", out)
        self.assertIn("lists 3 command(s)", out)

    def test_wrong_order_exits_one(self):
        code, out, _ = self._run_main(README_WRONG_ORDER)
        self.assertEqual(code, 1)
        self.assertIn("command 2", out)

    def test_drifted_command_exits_one(self):
        code, out, _ = self._run_main(README_DRIFTED)
        self.assertEqual(code, 1)
        self.assertIn("min auth signin", out)

    def test_non_https_installer_exits_one(self):
        code, out, _ = self._run_main(README_HTTP)
        self.assertEqual(code, 1)
        self.assertIn("command 1", out)

    def test_heading_with_digit_is_parity(self):
        code, _, _ = self._run_main(README_DIGIT_HEADING)
        self.assertEqual(code, 0)

    def test_heading_says_three_exits_one(self):
        code, out, _ = self._run_main(README_THREE_HEADING)
        self.assertEqual(code, 1)
        self.assertIn("'two'", out)

    def test_missing_readme_file_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_path = Path(tmp) / "SKILL.md"
            skill_path.write_text(SKILL_TEXT)
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = readme_parity.main(
                    [
                        "--readme-file", str(Path(tmp) / "nope.md"),
                        "--skill", str(skill_path),
                    ]
                )
            self.assertEqual(code, 2)

    def test_disallowed_url_is_refused(self):
        with self.assertRaises(ValueError):
            readme_parity.check_url("https://example.com/README.md")


if __name__ == "__main__":
    unittest.main()
