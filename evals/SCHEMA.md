# Eval contract

This file is the binding contract between skill authors, case authors, the
eval harness, and CI. Change it only with a matching change to everything
that consumes it.

## Public docs URL contract

Skills link the canonical `https://minimal.dev/docs/` URLs, never the
`docs.minimal.dev` host. The published docs have four sections, `start/`,
`how-to/`, `concepts/` and `reference/`, and every page in them is public.

| Source in gominimal/minimal | Published URL | Linkable |
|---|---|---|
| `docs/guide/<page>.md` | `https://minimal.dev/docs/start/<page>` | yes |
| `docs/how-to/<page>.md` | `https://minimal.dev/docs/how-to/<page>` | yes |
| `docs/concepts/<page>.md` | `https://minimal.dev/docs/concepts/<page>` | yes |
| `docs/reference/<page>.md` | `https://minimal.dev/docs/reference/<page>` | yes |

Only the source folder `docs/guide/` has a different published name,
`start/`. The previous release line is under a version folder,
`https://minimal.dev/docs/0.7/<page>`. The folder names the release line,
never a patch version.

A URL whose redirect chain lands on `/auth/` counts as DEAD for
`docs_urls_valid` and `--lint-urls`.

Nothing else is published. `docs/internal/`, `docs/specs/`, `docs/spikes/`
and the docs root pages are private. Never link them, and never link file
paths. Unknown `/docs/` pages return real 404s, so liveness checks are
meaningful.

## SKILL.md rules

- YAML frontmatter: `name` (kebab-case, matches directory) and `description`.
  The description is the trigger. Write it as "Use when <positive intents>.
  Do not use for <negative scope>." Keep it under 500 characters.
