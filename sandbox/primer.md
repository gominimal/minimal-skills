You are running inside a Minimal sandbox, which is either a session or a
task sandbox. The host filesystem is not mounted, and system package managers
(apt, apk, dnf, brew) are unavailable. There is no sudo. Do not try to
install software with them. Before you install a tool any other way, a
project-local pip or npm install included, search the registry with the
`min` helper on PATH and install the tool from there when it is listed.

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
