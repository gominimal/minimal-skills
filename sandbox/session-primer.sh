#!/bin/bash
# This SessionStart hook tells the agent that it is inside a Minimal sandbox
# and names the helper's own output as the source for its commands. It names
# no verb and no verb flag, because those change between daemon releases. It
# names no web page, because a sandbox may have no route to the internet.
set -euo pipefail

# Stay silent outside a Minimal sandbox, where the shim is not installed.
[ -x "${MINIMAL_SANDBOX_MIN_PATH:-/usr/bin/min}" ] || exit 0

text_file="$(dirname "${BASH_SOURCE[0]}")/primer.md"
[ -r "$text_file" ] || exit 0
context=$(< "$text_file")

# Escape for a JSON string: backslashes, then quotes, then newlines.
context="${context//\\/\\\\}"
context="${context//\"/\\\"}"
context="${context//$'\n'/\\n}"

printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$context"
