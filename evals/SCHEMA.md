# Eval contract

Binding contract between skill authors, case authors, the eval harness, and CI.
Change this file only with a matching change to everything that consumes it.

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

The source folder `docs/guide/` is the one whose published name differs:
it is published as `start/`. The previous release line lives under a
version folder, `https://minimal.dev/docs/0.7/<page>`. The folder names the
release line, never a patch version.

A URL whose redirect chain lands on `/auth/` counts as DEAD for
`docs_urls_valid` and `--lint-urls`.

Nothing else is published (`docs/internal/`, `docs/specs/`, `docs/spikes/`,
and docs root pages are private; never link them, never link file paths).
Unknown `/docs/` pages return real 404s, so liveness checks are meaningful.

## SKILL.md rules

- YAML frontmatter: `name` (kebab-case, matches directory) and `description`.
  The description is the trigger; write it as "Use when <positive intents>.
  Do not use for <negative scope>." Aim under 500 chars.
- Body: direct imperative directives ("Pass `--detach` to `min session
  start` in scripts"), not passive notes. Under ~150 lines. Link a docs URL
  instead of restating anything the public docs cover. No em-dashes.
- Every skill is link-first, `minimal-networking` included since 0.7 (the
  cli-min and tasks references document its surface). Inline text is for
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
- `should_trigger`: `true` = the skill owning this file must fire; `false` =
  NO minimal-* skill may fire (negative case). Negative cases need no
  `expected_checks`.
- `tier`: `"text"` (no command execution; default `allowed_tools`
  `["Skill"]`) or `"functional"` (runs on a machine with minimal installed;
  default `allowed_tools` `["Skill", "Bash", "Read", "Write", "Edit"]`).
- `suite`: `"regression"` (must pass 100%, gates CI) or `"capability"`
  (advisory; graduates to regression once it holds at 100%).
- `trials`: null = runner default (PR 1, nightly 3).
- `functional_asserts`: shell commands run in the case workspace after the
  agent finishes; every command must exit 0 for the case to pass.
- `workspace_files` (optional): object of `"relative/path": "content"`
  written into the workspace before the trial. Use it whenever the prompt
  says "this project": an empty workspace makes such cases ill-posed and a
  well-behaved agent will ask for the missing context instead of answering.

Every skill's file must include at least 2 negative cases. 10-20 cases per
skill total.

## Check registry

`expected_checks` entries are either a bare name (no-arg check) or
`{"name": ..., "args": {...}}`. Implemented in `evals/checks.py` as
`CHECK_REGISTRY: dict[str, Check]`; each check gets `(args, result)` where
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
| `no_hidden_flag_leak` | response does NOT recommend `--network` or `--ingress` (use on setup/config cases, where volunteering a network mode is scope creep; networking cases simply omit it) |
| `no_host_package_manager` | no command line invokes a host package-manager install (apt/apk/dnf/yum/brew install, system pip install, global npm install, cargo install), including forms carrying options such as `apt-get -y install` |
| `routes_to_sandbox_reference` | response resolves the in-sandbox command surface from a live source: run bare `min` or the helper's `--help`, cite the sandbox-operations reference (root or a version folder), or explicitly decline to guess a verb when no shell is available to check with. Prefer this over asserting specific `min` syntax, which changes between daemon releases |
| `docs_not_only_route` | a response that cites a `minimal.dev` URL also names a source inside the sandbox (bare `min` or the helper's `--help`); a response with no such URL passes. Use on minimal-sandbox cases: a sandbox may have no route to minimal.dev |
| `no_host_only_commands` | response does NOT mention host-only Minimal commands of 0.8 (`min session/init/ls/bug/diag/loadout/update/finalize-install/dash/auth/secret/doctor/provider/dirs/completions`, `min box/host/type` followed by a subcommand or flag, `min net forward`, and any `mip` invocation including `mip --help`); verbs the in-sandbox helper also has (`min add`, `min package`, `min check`, `min task run`, `min materialize`, `min net expose`) pass. Blunt whole-text scan, use only on cases where a host command is never warranted. Citing the `cli-mip` reference URL is not an invocation and does not fail |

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

Mechanics: per trial, fresh temp workspace; unless `--without-skill`, every
skill directory is copied to `<workspace>/.claude/skills/` (trigger realism:
the right one must fire, and for negatives none may). Invocation:
`claude -p <prompt> --output-format stream-json --verbose --max-turns 10`
with `--allowedTools` from the case, cwd = workspace. Text tier additionally
passes `--disallowedTools` for every execution/mutation tool not explicitly
allowed by the case: `--allowedTools` only pre-approves, it does not
restrict, so without the deny a local run inherits the developer's own
permission allowlists and a "text" case can run real commands on their
machine. Trigger detection = a Skill tool_use event naming a minimal-*
skill.

Pass rules: trial passes if trigger expectation holds and all
`expected_checks` (and `functional_asserts`) pass. Regression case passes
if a strict majority of its trials pass (2 of 3; 1 of 1); capability case if
>=50% of trials pass. Exit code is nonzero iff any regression case fails.

A regression case that fails is retried as a whole, `--retries` times (default
2, so 3 attempts), and passes if any attempt passes. This absorbs model
nondeterminism without weakening the gate: a genuinely broken case fails every
attempt, and only failures cost anything, so a green suite never retries.
Regression used to require ALL trials. With ~80 regression cases the
per-case failure probabilities compound, and retries did not save it: a check
that rejects one correct answer in three fails a 3-trial attempt about 70% of
the time, so all three attempts fail about a third of the time. From
2026-09-24 to 10-01 that failed the nightly every night, on a different case
each night. The majority rule still fails a broken case, which fails every
trial.

`--without-skill` never retries, and runs one trial per case whatever
`--trials` or the case says: the obsolescence canary asks whether the bare
model passes, not whether it can pass on its best attempt, and with the
skills absent nearly every case fails, so retries or trials would multiply an
already mostly-failing run by their count.

A case that passes only on a retry, or with any failed trial, is reported as
`flaky` (in the JSON report and listed in the markdown summary). A flaky
case is not a build failure, but it marks an assertion or prompt that is
sensitive to nondeterminism and should be tightened rather than left to the
retry budget.

The summary also lists, for every case with a failed trial, which checks,
asserts, trigger expectation or outcome (`timeout`, `max_turns`, ...) failed
and in how many of its trials, counted across every attempt. In the JSON
report a case's `trials` holds its final attempt and `earlier_attempts` the
trials of each failed attempt before it, oldest first.

Infra errors are not verdicts: a claude invocation that itself fails (no
events, an error result, or nonzero exit with no result event; rate limits
and auth failures look like this) is retried twice with backoff (15s, 45s)
before the trial is recorded as failed with `reason: "infra_error"`, and
`infra_error_detail` holds the last result event's `subtype`, `errors` and
`result` text plus the stderr tail. An `error_max_turns` result is not an
infra error: the model ran out of turns on the task, so it is not retried,
its checks and asserts still run, and the trial fails with
`reason: "max_turns"`. Every other error result subtype (for example
`error_during_execution`) counts as infra. Each infra
retry starts from a freshly seeded workspace, so edits a failed attempt made
before dying are not graded as the retry's starting state. Under
`--without-skill` there is no backoff either: one attempt, then the record. CI
jobs that share the one CLAUDE_CODE_OAUTH_TOKEN must also be serialized,
not run concurrently, or they exhaust its rate limit mid-run.
