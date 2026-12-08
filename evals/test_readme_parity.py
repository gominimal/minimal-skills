"""Tests for evals/readme_parity.py. Plain unittest: pytest is not configured
in evals/pyproject.toml.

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

# Minimal setup and sessions

## Install

Install with the shell installer (Linux x86_64/aarch64, macOS Apple Silicon):

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable/skill | sh
```

For the nightly channel, replace `stable` with `nightly`. Verify with
`min --version`.

## Onboard a project

1. Run `min init` in the repository root. It detects the stack and scaffolds
   `minimal.toml`; pass `-y` to skip the confirmation prompt.
2. Add the team's tools to the existing `packages` list under `[session]`.
3. Run `min session activate --attach` from the repo root to create the
   session and enter its shell.

## Providers on Linux

Not relevant to this fixture.
"""

README_PARITY = """\
Intro text.

### Start in three commands

Run these from the root of a repository that has no `minimal.toml` yet.

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable | sh
min init
min session activate --attach
```

Joining a project that already ships a `minimal.toml`? Skip `min init`.
"""

README_FOUR_COMMANDS = """\
Intro text.

### Start in three commands

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable | sh
min init
min session activate --attach
min session attach
```
"""

README_NIGHTLY = """\
Intro text.

### Start in three commands

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/nightly | sh
min init
min session activate --attach
```
"""

README_DIGIT_HEADING = README_PARITY.replace("Start in three commands", "Start in 3 commands")

README_TWO_HEADING = """\
Intro text.

### Start in two commands

```shell
curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable | sh
min init
min session activate --attach
```
"""

EXPECTED_COMMANDS = [
    'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable | sh',
    "min init",
    "min session activate --attach",
]
EXPECTED_SKILL_COMMANDS = [readme_parity.SKILL_INSTALLER, *EXPECTED_COMMANDS[1:]]
README_GH = README_PARITY.replace("go.minimal.dev/stable | sh", "go.minimal.dev/stable/gh | sh")
REAL_SKILL = Path(readme_parity.DEFAULT_SKILL_PATH)


class ReadmeCommandsTests(unittest.TestCase):
    def test_parity_readme(self):
        self.assertEqual(readme_parity.readme_commands(README_PARITY), EXPECTED_COMMANDS)

    def test_fourth_command_is_included(self):
        commands = readme_parity.readme_commands(README_FOUR_COMMANDS)
        self.assertEqual(len(commands), 4)
        self.assertEqual(commands[3], "min session attach")

    def test_ignores_comments_and_blank_lines(self):
        text = README_PARITY.replace(
            "min init\n", "# a comment, not a command\n\nmin init\n"
        )
        commands = readme_parity.readme_commands(text)
        self.assertEqual(commands, EXPECTED_COMMANDS)

    def test_missing_heading_raises(self):
        with self.assertRaises(ValueError):
            readme_parity.readme_commands("no heading here at all")


class SkillCommandsTests(unittest.TestCase):
    def test_skill_commands_ordered(self):
        self.assertEqual(readme_parity.skill_commands(SKILL_TEXT), EXPECTED_SKILL_COMMANDS)

    def test_missing_onboard_command_raises(self):
        broken = SKILL_TEXT.replace("`min init`", "min init")
        with self.assertRaises(ValueError):
            readme_parity.skill_commands(broken)

    def test_missing_install_heading_raises(self):
        broken = SKILL_TEXT.replace("## Install", "## Setup")
        with self.assertRaises(ValueError):
            readme_parity.skill_commands(broken)


class CompareTests(unittest.TestCase):
    def test_parity_has_no_diff(self):
        readme = readme_parity.readme_commands(README_PARITY)
        skill = readme_parity.skill_commands(SKILL_TEXT)
        self.assertEqual(readme_parity.compare(readme, skill), [])

    def test_fourth_command_is_flagged(self):
        readme = readme_parity.readme_commands(README_FOUR_COMMANDS)
        skill = readme_parity.skill_commands(SKILL_TEXT)
        diffs = readme_parity.compare(readme, skill)
        self.assertTrue(any(d.startswith("command 4:") for d in diffs))

    def test_nightly_channel_is_flagged(self):
        readme = readme_parity.readme_commands(README_NIGHTLY)
        skill = readme_parity.skill_commands(SKILL_TEXT)
        diffs = readme_parity.compare(readme, skill)
        self.assertTrue(any(d.startswith("command 1:") for d in diffs))
        self.assertFalse(any(d.startswith("command 2:") for d in diffs))
        self.assertFalse(any(d.startswith("command 3:") for d in diffs))


