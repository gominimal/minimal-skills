#!/usr/bin/env python3
"""Eval runner for minimal-skills. evals/SCHEMA.md is its binding contract.

Run with: uv run --project evals evals/runner.py [flags]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVALS_DIR.parent
CASES_DIR = EVALS_DIR / "cases"
SKILLS_DIR = REPO_ROOT / "skills"

sys.path.insert(0, str(EVALS_DIR))

import checks as checks_mod  # noqa: E402
import readme_parity  # noqa: E402

DEFAULT_ALLOWED_TOOLS = {
    "text": ["Skill"],
    "functional": ["Skill", "Bash", "Read", "Write", "Edit"],
}
TRIAL_TIMEOUT_S = {"text": 300, "functional": 900}
ASSERT_TIMEOUT_S = 30
# Bytes of assert stdout/stderr kept per command. A live-behaviour assert that
# fails is useless without its output, but a runaway command must not bloat the
# report either.
ASSERT_OUTPUT_TAIL = 2000
# The text tier hard-denies these tools, which run commands or change files.
# run_trial explains why.
EXEC_TOOLS = [
    "Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch",
    "Task", "Agent", "KillShell", "BashOutput",
]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="runner.py",
        description="minimal-skills eval runner (contract: evals/SCHEMA.md)",
    )
    parser.add_argument(
        "--skill", action="append", metavar="NAME",
        help=(
            "skill to run cases for. Repeat it for more skills. "
            "The default is all skills"
        ),
    )
    parser.add_argument(
        "--id", action="append", metavar="CASE_ID", dest="ids",
        help=(
            "case id to run. Repeat it for more cases. "
            "The default is all cases"
        ),
    )
    parser.add_argument(
        "--tier", choices=["text", "functional", "all"], default="text",
        help="case tier to run (default: text)",
    )
    parser.add_argument(
        "--suite", choices=["regression", "capability", "all"], default="all",
        help="case suite to run (default: all)",
    )
    parser.add_argument(
        "--trials", type=int, default=1,
        help="trials per case unless the case sets its own (default: 1)",
    )
    parser.add_argument(
        "--retries", type=int, default=2,
        help=(
            "extra attempts for a REGRESSION case that fails, to absorb model "
            "nondeterminism (default: 2). A case passes if any attempt passes. "
            "Set 0 to disable retries. Only failures cost anything, because a "
            "green suite never retries. "
            "--without-skill overrides it and always runs one attempt "
            "of one trial"
        ),
    )
    parser.add_argument(
        "--without-skill", action="store_true",
        help=(
            "obsolescence mode, which does not install the skills "
            "into the workspace"
        ),
    )
    parser.add_argument(
        "--judge", action="store_true",
        help="enable the LLM style judge, which is advisory and off by default",
    )
    parser.add_argument(
        "--model", default="sonnet",
        help="model passed to the claude CLI (default: sonnet)",
    )
    parser.add_argument(
        "--skip-permissions", action="store_true",
        help=(
            "pass --dangerously-skip-permissions to claude, "
            "in CI containers only"
        ),
    )
    parser.add_argument("--report", metavar="PATH", help="write the JSON report here")
    parser.add_argument(
        "--summary", metavar="PATH",
        help=(
            "write a markdown summary here. "
            "CI appends it to $GITHUB_STEP_SUMMARY"
        ),
    )
    parser.add_argument(
        "--lint-urls", action="store_true",
        help=(
            "no-LLM mode that checks that every minimal.dev URL "
            "in skills/ returns 200"
        ),
    )
    parser.add_argument(
        "--lint-readme-parity", action="store_true",
        help=(
            "no-LLM mode that checks that the gominimal/minimal README's "
            "three-command block matches the minimal-setup skill"
        ),
    )
    return parser.parse_args(argv)


# --- URL lint mode, which needs no API key and never invokes claude ---


def lint_urls() -> int:
    files = [
        path
        for pattern in ("*/SKILL.md", "*/references/*")
        for path in sorted(SKILLS_DIR.glob(pattern))
        if path.is_file()
    ]
    if not files:
        print("no skill files found")
        return 0
    urls: list[str] = []
    for path in files:
        for url in checks_mod.extract_minimal_urls(path.read_text(errors="replace")):
            if url not in urls:
                urls.append(url)
    if not urls:
        print(f"no minimal.dev URLs found in {len(files)} skill file(s)")
        return 0
    import requests

    failures = 0
    for url in urls:
        try:
            response = requests.get(url, timeout=checks_mod.URL_TIMEOUT_S, allow_redirects=True)
            if "/auth/" in response.url:
                # An auth wall means the content is not publicly readable. See
                # checks.url_is_200.
                status = "AUTH"
                ok = False
            else:
                status = str(response.status_code)
                ok = response.status_code == 200
        except requests.RequestException as exc:
            status = f"ERR({type(exc).__name__})"
            ok = False
        print(f"{status:>4}  {url}")
        if not ok:
            failures += 1
    print(f"{len(urls) - failures}/{len(urls)} URLs OK")
    return 1 if failures else 0


# --- case discovery ---


def discover_cases(args: argparse.Namespace) -> list[tuple[str, dict]]:
    selected: list[tuple[str, dict]] = []
    if not CASES_DIR.is_dir():
        return selected
    for case_file in sorted(CASES_DIR.glob("*/cases.json")):
        skill = case_file.parent.name
        if args.skill and skill not in args.skill:
            continue
        # --id filters inside the per-file loop below.
        try:
            cases = json.loads(case_file.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f"warning: cannot read {case_file}: {exc}", file=sys.stderr)
            continue
        if not isinstance(cases, list):
            print(f"warning: {case_file} is not a JSON array; skipping", file=sys.stderr)
            continue
        for case in cases:
            if not isinstance(case, dict):
                continue
            tier = case.get("tier", "text")
            suite = case.get("suite", "regression")
            if args.ids and case.get("id") not in args.ids:
                continue
            if args.tier != "all" and tier != args.tier:
                continue
            if args.suite != "all" and suite != args.suite:
                continue
            selected.append((skill, case))
    return selected


def known_skill_names() -> list[str]:
    names: set[str] = set()
    for root in (SKILLS_DIR, CASES_DIR):
        if root.is_dir():
            for child in root.iterdir():
                if child.is_dir() and child.name.startswith("minimal-"):
                    names.add(child.name)
    return sorted(names)


# --- stream-json parsing ---


def _find_tool_uses(obj: object, out: list[dict]) -> None:
    if isinstance(obj, dict):
        if obj.get("type") == "tool_use":
            out.append(obj)
        for value in obj.values():
            _find_tool_uses(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _find_tool_uses(value, out)


def _collect_strings(obj: object, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            out.append(str(key))
            _collect_strings(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _collect_strings(value, out)


def detect_triggered_skills(events: list[dict], known: list[str]) -> list[str]:
    """Return the minimal-* skills that a Skill tool_use event invoked.

    The match is liberal.
    """
    triggered: set[str] = set()
    tool_uses: list[dict] = []
    for event in events:
        _find_tool_uses(event, tool_uses)
    for tool_use in tool_uses:
        name = tool_use.get("name", "")
        if name in known:
            triggered.add(name)
            continue
        if name != "Skill":
            continue
        strings: list[str] = []
        _collect_strings(tool_use.get("input", {}), strings)
        for text in strings:
            for skill in known:
                if skill in text:
                    triggered.add(skill)
    return sorted(triggered)


def extract_response_text(events: list[dict]) -> str:
    """Return the final "result" event's "result" field, else the assistant
    text blocks."""
    result_text = None
    for event in events:
        if event.get("type") == "result" and isinstance(event.get("result"), str):
            result_text = event["result"]
    if result_text is not None:
        return result_text
    parts: list[str] = []
    for event in events:
        if event.get("type") != "assistant":
            continue
        message = event.get("message") or {}
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
    return "\n".join(parts)


# Error result subtypes that are the case's outcome, not the CLI failing,
# mapped to the trial reason they record. Running out of turns means the
# model did not finish the task, and a retry with backoff only repeats it. In
# one run, a functional case hit --max-turns on every attempt of every trial,
# and the report listed it as bare infra errors.
CASE_OUTCOME_SUBTYPES = {"error_max_turns": "max_turns"}


def _is_infra_error(returncode: int, events: list[dict]) -> bool:
    """Return True when the claude invocation itself failed, not the case:
    nonzero exit with no usable result event, an error result whose subtype
    is not a case outcome, or a run that produced no events at all."""
    result_events = [e for e in events if e.get("type") == "result"]
    if not events:
        return True
    if any(
        e.get("is_error") and e.get("subtype") not in CASE_OUTCOME_SUBTYPES
        for e in result_events
    ):
        return True
    return returncode != 0 and not result_events


def _case_outcome(events: list[dict]) -> str | None:
    """Return the trial reason for an error result that is a case outcome.

    Return None when there is no such result.
    """
    for event in events:
        if event.get("type") == "result" and event.get("is_error"):
            outcome = CASE_OUTCOME_SUBTYPES.get(event.get("subtype"))
            if outcome:
                return outcome
    return None


def _infra_error_detail(stderr: str | None, events: list[dict]) -> str:
    """Return the stderr tail plus the last result event's subtype and error
    text, so the report says why the invocation failed. Infra errors with
    empty stderr once left a night of failures with no recorded cause.
    """
    parts = []
    results = [e for e in events if e.get("type") == "result"]
    if results:
        last = results[-1]
        parts.append(f"result subtype={last.get('subtype')}")
        if last.get("errors"):
            parts.append(f"errors={last['errors']}"[:500])
        if isinstance(last.get("result"), str) and last["result"]:
            parts.append(f"result={last['result']}"[:500])
    stderr_tail = (stderr or "").strip()[-500:]
    if stderr_tail:
        parts.append(f"stderr={stderr_tail}")
    return "; ".join(parts)


def parse_stream_json(stdout: str) -> list[dict]:
    events: list[dict] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            events.append(obj)
    return events


# --- trial execution ---


def install_skills(workspace: Path) -> None:
    """Copy ALL skill directories into <workspace>/.claude/skills/."""
    if not SKILLS_DIR.is_dir():
        return
    dest_root = workspace / ".claude" / "skills"
    dest_root.mkdir(parents=True, exist_ok=True)
    for child in sorted(SKILLS_DIR.iterdir()):
        if child.is_dir():
            shutil.copytree(child, dest_root / child.name)


def seed_workspace(workspace: Path, case: dict, args: argparse.Namespace) -> None:
    if not args.without_skill:
        install_skills(workspace)
    # Seed declared project files so "this project" prompts are coherent.
    for rel_path, content in (case.get("workspace_files") or {}).items():
        target = workspace / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)


def run_checks(case: dict, result: checks_mod.Result) -> tuple[dict[str, bool], bool]:
    outcomes: dict[str, bool] = {}
    all_ok = True
    for spec in case.get("expected_checks") or []:
        if isinstance(spec, str):
            name, check_args = spec, {}
        else:
            name, check_args = spec.get("name", ""), spec.get("args") or {}
        check = checks_mod.CHECK_REGISTRY.get(name)
        if check is None:
            print(f"    unknown check name: {name!r}", file=sys.stderr)
            ok = False
        else:
            try:
                ok = bool(check(check_args, result))
            except Exception as exc:
                print(f"    check {name} raised {type(exc).__name__}: {exc}", file=sys.stderr)
                ok = False
        key, i = name, 2
        while key in outcomes:
            key = f"{name}#{i}"
            i += 1
        outcomes[key] = ok
        all_ok = all_ok and ok
    return outcomes, all_ok


def assert_output_tail(stream: str | bytes | None) -> str:
    """Return the last ASSERT_OUTPUT_TAIL bytes of a captured stream, decoded.

    Two shapes arrive here. subprocess.run returns str, but
    subprocess.TimeoutExpired carries what the command emitted before the kill
    as bytes, even under text=True. Both are measured in bytes, because a cap
    counted in characters would let multibyte output run past the byte budget
    the constant names. Slicing before decoding also means a runaway command's
    output is never fully decoded only to throw most of it away. The cost is a
    cut that can land mid-codepoint, and errors="replace" absorbs it.
    """
    if stream is None:
        return ""
    if isinstance(stream, str):
        stream = stream.encode("utf-8", "replace")
    return stream[-ASSERT_OUTPUT_TAIL:].decode("utf-8", "replace")


def run_asserts(case: dict, workspace: Path) -> tuple[list[dict], bool]:
    """Run each functional assert, keeping enough output to debug a failure.

    Returns (records, all_ok). This function used to return a bare bool and
    throw the output away. A nightly behaviour regression then reported
    `asserts_ok: false` and nothing else, and someone had to reproduce it by
    hand to learn what the command printed. The records are truncated, so they
    stay bounded.
    """
    timeout = case.get("assert_timeout_s") or ASSERT_TIMEOUT_S
    records: list[dict] = []
    all_ok = True
    for command in case.get("functional_asserts") or []:
        entry: dict = {"command": command}
        try:
            completed = subprocess.run(
                command, shell=True, cwd=workspace,
                capture_output=True, text=True, timeout=timeout,
            )
            entry["returncode"] = completed.returncode
            entry["ok"] = completed.returncode == 0
            if completed.returncode != 0:
                entry["stdout"] = assert_output_tail(completed.stdout)
                entry["stderr"] = assert_output_tail(completed.stderr)
        except subprocess.TimeoutExpired as exc:
            entry["ok"] = False
            entry["timed_out_after_s"] = timeout
            entry["stdout"] = assert_output_tail(exc.stdout)
            entry["stderr"] = assert_output_tail(exc.stderr)
        records.append(entry)
        if not entry["ok"]:
            all_ok = False
    return records, all_ok


def run_trial(
    skill: str, case: dict, args: argparse.Namespace, known: list[str]
) -> dict:
    tier = case.get("tier", "text")
    allowed_tools = case.get("allowed_tools") or DEFAULT_ALLOWED_TOOLS.get(tier, ["Skill"])
    timeout = TRIAL_TIMEOUT_S.get(tier, TRIAL_TIMEOUT_S["text"])
    workspace = Path(tempfile.mkdtemp(prefix="minimal-skills-eval-"))
    record: dict = {
        "triggered_skills": [],
        "trigger_ok": False,
        "checks": {},
        "asserts": [],
        "asserts_ok": False,
        "passed": False,
        "duration_s": 0.0,
    }
    start = time.monotonic()
    try:
        command = [
            "claude", "-p", case["prompt"],
            "--output-format", "stream-json",
            "--verbose",
            "--max-turns", "10",
            "--model", args.model,
            "--allowedTools", ",".join(allowed_tools),
        ]
        # --allowedTools only pre-APPROVES. It does not restrict. Without a
        # deny list, a local run inherits the developer's own permission
        # allowlists, and a "text" case can run real commands on their
        # machine. In one run, a text case activated a live session on the
        # host. The text tier hard-denies every tool that runs commands or
        # changes files unless the case allows it.
        if tier == "text":
            denied = [t for t in EXEC_TOOLS if t not in allowed_tools]
            if denied:
                command += ["--disallowedTools", ",".join(denied)]
        if args.skip_permissions:
            command.append("--dangerously-skip-permissions")
        # A CLI-level failure is a nonzero exit with no result event, or an
        # error result that is not a case outcome. It is INFRA noise, such as
        # rate limits, auth errors and transient API errors. It says nothing
        # about the skill, so the runner retries with backoff instead of
        # grading it. In one nightly run, a shared-token rate limit turned the
        # tail of the run into failures of about 1s each, recorded as skill
        # regressions.
        # --without-skill never retries, and that includes this loop. There,
        # one attempt, recorded as an infra error, is the whole budget.
        backoffs = (0,) if args.without_skill else (0, 15, 45)
        events: list[dict] = []
        for attempt, backoff_s in enumerate(backoffs):
            if backoff_s:
                print(
                    f"  infra error; retrying in {backoff_s}s "
                    f"(attempt {attempt + 1}/{len(backoffs)})",
                    file=sys.stderr,
                )
                time.sleep(backoff_s)
            # Every attempt starts from a freshly seeded workspace. An attempt
            # can edit files and still die as an infra error, and a retry that
            # inherits those edits grades a different task. In one run, a
            # retry found the task that its failed attempt had written and
            # answered that nothing needed changing.
            if attempt:
                shutil.rmtree(workspace, ignore_errors=True)
                workspace.mkdir(mode=0o700)
            seed_workspace(workspace, case, args)
            try:
                completed = subprocess.run(
                    command, cwd=workspace, env=os.environ.copy(),
                    capture_output=True, text=True, timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                record["reason"] = "timeout"
                return record
            events = parse_stream_json(completed.stdout or "")
            if not _is_infra_error(completed.returncode, events):
                break
            record["infra_errors"] = record.get("infra_errors", 0) + 1
        else:
            record["reason"] = "infra_error"
            detail = _infra_error_detail(completed.stderr, events)
            if detail:
                record["infra_error_detail"] = detail
            return record

        response_text = extract_response_text(events)
        triggered = detect_triggered_skills(events, known)
        record["triggered_skills"] = triggered
        if case.get("should_trigger", True):
            record["trigger_ok"] = skill in triggered
        else:
            record["trigger_ok"] = not triggered

        # The report keeps an excerpt, so a reader can diagnose failed checks
        # from evidence instead of re-running the trial.
        record["response_excerpt"] = response_text[:4000]

        result = checks_mod.Result(
            response_text=response_text, events=events, workspace=workspace
        )
        record["checks"], checks_ok = run_checks(case, result)
        record["asserts"], record["asserts_ok"] = run_asserts(case, workspace)
        record["passed"] = record["trigger_ok"] and checks_ok and record["asserts_ok"]
        # A case outcome such as running out of turns fails the trial even if
        # the partial work passes. The checks and asserts still ran above, so
        # the report shows how far it got.
        outcome = _case_outcome(events)
        if outcome:
            record["reason"] = outcome
            record["passed"] = False

        if args.judge:
            import judge as judge_mod

            skill_md_path = SKILLS_DIR / skill / "SKILL.md"
            skill_md = (
                skill_md_path.read_text(errors="replace")
                if skill_md_path.is_file()
                else None
            )
            record["judge"] = judge_mod.judge_style(response_text, skill_md)
        return record
    finally:
        record["duration_s"] = round(time.monotonic() - start, 2)
        shutil.rmtree(workspace, ignore_errors=True)


# --- reporting ---


def case_pass(suite: str, trials: list[dict]) -> bool:
    passed = sum(1 for t in trials if t["passed"])
    if suite == "regression":
        return passed * 2 > len(trials)  # strict majority: 2/3, 1/1
    return passed * 2 >= len(trials)  # capability: >= 50%


def trial_failures(trial: dict) -> list[str]:
    """Name what failed a trial: the check, assert, trigger or outcome."""
    if trial["passed"]:
        return []
    # A timeout or exhausted infra retries returns before anything is graded.
    if trial.get("reason") in ("timeout", "infra_error"):
        return [trial["reason"]]
    failures = [k for k, ok in trial.get("checks", {}).items() if not ok]
    failures += [
        f"assert `{a['command']}`" for a in trial.get("asserts", []) if not a.get("ok")
    ]
    if not trial.get("trigger_ok", True):
        failures.append("trigger")
    if trial.get("reason"):
        failures.append(trial["reason"])
    return failures or ["unknown"]


def pass_rate(cases: list[dict]) -> float | None:
    if not cases:
        return None
    return round(sum(1 for c in cases if c["passed"]) / len(cases), 4)


def render_summary(case_reports: list[dict], totals: dict) -> str:
    lines = [
        "# minimal-skills eval summary",
        "",
        "| id | skill | suite | trials | verdict |",
        "|---|---|---|---|---|",
    ]
    for case in case_reports:
        passed = sum(1 for t in case["trials"] if t["passed"])
        verdict = "pass" if case["passed"] else "fail"
        if case.get("flaky"):
            verdict += f" (flaky, attempt {case['attempts']})"
        lines.append(
            f"| {case['id']} | {case['skill']} | {case['suite']} "
            f"| {passed}/{len(case['trials'])} | {verdict} |"
        )
    if not case_reports:
        lines.append("| _no cases matched_ | | | | |")

    flaky = [c["id"] for c in case_reports if c.get("flaky")]
    if flaky:
        lines += [
            "",
            f"**Flaky ({len(flaky)}):** {', '.join(flaky)} — passed with a failed "
            "trial or only on a retry. Not a build failure, but each one is a case "
            "whose assertion or prompt is sensitive to model nondeterminism; worth "
            "tightening.",
        ]

    # What failed, per case, counted over every attempt's trials, so a check
    # that rejects correct answers is visible without the JSON report, even
    # when a retry passed cleanly.
    failing = []
    for case in case_reports:
        all_trials = [t for a in case.get("earlier_attempts", []) for t in a]
        all_trials += case["trials"]
        counts: dict[str, int] = {}
        for trial in all_trials:
            for name in trial_failures(trial):
                counts[name] = counts.get(name, 0) + 1
        if counts:
            n = len(all_trials)
            detail = ", ".join(f"{name} ({k}/{n})" for name, k in counts.items())
            failing.append(f"- {case['id']}: {detail}")
    if failing:
        lines += ["", "**Failed trials by cause:**", "", *failing]

    def fmt(rate: float | None) -> str:
        return "n/a" if rate is None else f"{rate * 100:.0f}%"

    lines += [
        "",
        f"**Totals:** regression pass rate {fmt(totals['regression_pass_rate'])}, "
        f"capability pass rate {fmt(totals['capability_pass_rate'])}",
        "",
    ]
    return "\n".join(lines)


def write_outputs(args: argparse.Namespace, case_reports: list[dict],
                  partial: bool) -> tuple[list[dict], dict]:
    """Write the JSON report and markdown summary for the cases so far."""
    regression = [c for c in case_reports if c["suite"] == "regression"]
    capability = [c for c in case_reports if c["suite"] == "capability"]
    totals = {
        "regression_pass_rate": pass_rate(regression),
        "capability_pass_rate": pass_rate(capability),
    }
    if args.report:
        report = {
            "run": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "args": vars(args),
                "partial": partial,
            },
            "cases": case_reports,
            "totals": totals,
        }
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        if not partial:
            print(f"report written to {report_path}", file=sys.stderr)
    if args.summary:
        summary_path = Path(args.summary)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(render_summary(case_reports, totals))
        if not partial:
            print(f"summary written to {summary_path}", file=sys.stderr)
    return regression, totals


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.lint_urls:
        return lint_urls()

    if args.lint_readme_parity:
        return readme_parity.main([])

    # Obsolescence mode measures whether the bare model passes. A
    # retry-until-pass loop measures whether it CAN pass, which is a different
    # question.
    if args.without_skill:
        args.retries = 0

    if shutil.which("claude") is None:
        print("error: claude CLI not found on PATH", file=sys.stderr)
        return 2

    selected = discover_cases(args)

    # Functional cases drive a real `min`. Without one, they fail as a missing
    # binary, and the failure reads as a skill regression. The runner says so
    # up front instead.
    if shutil.which("min") is None:
        functional = [
            f"{skill}:{case.get('id')}"
            for skill, case in selected
            if case.get("tier") == "functional"
        ]
        if functional:
            print(
                "error: `min` not found on PATH, but these functional cases "
                "need a real install: " + ", ".join(functional) +
                "\n       install Minimal, or pass --tier text to skip them",
                file=sys.stderr,
            )
            return 2
    known = known_skill_names()
    if not selected:
        print("no cases matched the given filters", file=sys.stderr)

    case_reports: list[dict] = []
    for skill, case in selected:
        case_id = case.get("id", "?")
        suite = case.get("suite", "regression")
        tier = case.get("tier", "text")
        # One trial per case in obsolescence mode, whatever --trials or the
        # case says. The budget must not depend on a workflow flag staying put.
        trials_n = 1 if args.without_skill else (case.get("trials") or args.trials)
        print(
            f"[{case_id}] skill={skill} suite={suite} tier={tier} trials={trials_n}",
            file=sys.stderr,
        )
        # A regression case must pass a majority of its trials, and a failed
        # case is retried as a whole. Under the old every-trial rule, one
        # marginal check among about 80 cases failed the nightly most nights.
        # From 2026-09-24 through 10-01, a different case failed each night,
        # and each was a correct answer that tripped a regex on one trial in
        # three. Only failures cost anything, and a broken case fails every
        # trial of every attempt.
        max_attempts = 1 + max(0, args.retries) if suite == "regression" else 1
        trials: list[dict] = []
        earlier_attempts: list[list[dict]] = []
        for attempt in range(1, max_attempts + 1):
            if trials:
                earlier_attempts.append(trials)
            trials = []
            for i in range(trials_n):
                record = run_trial(skill, case, args, known)
                status = "PASS" if record["passed"] else "FAIL"
                if record.get("reason"):
                    status += f" ({record['reason']})"
                label = f"  trial {i + 1}/{trials_n}"
                if attempt > 1:
                    label += f" (attempt {attempt}/{max_attempts})"
                print(f"{label}: {status} in {record['duration_s']}s", file=sys.stderr)
                trials.append(record)
            passed = case_pass(suite, trials)
            if passed or attempt == max_attempts:
                break
            print(
                f"  case {case_id}: failed attempt {attempt}/{max_attempts}, retrying",
                file=sys.stderr,
            )
        # Passing only on a later attempt, or with a failed trial, is a real
        # signal even though it does not fail the build, so surface it rather
        # than burying it.
        flaky = passed and (attempt > 1 or any(not t["passed"] for t in trials))
        case_reports.append({
            "id": case_id,
            "skill": skill,
            "suite": suite,
            "tier": tier,
            "should_trigger": case.get("should_trigger", True),
            "trials": trials,
            "earlier_attempts": earlier_attempts,
            "passed": passed,
            "attempts": attempt,
            "flaky": flaky,
        })
        n_pass = sum(1 for t in trials if t["passed"])
        note = (
            f" [FLAKY: passed on attempt {attempt}/{max_attempts}, "
            f"{n_pass}/{len(trials)} trials]" if flaky else ""
        )
        print(
            f"  case {case_id}: {'PASS' if passed else 'FAIL'} "
            f"({n_pass}/{len(trials)} trials){note}",
            file=sys.stderr,
        )
        # Rewrite the outputs after every case so a job timeout leaves the
        # cases that did finish on disk instead of nothing.
        write_outputs(args, case_reports, partial=True)

    regression, _ = write_outputs(args, case_reports, partial=False)

    regression_failed = [c for c in regression if not c["passed"]]
    if regression_failed:
        ids = ", ".join(c["id"] for c in regression_failed)
        print(f"FAIL: regression case(s) failed: {ids}", file=sys.stderr)
        return 1
    print("all regression cases passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
