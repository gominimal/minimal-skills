# Annotated minimal.toml: Rust project

A trimmed config adapted from the one Minimal builds itself with, shown to
illustrate how the sections compose. The schema is authoritative for every
key and type: https://minimal.dev/docs/reference/minimal-dot-toml

```toml
[upstream]                       # Pinned source of packages and stacks.
repo = "https://github.com/gominimal/pkgs"
branch = "main"
locked_commit = "d299744531767b2edeb5b0ead2178dadc40bbeed"  # Full hash; only an explicit update rewrites it.

[stack]
use = "rust"                     # Every task gets the stack's packages.
runtime_packages = ["socat"]     # Extra deps beyond what the stack ships.

[defaults]
state_key = "dev"                # Every box with this key, sessions included, shares one /state.

[defaults.session]
packages = ["just", "protobuf"]  # Tools every contributor's session gets.

[sessions.default]
exec = "bash --noprofile -l"     # Runs on the session's terminal in place of the login shell.

[tasks.test]
exec = "cargo test --verbose"
inherit_cwd = true               # Run where invoked, not at the repo root.

[tasks.ci]
inherit_cwd = true
bash = """
set -e
cargo test --verbose
cargo fmt -- --check
cargo clippy --all-targets -- -D warnings
"""

# Built with: mip materialize bash-img -o ./bash.tar
[outputs.bash-img]
type = "oci-image"
packages = ["bash", "coreutils", "tar"]
cmd = ["/usr/bin/bash", "-l"]
```

Notes:

- `locked_commit` makes the supply chain reproducible; never delete it, and
  never refresh it unless the user explicitly asks.
- The interactive shell is a session entry. A task cannot set
  `interactive = true`; the file fails to load. `min session start` starts
  `[sessions.default]`, and `min task run test` runs the test task in a box
  of its own.
- `inherit_cwd` matters for cargo tasks in workspaces: without it the task
  always runs at the repo root.
- Validate after editing and fix everything the check reports.
