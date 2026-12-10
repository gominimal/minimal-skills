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

- `session-primer.sh`: the SessionStart hook. It injects a short orientation
  note that tells the agent it is sandboxed, that it should use the
  in-sandbox `min` helper, and that host commands do not exist. It names no
  verb and no verb flag. It points at bare `min` and the helper's `--help`
  output instead. It names no web page, because a sandbox may have no route
  to the internet. Keep it short. Detail belongs in the minimal-sandbox
  skill.
- `denial-triage.sh`: the Bash hook for two high-confidence failure
  signatures, `command not found` and the interactive-task refusal. It
  injects the corrective `min` guidance when the failure happens, from the
  same local sources. `hooks.json` registers it on both PostToolUse and
  PostToolUseFailure, because it is not certain which event a non-zero exit
  arrives on. The script reads the event name from the payload and takes the
  failure text from `.error` or `.tool_response` to match.
- `hooks.json`: the hook wiring, with `${CLAUDE_PLUGIN_ROOT}/hooks/` paths
  matching the assembled layout.
