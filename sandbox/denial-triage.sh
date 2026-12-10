#!/bin/bash
# This Bash tool hook points the agent at the recovery route when a command
# inside a Minimal sandbox fails with a missing tool or a host-only operation.
# hooks.json registers it on PostToolUse and PostToolUseFailure, because a
# non-zero exit can arrive on either. It names no `min` subcommand, because
# the helper's verbs change between daemon releases. The hook injects fixed
# text and never copies the payload, so a command's output cannot reach the
# model through this hook.
set -euo pipefail

# Stay silent outside a Minimal sandbox, where the shim is not installed.
[ -x /usr/bin/min ] || exit 0

payload=$(cat)

# Echo back the event that fired. Claude Code ignores a mismatched
# hookEventName. grep works without a JSON parser.
if grep -q '"hook_event_name"[[:space:]]*:[[:space:]]*"PostToolUseFailure"' <<< "$payload"; then
  event=PostToolUseFailure
else
  event=PostToolUse
fi

# Match the failure text only, not `tool_input.command`, so a command such as
# `grep "command not found" build.log` does not trigger the hook.
# PostToolUseFailure puts the text in `.error`. PostToolUse puts it in
# `.tool_response`, whose shape for Bash is undocumented, so take every string.
if command -v jq > /dev/null 2>&1; then
  failure=$(jq -r '[(.error // empty)] + [(.tool_response // empty) | .. | strings] | join("\n")' <<< "$payload")
  signature='command not found|cannot run interactive tasks'
else
  # `base` does not ship jq. Without it, sed removes the flat Bash
  # `tool_input` object ({command, description}) and the hook scans the rest.
  # Quotes inside the object arrive escaped as \", so [^{}]* spans the value.
  failure=$(sed -E 's/"tool_input"[[:space:]]*:[[:space:]]*\{[^{}]*\}//g' <<< "$payload")
  # A command with a literal brace, such as awk '{print}', defeats the strip.
  # The hook then cannot tell the command text from the result, so it stays
  # silent.
  case $failure in
    *'"tool_input"'*) exit 0 ;;
  esac
  signature='command not found|cannot run interactive tasks'
fi

if ! grep -qiE "$signature" <<< "$failure"; then
  exit 0
fi

read -r -d '' context << 'EOF' || true
[Minimal sandbox] That failure usually means a missing tool or a host-only
operation. This environment is a Minimal sandbox: the host filesystem is not
mounted, there is no sudo, and host package managers (apt, apk, dnf, brew)
do not exist. Do not retry the same command, and do not fall back to a
system-wide pip or npm install.

- Missing tool: install it with the `min` helper on PATH. Run `min` with no
  arguments for this sandbox's command list. Put `--help` straight after
  the command you pick, before any name, for the flags that decide whether
  `min` records the dependency or only installs it. This needs no internet.
- Host-only operation (session lifecycle, project scaffolding, diagnostics,
  `mip`, or a task declared interactive): it cannot run from in here. Ask the
  user to run it on the host.

Do not run a `min` command from memory. Its subcommands change between
daemon releases. The minimal-sandbox skill covers the rest.
EOF

context="${context//\\/\\\\}"
context="${context//\"/\\\"}"
context="${context//$'\n'/\\n}"

printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$event" "$context"