class OriginSegmentTests(unittest.TestCase):
    """INA-028 and INA-029 of spec 03 in gominimal/webapp."""

    def test_parity_ignores_the_origin_segment(self):
        skill = readme_parity.skill_commands(SKILL_TEXT)
        for readme_text in (README_PARITY, README_GH):
            readme = readme_parity.readme_commands(readme_text)
            self.assertEqual(readme_parity.compare(readme, skill), [])
        # Only one segment after the channel is an origin; the channel still counts.
        nightly = readme_parity.readme_commands(
            README_NIGHTLY.replace("/nightly | sh", "/nightly/gh | sh")
        )
        self.assertTrue(readme_parity.compare(nightly, skill)[0].startswith("command 1:"))
        go = "https://go.minimal.dev"
        cases = [
            (f"curl -fsSL {go}/stable/gh | sh", f"curl -fsSL {go}/stable | sh"),
            (f"curl -fsSL {go}/stable/skill/ | sh", f"curl -fsSL {go}/stable | sh"),
            (f"curl -fsSL {go}/stable/gh", f"curl -fsSL {go}/stable"),
            (f"curl -fsSL {go}/stable | sh", f"curl -fsSL {go}/stable | sh"),
            (f"curl -fsSL {go}/install.sh | sh", f"curl -fsSL {go}/install.sh | sh"),
            ("curl -fsSL https://example.com/stable/gh | sh",) * 2,
            ("min init", "min init"),
        ]
        for command, expected in cases:
            self.assertEqual(readme_parity.without_origin(command), expected, command)

    def test_skill_uses_the_skill_origin(self):
        real = readme_parity.skill_commands(REAL_SKILL.read_text())
        self.assertEqual(real[0], readme_parity.SKILL_INSTALLER)
        self.assertIn("https://go.minimal.dev/stable/skill", readme_parity.SKILL_INSTALLER)
        self.assertIn('--proto "=https" --tlsv1.2', readme_parity.SKILL_INSTALLER)
        self.assertIsNone(readme_parity.skill_origin_problem(real[0]))
        wrong = [
            'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable | sh',
            'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/stable/gh | sh',
            'curl --proto "=https" -fsSL https://go.minimal.dev/stable/skill | sh',
            "curl -fsSL https://go.minimal.dev/stable/skill | sh",
            'curl --proto "=https" --tlsv1.2 -fsSL http://go.minimal.dev/stable/skill | sh',
        ]
        for command in wrong:
            self.assertIsNotNone(readme_parity.skill_origin_problem(command), command)
            skill_text = SKILL_TEXT.replace(readme_parity.SKILL_INSTALLER, command)
            code, out, _ = MainTests._run_main_with(README_PARITY, skill_text)
            self.assertEqual(code, 1, command)
            self.assertIn("skill origin", out)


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

    def test_readme_with_the_gh_origin_exits_zero(self):
        code, out, _ = self._run_main(README_GH)
        self.assertEqual(code, 0)
        self.assertIn("agree", out)

    def test_parity_exits_zero(self):
        code, out, _ = self._run_main(README_PARITY)
        self.assertEqual(code, 0)
        self.assertIn("agree", out)

    def test_fourth_command_exits_one(self):
        code, out, _ = self._run_main(README_FOUR_COMMANDS)
        self.assertEqual(code, 1)
        self.assertIn("command 4", out)

    def test_nightly_channel_exits_one(self):
        code, out, _ = self._run_main(README_NIGHTLY)
        self.assertEqual(code, 1)
        self.assertIn("command 1", out)

    def test_heading_with_digit_is_parity(self):
        code, _, _ = self._run_main(README_DIGIT_HEADING)
        self.assertEqual(code, 0)

    def test_skill_prose_order_does_not_matter(self):
        reordered = SKILL_TEXT.replace("min init", "MIN_INIT_TMP").replace(
            "min session activate --attach", "min init"
        ).replace("MIN_INIT_TMP", "min session activate --attach")
        self.assertEqual(readme_parity.skill_commands(reordered), readme_parity.skill_commands(SKILL_TEXT))

    def test_heading_says_two_exits_one(self):
        code, out, _ = self._run_main(README_TWO_HEADING)
        self.assertEqual(code, 1)
        self.assertIn("three", out)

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