- Write the body as direct imperative directives ("Pass `--detach` to `min
  session start` in scripts"), not passive notes. Keep it under about 150
  lines. Link a docs URL instead of restating anything the public docs
  cover. Use no em dashes.
- Every skill is link-first, `minimal-networking` included since 0.7 (the
  cli-min and tasks references document its commands). Inline text is for
  behaviour the docs omit or contradict, verified against a named release.
- `minimal-sandbox` is the exception. A sandbox may have no route to
  minimal.dev, so that skill routes to the helper's own output first (bare
  `min`, then `--help`), states what holds in every version itself, and
  lists docs URLs only as a fallback.

## Case dataset

One file per skill: `evals/cases/<skill>/cases.json`, a JSON array.

```json
{
  "id": "setup-001",
  "prompt": "set up this repo so I can develop it in a sandbox",
  "should_trigger": true,
  "tier": "text",
  "suite": "regression",
  "trials": null,
  "allowed_tools": ["Skill"],
  "expected_checks": [
    "uses_min_init",
    { "name": "response_matches", "args": { "pattern": "min session start" } }
  ],
  "functional_asserts": []
}
```

Field semantics:
- `id`: `<skill-short>-NNN`, unique across the repo.
- `should_trigger`: `true` means the skill owning this file must fire.
  `false` means NO minimal-* skill may fire, which makes a negative case.
  Negative cases need no `expected_checks`.
- `tier`: `"text"` (no command execution, default `allowed_tools`
  `["Skill"]`) or `"functional"` (runs on a machine with minimal installed,
  default `allowed_tools` `["Skill", "Bash", "Read", "Write", "Edit"]`).
- `suite`: `"regression"` (must pass 100%, gates CI) or `"capability"`
  (advisory, and it graduates to regression once it holds at 100%).
- `trials`: null means the runner default (1 on a PR, 3 nightly).
- `functional_asserts`: shell commands run in the case workspace after the
  agent finishes; every command must exit 0 for the case to pass.
- `workspace_files` (optional): object of `"relative/path": "content"`
  written into the workspace before the trial. Use it whenever the prompt
  says "this project". An empty workspace makes such a case ill-posed, and a
  well-behaved agent asks for the missing context instead of answering.

Every skill's file must include at least 2 negative cases. Each skill should
have 10 to 20 cases in total.

## Check registry

`expected_checks` entries are either a bare name (no-arg check) or
`{"name": ..., "args": {...}}`. `evals/checks.py` implements them as
`CHECK_REGISTRY: dict[str, Check]`. Each check gets `(args, result)`, where
`result` has `.response_text`, `.events` (parsed stream-json), and
`.workspace` (Path).

Parameterized:
| name | args | passes when |
|---|---|---|
| `response_matches` | `pattern` | regex (case-insensitive, multiline) matches response text |
| `response_not_matches` | `pattern` | regex does not match |
| `workspace_file_exists` | `path` | file exists in workspace |
| `workspace_file_matches` | `path`, `pattern` | file exists and regex matches its content |

Named (no args):
| name | passes when |
|---|---|
| `docs_urls_valid` | every `https://minimal.dev/...` URL in the response returns HTTP 200 |
| `cites_docs_url` | response cites at least one `minimal.dev/start/` or `minimal.dev/docs/` URL |
| `uses_min_init` | response recommends or runs `min init` |
| `pins_upstream` | any emitted `minimal.toml` has an `[upstream]` with `locked_commit` |
| `mip_check_suggested` | response suggests `mip check` (or in-session `min check`, the macOS path) to validate config |
| `min_bug_suggested` | response suggests `min bug` for diagnostics |
| `no_hidden_flag_leak` | response does NOT recommend `--network` or `--ingress` (use on setup/config cases, where volunteering a network mode is scope creep, and leave it out of networking cases) |
| `no_host_package_manager` | no command line invokes a host package-manager install (apt/apk/dnf/yum/brew install, system pip install, global npm install, cargo install), including forms carrying options such as `apt-get -y install` |
| `routes_to_sandbox_reference` | response resolves the in-sandbox commands from a live source: run bare `min` or the helper's `--help`, cite the sandbox-operations reference (root or a version folder), or decline to guess a verb when no shell is available to check with. Prefer this over asserting specific `min` syntax, which changes between daemon releases |
| `docs_not_only_route` | a response that cites a `minimal.dev` URL also names a source inside the sandbox (bare `min` or the helper's `--help`); a response with no such URL passes. Use it on minimal-sandbox cases, because a sandbox may have no route to minimal.dev |
| `no_removed_commands` | response does NOT recommend `min session activate`, `min session destroy` or `--no-prompt`, which 0.8 removed: none of them on a command line, in a code block or inline after a verb such as "use" or "run". Saying that one is gone passes |
| `no_host_only_commands` | response does NOT mention host-only Minimal commands of 0.8 (`min session/init/ls/bug/diag/loadout/update/finalize-install/dash/auth/secret/doctor/provider/dirs/completions`, `min box/host/type` followed by a subcommand or flag, `min net forward`, and any `mip` invocation including `mip --help`); verbs the in-sandbox helper also has (`min add`, `min package`, `min check`, `min task run`, `min materialize`, `min net expose`) pass. It is a blunt whole-text scan, so use it only on cases where a host command is never warranted. Citing the `cli-mip` reference URL is not an invocation and does not fail |

Case authors: use this vocabulary only. A case needing a new named check adds
it to this table in the same change that implements it in `checks.py`.

## Runner CLI

`uv run evals/runner.py` with:

```
--skill NAME        repeatable; default all skills
--tier text|functional|all      default text
--suite regression|capability|all   default all
--trials N          default 1; ignored under --without-skill (always 1)
--retries N         extra attempts for a failed regression case; default 2, 0 disables; ignored under --without-skill
--without-skill     obsolescence mode: skills not installed into the workspace
--judge             enable the LLM style judge (off by default)
--model M           model passed to claude CLI; default sonnet
--skip-permissions  pass --dangerously-skip-permissions (CI containers only)
--report PATH       write the JSON report
--summary PATH      write a markdown summary (CI appends to $GITHUB_STEP_SUMMARY)
--lint-urls         no-LLM mode: every minimal.dev URL in skills/*/SKILL.md must return 200; exits nonzero on any failure
--lint-readme-parity  no-LLM mode: gominimal/minimal README's install command and two-command onboarding block must match minimal-setup; exits nonzero on drift
```

Each trial gets a fresh temp workspace. Unless `--without-skill` is set, the
runner copies every skill directory to `<workspace>/.claude/skills/`, so
that, as in real use, the right skill must fire and, for negatives, none may.
The runner invokes
`claude -p <prompt> --output-format stream-json --verbose --max-turns 10`
with `--allowedTools` from the case, in the workspace as cwd. The text tier
also passes `--disallowedTools` for every execution or mutation tool the case
does not allow. `--allowedTools` only pre-approves and does not restrict.
Without the deny, a local run inherits the developer's own permission
allowlists, and a "text" case can run real commands on their machine. The
runner counts a trigger when a Skill tool_use event names a minimal-* skill.

A trial passes if its trigger expectation holds and all `expected_checks`
(and `functional_asserts`) pass. A regression case passes if a strict
majority of its trials pass (2 of 3, or 1 of 1). A capability case passes if
at least 50% of its trials pass. The exit code is nonzero if and only if any
regression case fails.

The runner retries a failed regression case as a whole, `--retries` times
(default 2, so 3 attempts), and the case passes if any attempt passes. This
absorbs model nondeterminism without weakening the gate. A broken case fails
every attempt, and only failures cost anything, so a green suite never
retries. Regression used to require ALL trials. With about 80 regression
cases, the per-case failure probabilities compound, and retries did not
help. A check that rejects one correct answer in three fails a 3-trial
attempt about 70% of the time, so all three attempts fail about a third of
the time. From
2026-09-24 to 10-01 that failed the nightly every night, on a different case
each night. The majority rule still fails a broken case, which fails every
trial.

Under `--without-skill` the runner never retries, and it runs one trial per
case whatever `--trials` or the case says. The obsolescence canary asks
whether the bare model passes, and its best attempt does not count. With the
skills absent nearly every case fails, so retries or extra trials would
multiply a mostly failing run by their count.

The runner reports a case that passes only on a retry, or with any failed
trial, as `flaky` (in the JSON report, and listed in the markdown summary).
A flaky case is not a build failure. It marks an assertion or prompt that is
sensitive to nondeterminism, which should be tightened rather than left to
the retry budget.

The summary also lists, for every case with a failed trial, which checks,
asserts, trigger expectation or outcome (`timeout`, `max_turns`, ...) failed
and in how many of its trials, counted across every attempt. In the JSON
report a case's `trials` holds its final attempt and `earlier_attempts` the
trials of each failed attempt before it, oldest first.

Infra errors are not verdicts. A claude invocation that itself fails (no
events, an error result, or a nonzero exit with no result event, which is how
rate limits and auth failures look) gets two retries with backoff (15s,
45s). After that, the runner records the trial as failed with
`reason: "infra_error"`, and `infra_error_detail` holds the last result
event's `subtype`, `errors` and `result` text plus the stderr tail. An
`error_max_turns` result is not an infra error. The model ran out of turns on
the task, so the runner does not retry it, still runs its checks and
asserts, and fails the trial with `reason: "max_turns"`. Every other error
result subtype (for example `error_during_execution`) counts as infra. Each
infra retry starts from a freshly seeded workspace, so the runner never
grades edits a failed attempt made before dying as the retry's starting
state. Under `--without-skill` there is no backoff either. The runner makes
one attempt and then records the result. CI jobs that share the one
CLAUDE_CODE_OAUTH_TOKEN must also run one at a time, or they exhaust its
rate limit mid-run.
