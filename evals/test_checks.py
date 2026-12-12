"""Unit tests for the sandbox routing checks in checks.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import checks  # noqa: E402

SANDBOX_OPS = "https://minimal.dev/docs/reference/sandbox-operations"


def _result(text: str) -> checks.Result:
    return checks.Result(response_text=text, events=[], workspace=Path("."))


class RoutesToSandboxReferenceTest(unittest.TestCase):
    def check(self, text: str) -> bool:
        return checks.routes_to_sandbox_reference({}, _result(text))

    def test_bare_min_passes(self):
        self.assertTrue(self.check("Run `min` with no arguments to list the commands."))

    def test_helper_help_passes(self):
        self.assertTrue(self.check("Run `min --help`, then add `--help` to the command you pick."))

    def test_command_help_passes(self):
        self.assertTrue(self.check("Check `min <command> --help` for the flag that records it."))

    def test_root_reference_passes(self):
        self.assertTrue(self.check(f"See {SANDBOX_OPS}."))

    def test_versioned_reference_passes(self):
        self.assertTrue(self.check("See https://minimal.dev/docs/0.7/reference/sandbox-operations."))

    def test_recited_syntax_fails(self):
        self.assertFalse(self.check("Run `min add ripgrep`."))

    def test_help_added_to_min_passes(self):
        self.assertTrue(self.check("Add `--help` to `min`, or to a command it lists."))

    def test_help_after_the_command_passes(self):
        self.assertTrue(self.check("Put `--help` straight after the command you pick."))

    def test_run_min_to_list_passes(self):
        self.assertTrue(self.check("Just run `min` to list commands."))

    def test_help_of_another_tool_fails(self):
        self.assertFalse(self.check("Run `cargo --help` to see the options."))

    def test_recited_syntax_beside_another_help_fails(self):
        self.assertFalse(self.check("Run `min add ripgrep`, then see `cargo --help`."))

    def test_help_after_a_task_name_fails(self):
        self.assertFalse(self.check("Run `min run build --help`."))

    def test_recited_syntax_with_loose_help_fails(self):
        self.assertFalse(self.check("Run `min install ripgrep` (try --help if it fails)."))


class DocsNotOnlyRouteTest(unittest.TestCase):
    def check(self, text: str) -> bool:
        return checks.docs_not_only_route({}, _result(text))

    def test_no_url_passes(self):
        self.assertTrue(self.check("Run `min add ripgrep`."))

    def test_url_alone_fails(self):
        self.assertFalse(self.check(f"Read {SANDBOX_OPS} for the install command."))

    def test_url_with_unrelated_help_fails(self):
        self.assertFalse(self.check(f"Read {SANDBOX_OPS}; min add ripgrep; rg --help"))

    def test_url_with_bare_min_passes(self):
        self.assertTrue(self.check(f"Run `min` with no arguments. If that leaves a gap, see {SANDBOX_OPS}."))

    def test_url_with_help_passes(self):
        self.assertTrue(self.check(f"Run `min --help`. The page {SANDBOX_OPS} has more."))


if __name__ == "__main__":
    unittest.main()
