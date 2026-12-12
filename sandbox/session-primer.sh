#!/bin/bash
# This SessionStart hook tells the agent that it is inside a Minimal sandbox
# and names the helper's own output as the source for its commands. It names
# no verb and no verb flag, because those change between daemon releases. It
# names no web page, because a sandbox may have no route to the internet.
set -euo pipefail

# Stay silent outside a Minimal sandbox, where the shim is not installed.
[ -x "${MINIMAL_SANDBOX_MIN_PATH:-/usr/bin/min}" ] || exit 0

text_file="$(dirname "${BASH_SOURCE[0]}")/primer.md"
# A missing text file is a packaging error. Report it on stderr and exit 0,
# so the hook does not fail the session.
if [ ! -r "$text_file" ]; then
  echo "minimal sandbox hook: cannot read $text_file" >&2
  exit 0
fi
context=$(< "$text_file")

# Escape for a JSON string: backslashes, then quotes, then newlines, tabs
# and carriage returns.
context="${context//\\/\\\\}"
context="${context//\"/\\\"}"
context="${context//$'\n'/\\n}"
context="${context//$'\t'/\\t}"
context="${context//$'\r'/\\r}"

printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$context"
