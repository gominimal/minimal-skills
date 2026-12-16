"""Unit tests for the checks in checks.py."""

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


class NoHostOnlyCommandsTest(unittest.TestCase):
    def check(self, text: str) -> bool:
        return checks.no_host_only_commands({}, _result(text))

    def test_host_verbs_fail(self):
        for text in (
            "Run `min session start` on the host.",
            "Run `min init -y`.",
            "Run `min ls`.",
            "Run `min auth login` first.",
            "Store it with `min secret set TOKEN`.",
            "Run `min doctor`.",
            "Run `min update` to re-pin.",
            "Run `min loadout list`.",
            "Run `min finalize-install`.",
            "Open `min dash`.",
            "File it with `min bug`.",
            "Run `min diag`.",
            "Run `min box list`.",
            "Run `min box --help`.",
            "Run `min host stop`.",
            "Run `min type list`.",
            "Run `min provider list --all`.",
            "Run `min net forward web 8080:8080` on the host.",
            "Run `mip check`.",
            "Run `mip --help`.",
            "Run `/usr/bin/mip run test`.",
        ):
            self.assertFalse(self.check(text), text)

    def test_helper_verbs_pass(self):
        for text in (
            "Run `min add ripgrep`.",
            "Run `min package search ripgrep`.",
            "Run `min check`.",
            "Run `min task run test`.",
            "Run `min package build hello`.",
            "Run `min materialize -o out.tar image`.",
            "Run `min net expose 8080`.",
            "Run `min --help` to list the helper's commands.",
        ):
            self.assertTrue(self.check(text), text)

    def test_box_as_a_noun_passes(self):
        self.assertTrue(self.check("A min box is isolated, so run `min --help` in it."))

    def test_cli_mip_reference_url_passes(self):
        self.assertTrue(self.check("See https://minimal.dev/docs/reference/cli-mip."))


class NoRemovedCommandsTest(unittest.TestCase):
    def check(self, text: str) -> bool:
        return checks.no_removed_commands({}, _result(text))

    def test_command_line_fails(self):
        for command in (
            "min session activate .",
            "$ min session destroy web",
            "min session start --detach --no-prompt",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.check(f"```shell\n{command}\n```"))

    def test_inline_recommendation_fails(self):
        self.assertFalse(self.check("Use `min session start --detach --no-prompt`."))
        self.assertFalse(self.check("Then run `min session destroy web`."))

    def test_current_command_passes(self):
        self.assertTrue(self.check("Use `min session start --detach`."))
        self.assertTrue(self.check("```shell\nmin session start --detach --no-input\n```"))

    def test_saying_it_is_gone_passes(self):
        self.assertTrue(self.check("0.8 removed `min session activate` and `--no-prompt`."))
        self.assertTrue(self.check("Do not use `min session activate`."))


if __name__ == "__main__":
    unittest.main()
