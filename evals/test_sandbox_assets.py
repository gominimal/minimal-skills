"""Tests for the hook assets under sandbox/. No network, no min binary.

Run with: uv run --project evals python -m unittest evals.test_sandbox_assets -v
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

BASH = shutil.which("bash") or "bash"
SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"
JSON_FILES = sorted(SANDBOX.rglob("*.json"))
SCRIPTS = sorted(SANDBOX.rglob("*.sh"))

PAYLOAD_FAILURE = json.dumps(
    {
        "hook_event_name": "PostToolUseFailure",
        "tool_name": "Bash",
        "tool_input": {"command": "foo"},
        "error": "bash: foo: command not found",
    }
)

PI_DRIVER = """
import { pathToFileURL } from "node:url";
const handlers = {};
const mod = await import(pathToFileURL(process.argv[2]).href);
mod.default({ on: (name, fn) => { handlers[name] = fn; } });
const event = { systemPromptOptions: { sections: {} } };
await handlers.before_agent_start(event, {});
const bash = (text) => ({
  toolName: "bash", isError: true, structuredContent: { exit_code: 127 },
  content: [{ type: "text", text }],
});
const denied = await handlers.tool_result(bash("bash: foo: command not found"), {});
const other = await handlers.tool_result(bash("exit 1"), {});
const nonBash = await handlers.tool_result({ ...bash("command not found"), toolName: "read" }, {});
const succeeded = await handlers.tool_result({ ...bash("build.log: foo: command not found"), isError: false }, {});
console.log(JSON.stringify({ sections: event.systemPromptOptions.sections, denied: denied ?? null, other: other ?? null, nonBash: nonBash ?? null, succeeded: succeeded ?? null }));
"""


CODEX_INSTALL = "/usr/share/codex/minimal/"


OPENCODE_DRIVER = """
import { pathToFileURL } from "node:url";
const hooks = {};
const mod = await import(pathToFileURL(process.argv[2]).href);
const sessionHooks = {};
await mod.default.setup({
  tool: { hook: async (name, fn) => { hooks[name] = fn; } },
  session: { hook: async (name, fn) => { sessionHooks[name] = fn; } },
});
const context = sessionHooks["context"];
const primed = async () => { const event = { system: [{ type: "text", text: "base" }] }; if (context) await context(event); return event.system; };
const after = hooks["execute.after"];
const done = (text, exit, extra = {}) => ({
  tool: "shell", codemode: false, status: "completed",
  result: { content: [{ type: "text", text }], metadata: { exit } }, ...extra,
});
const run = async (event) => { if (after) await after(event); return event.result ?? null; };
console.log(JSON.stringify({
  registered: Object.keys(hooks),
  sessionRegistered: Object.keys(sessionHooks),
  system: await primed(),
  id: mod.default.id,
  denied: await run(done("bash: foo: command not found", 127)),
  interactive: await run(done("Error: Cannot run interactive tasks from within an environment", 1)),
  other: await run(done("exit 1", 1)),
  zeroExit: await run(done("grep: command not found in docs", 0)),
  nonShell: await run(done("command not found", 127, { tool: "read" })),
  codemode: await run(done("command not found", 127, { codemode: true })),
  errored: await run({ tool: "shell", codemode: false, status: "error", error: { message: "command not found" } }),
}));
"""



def run_script(script: str, stdin: str, min_path: str, *, path: str | None = None):
    env = {**os.environ, "MINIMAL_SANDBOX_MIN_PATH": min_path}
    if path is not None:
        env["PATH"] = path
    return subprocess.run(
        [BASH, str(SANDBOX / script)],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


class SandboxTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        shim = self.tmp / "min"
        shim.write_text("#!/bin/sh\n")
        shim.chmod(0o755)
        self.fake_min = str(shim)

    def run_node_driver(self, driver_src: str, driver_name: str, args: list[str], env: dict[str, str]):
        node = shutil.which("node")
        if node is None:
            self.skipTest("node not installed")
        driver = self.tmp / driver_name
        driver.write_text(driver_src)
        result = subprocess.run(
            [node, "--experimental-strip-types", str(driver), *args],
            capture_output=True,
            text=True,
            env={**os.environ, **env},
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)


class SharedScriptsTest(SandboxTestCase):
    def test_json_parses(self) -> None:
        for path in JSON_FILES:
            with self.subTest(path=str(path.relative_to(SANDBOX))):
                json.loads(path.read_text())

    def test_script_executable_and_valid_bash(self) -> None:
        for path in SCRIPTS:
            with self.subTest(path=str(path.relative_to(SANDBOX))):
                self.assertTrue(os.access(path, os.X_OK), f"{path} is not executable")
                result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_silent_without_min(self) -> None:
        for script, stdin in [("session-primer.sh", ""), ("denial-triage.sh", PAYLOAD_FAILURE)]:
            with self.subTest(script=script):
                result = run_script(script, stdin, str(self.tmp / "absent"))
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_emits_file_text(self) -> None:
        cases = [
            ("session-primer.sh", "", "primer.md"),
            ("denial-triage.sh", PAYLOAD_FAILURE, "denial.md"),
        ]
        for script, stdin, text_file in cases:
            with self.subTest(script=script):
                result = run_script(script, stdin, self.fake_min)
                self.assertEqual(result.returncode, 0, result.stderr)
                out = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(out["additionalContext"], (SANDBOX / text_file).read_text().rstrip("\n"))

    def test_denial_without_jq_emits_same_text(self) -> None:
        bindir = self.tmp / "bin"
        bindir.mkdir()
        for tool in ("grep", "sed", "cat", "dirname"):
            found = subprocess.run(
                ["bash", "-c", f"command -v {tool}"], capture_output=True, text=True
            ).stdout.strip()
            (bindir / tool).symlink_to(found)
        result = run_script("denial-triage.sh", PAYLOAD_FAILURE, self.fake_min, path=str(bindir))
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(out["additionalContext"], (SANDBOX / "denial.md").read_text().rstrip("\n"))

    def test_denial_silent_on_unrelated_failure(self) -> None:
        payload = json.dumps(
            {"hook_event_name": "PostToolUseFailure", "tool_input": {"command": "false"}, "error": "exit 1"}
        )
        result = run_script("denial-triage.sh", payload, self.fake_min)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_silent_when_text_file_missing(self) -> None:
        for script in ("session-primer.sh", "denial-triage.sh"):
            with self.subTest(script=script):
                copy = self.tmp / script
                copy.write_text((SANDBOX / script).read_text())
                copy.chmod(0o755)
                result = subprocess.run(
                    ["bash", str(copy)],
                    input=PAYLOAD_FAILURE,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "MINIMAL_SANDBOX_MIN_PATH": self.fake_min},
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("cannot read", result.stderr)


class JsonEscapeTest(SandboxTestCase):
    def test_scripts_escape_control_and_quote_characters(self) -> None:
        text = 'tab\there "quoted" back\\slash\r\nsecond line'
        for script, text_file in (("session-primer.sh", "primer.md"), ("denial-triage.sh", "denial.md")):
            with self.subTest(script=script):
                copy = self.tmp / script
                copy.write_text((SANDBOX / script).read_text())
                copy.chmod(0o755)
                (self.tmp / text_file).write_bytes(text.encode())
                result = subprocess.run(
                    ["bash", str(copy)],
                    input=PAYLOAD_FAILURE,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "MINIMAL_SANDBOX_MIN_PATH": self.fake_min},
                )
                out = json.loads(result.stdout)
                self.assertEqual(out["hookSpecificOutput"]["additionalContext"], text)


class SignatureTest(unittest.TestCase):
    SIGNATURE = "command not found|fish: unknown command|cannot run interactive tasks"

    def test_every_integration_carries_the_same_signature(self) -> None:
        for rel in ("denial-triage.sh", "pi/extension.ts", "opencode/plugins/minimal-sandbox.ts"):
            with self.subTest(file=rel):
                self.assertEqual((SANDBOX / rel).read_text().count(self.SIGNATURE), 1)

    def test_signature_matches_each_shell(self) -> None:
        pattern = re.compile(self.SIGNATURE, re.IGNORECASE)
        for line in (
            "bash: foo: command not found",
            "sh: line 1: foo: command not found",
            "zsh: command not found: foo",
            "fish: Unknown command: foo",
        ):
            with self.subTest(line=line):
                self.assertRegex(line, pattern)
        self.assertNotRegex("curl: (22) The requested URL returned error: 404: not found", pattern)


class MakiTest(SandboxTestCase):
    def test_maki_readme_states_wrapper_contract(self) -> None:
        readme = (SANDBOX / "maki" / "README.md").read_text()
        self.assertIn("--append-system-prompt", readme)
        self.assertIn("/usr/share/maki/minimal/primer.md", readme)
        self.assertEqual(list((SANDBOX / "maki").glob("*.lua")), [])


class PiTest(SandboxTestCase):
    def run_pi_extension(self, min_path: str, *, copy_text: bool = True):
        pi_dir = self.tmp / "pi"
        pi_dir.mkdir()
        shutil.copy(SANDBOX / "pi" / "extension.ts", pi_dir / "extension.ts")
        if copy_text:
            for name in ("primer.md", "denial.md"):
                shutil.copy(SANDBOX / name, pi_dir / name)
        return self.run_node_driver(
            PI_DRIVER,
            "driver.mjs",
            [str(pi_dir / "extension.ts")],
            {"MINIMAL_SANDBOX_MIN_PATH": min_path},
        )

    def test_pi_extension_injects_text(self) -> None:
        out = self.run_pi_extension(self.fake_min)
        self.assertEqual(out["sections"], {"minimal_sandbox": (SANDBOX / "primer.md").read_text().strip()})
        denial = (SANDBOX / "denial.md").read_text().strip()
        self.assertEqual(out["denied"]["content"][0]["text"], "bash: foo: command not found")
        self.assertEqual(out["denied"]["content"][1], {"type": "text", "text": denial})
        self.assertEqual(out["denied"]["structuredContent"], {"exit_code": 127})
        self.assertIsNone(out["other"])
        self.assertIsNone(out["nonBash"])
        self.assertIsNone(out["succeeded"])

    def test_pi_extension_empty_min_path_uses_default(self) -> None:
        out = self.run_pi_extension("")
        expected = os.access("/usr/bin/min", os.X_OK)
        self.assertEqual(out["denied"] is not None, expected)

    def test_pi_extension_silent_without_min(self) -> None:
        out = self.run_pi_extension(str(self.tmp / "absent"))
        self.assertEqual(out["sections"], {})
        self.assertIsNone(out["denied"])

    def test_pi_extension_silent_when_text_missing(self) -> None:
        out = self.run_pi_extension(self.fake_min, copy_text=False)
        self.assertEqual(out["sections"], {})
        self.assertIsNone(out["denied"])


class CodexTest(SandboxTestCase):
    def test_codex_hooks_json_wiring(self) -> None:
        hooks = json.loads((SANDBOX / "codex" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "PostToolUse"})
        commands = {
            event: [h["command"] for group in groups for h in group["hooks"]]
            for event, groups in hooks.items()
        }
        self.assertEqual(commands["SessionStart"], [CODEX_INSTALL + "session-primer.sh"])
        self.assertEqual(commands["PostToolUse"], [CODEX_INSTALL + "denial-triage.sh"])
        self.assertEqual([g["matcher"] for g in hooks["PostToolUse"]], ["Bash"])
        for event_groups in hooks.values():
            for group in event_groups:
                for handler in group["hooks"]:
                    self.assertEqual(handler["type"], "command")
                    self.assertIsInstance(handler["timeout"], int)

    def test_codex_post_tool_use_payload_emits_post_tool_use(self) -> None:
        payload = json.dumps(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "foo"},
                "tool_response": "bash: foo: command not found\n",
            }
        )
        result = run_script("denial-triage.sh", payload, self.fake_min)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PostToolUse")
        self.assertEqual(out["additionalContext"], (SANDBOX / "denial.md").read_text().rstrip("\n"))

    def test_codex_primer_fits_context_limit(self) -> None:
        self.assertLess(len((SANDBOX / "primer.md").read_text()), 2500 * 4)


class OpencodeTest(SandboxTestCase):
    def run_opencode_plugin(self, min_path: str, text_dir: Path):
        return self.run_node_driver(
            OPENCODE_DRIVER,
            "opencode-driver.mjs",
            [str(SANDBOX / "opencode" / "plugins" / "minimal-sandbox.ts")],
            {"MINIMAL_SANDBOX_MIN_PATH": min_path, "MINIMAL_SANDBOX_TEXT_DIR": str(text_dir)},
        )

    def test_opencode_has_no_static_instructions(self) -> None:
        self.assertFalse((SANDBOX / "opencode" / "opencode.json").exists())

    def test_opencode_plugin_pushes_primer(self) -> None:
        out = self.run_opencode_plugin(self.fake_min, SANDBOX)
        primer = (SANDBOX / "primer.md").read_text().rstrip("\n")
        self.assertEqual(out["sessionRegistered"], ["context"])
        self.assertEqual(out["system"], [{"type": "text", "text": "base"}, {"type": "text", "text": primer}])

    def test_opencode_plugin_appends_denial_text(self) -> None:
        out = self.run_opencode_plugin(self.fake_min, SANDBOX)
        denial = (SANDBOX / "denial.md").read_text().rstrip("\n")
        self.assertEqual(out["registered"], ["execute.after"])
        cases = (
            ("denied", "bash: foo: command not found"),
            ("interactive", "Error: Cannot run interactive tasks from within an environment"),
        )
        for key, original in cases:
            with self.subTest(key=key):
                self.assertEqual(
                    out[key]["content"],
                    [{"type": "text", "text": original}, {"type": "text", "text": denial}],
                )
                self.assertIn(out[key]["metadata"]["exit"], (1, 127))
        for key in ("other", "zeroExit", "nonShell", "codemode"):
            with self.subTest(key=key):
                self.assertEqual(len(out[key]["content"]), 1)
        self.assertIsNone(out["errored"])

    def test_opencode_plugin_inert_without_min(self) -> None:
        out = self.run_opencode_plugin(str(self.tmp / "absent"), SANDBOX)
        self.assertEqual(out["registered"], [])
        self.assertEqual(out["sessionRegistered"], [])
        self.assertEqual(out["system"], [{"type": "text", "text": "base"}])
        self.assertEqual(len(out["denied"]["content"]), 1)

    def test_opencode_plugin_silent_when_text_missing(self) -> None:
        out = self.run_opencode_plugin(self.fake_min, self.tmp / "no-such-dir")
        self.assertEqual(out["registered"], ["execute.after"])
        self.assertEqual(out["system"], [{"type": "text", "text": "base"}])
        self.assertEqual(len(out["denied"]["content"]), 1)


if __name__ == "__main__":
    unittest.main()
