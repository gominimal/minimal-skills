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
[ -x "${MINIMAL_SANDBOX_MIN_PATH:-/usr/bin/min}" ] || exit 0

payload=$(cat)

# Echo back the event that fired. Claude Code ignores a mismatched
# hookEventName. grep works without a JSON parser.
if grep -q '"hook_event_name"[[:space:]]*:[[:space:]]*"PostToolUseFailure"' <<< "$payload"; then
  event=PostToolUseFailure
else
  event=PostToolUse
fi

# bash and zsh print "command not found". fish prints "fish: Unknown command".
# The pi extension and the opencode plugin carry the same pattern.
signature='command not found|fish: unknown command|cannot run interactive tasks'

# Match the failure text only, not `tool_input.command`, so a command such as
# `grep "command not found" build.log` does not trigger the hook.
# PostToolUseFailure puts the text in `.error`. PostToolUse puts it in
# `.tool_response`, whose shape for Bash is undocumented, so take every string.
if command -v jq > /dev/null 2>&1; then
  failure=$(jq -r '[(.error // empty)] + [(.tool_response // empty) | .. | strings] | join("\n")' <<< "$payload")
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
fi

if ! grep -qiE "$signature" <<< "$failure"; then
  exit 0
fi

text_file="$(dirname "${BASH_SOURCE[0]}")/denial.md"
# A missing text file is a packaging error. Report it on stderr and exit 0,
# so the hook does not fail the session.
if [ ! -r "$text_file" ]; then
  echo "minimal sandbox hook: cannot read $text_file" >&2
  exit 0
fi
context=$(< "$text_file")

context="${context//\\/\\\\}"
context="${context//\"/\\\"}"
context="${context//$'\n'/\\n}"
context="${context//$'\t'/\\t}"
context="${context//$'\r'/\\r}"

printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$event" "$context"
