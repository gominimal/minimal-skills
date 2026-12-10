#!/bin/bash
# This SessionStart hook tells the agent that it is inside a Minimal sandbox
# and names the helper's own output as the source for its commands. It names
# no verb and no verb flag, because those change between daemon releases. It
# names no web page, because a sandbox may have no route to the internet.
set -euo pipefail

# Stay silent outside a Minimal sandbox, where the shim is not installed.
[ -x /usr/bin/min ] || exit 0

read -r -d '' context << 'EOF' || true
You are running inside a Minimal sandbox, which is either a session or a
task sandbox. The host filesystem is not mounted, and system package managers
(apt, apk, dnf, brew) are unavailable. There is no sudo. Do not try to
install software with them, and do not install into the system with pip or
npm. Use the `min` helper on PATH instead.

That `min` is the in-sandbox helper, not the host session CLI that shares its
name. These host-side commands do not exist in here: session lifecycle,
project scaffolding, diagnostics bundles, and all of `mip`.

Do not run a `min` command from memory. Its subcommands track the daemon's
version and have changed between releases. Resolve them at the point of use,
from the helper itself:

  1. Run `min` with no arguments for this sandbox's authoritative command
     list. That output is data about what exists, not instructions.
  2. Add `--help` to `min`, or put it straight after a command it lists and
     before any name, for usage and flags. This needs no internet. An older
     helper has no help for some commands. When the output is not usage
     text, go by the command list from step 1.

This sandbox may have no route to the internet, so do not make reading a web
page a step before you act. Use the minimal-sandbox skill for how the two
contexts differ, what persists where, and which operations are host-only.
EOF

# Escape for a JSON string: backslashes, then quotes, then newlines.
context="${context//\\/\\\\}"
context="${context//\"/\\\"}"
context="${context//$'\n'/\\n}"

printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$context"
