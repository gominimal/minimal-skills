# sandbox/

This directory holds the hook assets for the *in-sandbox* build of this
plugin. The `claude-code-minimal-plugin` package in `gominimal/pkgs` uses
them. That package fetches a tagged snapshot of this repo and assembles a
plugin from `.claude-plugin/plugin.json`, `skills/minimal-sandbox/`, and this
directory. It copies this directory to `hooks/` and marks the scripts
executable.

This directory is not named `hooks/` at the plugin root, because a
marketplace install of this repo on a developer's host must ship skills only
and never these hooks. Both scripts also check that `/usr/bin/min` exists,
so they do nothing outside a Minimal sandbox.

- `session-primer.sh`: the SessionStart hook. It prints the text of
  `primer.md` as JSON `additionalContext`. That text is a short orientation
  note that tells the agent it is sandboxed, that it should use the
  in-sandbox `min` helper, and that host commands do not exist. It names no
  verb and no verb flag. It points at bare `min` and the helper's `--help`
  output instead. It names no web page, because a sandbox may have no route
  to the internet. Keep it short. Detail belongs in the minimal-sandbox
  skill.
- `denial-triage.sh`: the Bash hook for two high-confidence failure
  signatures, a missing command (the bash, zsh and fish wordings) and the
  interactive-task refusal. It
  prints the text of `denial.md`, the corrective `min` guidance from the
  same local sources, as JSON `additionalContext` when the failure happens.
  `hooks.json` registers it on both PostToolUse and PostToolUseFailure,
  because it is not certain which event a non-zero exit arrives on. The
  script reads the event name from the payload and takes the failure text
  from `.error` or `.tool_response` to match.
- `primer.md`, `denial.md`: the primer and the denial text, the plain text
  the two scripts emit, with no front matter. Each script reads the file
  beside itself. Both files must therefore be installed in the same directory
  as the scripts. A script reports on stderr and exits 0 if its text file is
  missing. Every agent integration emits these same words.
- `hooks.json`: the hook wiring, with `${CLAUDE_PLUGIN_ROOT}/hooks/` paths
  matching the assembled layout.

`MINIMAL_SANDBOX_MIN_PATH` overrides the path the scripts check for the `min`
helper. The default is `/usr/bin/min`. The variable exists for tests, so they
can run the scripts without the helper installed.

## Other agents

Each subdirectory holds the wiring for one other agent. Its README gives the
install path of every file, the settings the package must apply, and the
upstream version the facts were checked against.

- `codex/`: a `hooks.json` for `/etc/codex`. It runs the two shared scripts
  unchanged.
- `opencode/`: a plugin that adds the primer to the system prompt and the
  denial text to a failed shell result.
- `pi/`: an extension that does the same for Pi, loaded by a wrapper flag.
- `maki/`: the wrapper contract for passing the primer as a system prompt.
  Maki has no hook for the denial text.
