# sandbox/codex/

Codex CLI wiring for the in-sandbox build. Facts below were checked against
`openai/codex` tag `rust-v0.174.0` (commit `2d42293d1d32079068f1e4ed8aa70fdbf146ec01`).
Paths in the source column are relative to the repo root.

## Files

- `hooks.json`: wires `SessionStart` to the shared primer script and
  `PostToolUse` (matcher `Bash`) to the shared denial script.
  There is no Codex-specific script. Codex's stdin payload and expected
  stdout match what the shared scripts read and print, so the package
  installs `../session-primer.sh` and `../denial-triage.sh` unchanged.

## Install layout

| Source in this repo | Install path | Mode |
| --- | --- | --- |
| `sandbox/session-primer.sh` | `/usr/share/codex/minimal/session-primer.sh` | 0755 |
| `sandbox/denial-triage.sh` | `/usr/share/codex/minimal/denial-triage.sh` | 0755 |
| `sandbox/primer.md` | `/usr/share/codex/minimal/primer.md` | 0644 |
| `sandbox/denial.md` | `/usr/share/codex/minimal/denial.md` | 0644 |
| `sandbox/codex/hooks.json` | `/etc/codex/hooks.json` | 0644 |
| `skills/minimal-sandbox/` | `/etc/codex/skills/minimal-sandbox/` | unchanged |

The text files must sit beside the scripts, because each script reads
`primer.md` or `denial.md` from its own directory. `hooks.json` holds absolute
paths only. Codex runs the scripts through `$SHELL -c`, so they need the
execute bit.

## Package settings

The package needs no wrapper flag and no `config.toml` key.

- `hooks` is a stable feature that defaults to on (`codex-rs/features/src/lib.rs`
  lines 1659-1663). Do not set `features.hooks = false`.
- `/etc/codex/config.toml` need not exist. Codex creates the system layer with
  an empty table when the file is absent (`codex-rs/config/src/loader/mod.rs`
  lines 285-300 and 658-660). Codex reads `/etc/codex/hooks.json` from that
  layer's folder.
- System-layer hooks count as managed. They are always enabled and need no
  trust approval (`codex-rs/hooks/src/engine/discovery.rs` lines 1101-1105 and
  1071-1097). The package therefore does not write trust hashes into any user
  config.

## Upstream facts

| Fact | Source |
| --- | --- |
| `/etc/codex/hooks.json` is read from the System layer's config folder. | `codex-rs/config/src/state.rs` 247-251; `codex-rs/hooks/src/engine/discovery.rs` 160-183, 393-410; `codex-rs/config/src/loader/mod.rs` 95 |
| Machine-wide skills are read from `/etc/codex/skills` (scope Admin). | `codex-rs/ext/skills/src/host_roots.rs` 173-178 |
| The file format is a top-level `hooks` object keyed by event name. Each event holds a list of matcher groups with `hooks` handlers of `type: "command"`. `timeout` is in seconds. Codex rejects unknown top-level keys. | `codex-rs/config/src/hook_config.rs` 13-20; `codex-rs/protocol/src/hooks.rs` 9-38, 152-178 |
| Event names are `SessionStart` and `PostToolUse`, among others. No `PostToolUseFailure` exists. | `codex-rs/protocol/src/hooks.rs` 9-38 |
| The shell tool's hook name is `Bash`. The matcher is exact-match for `[A-Za-z0-9_|]` patterns. | `codex-rs/core/src/tools/hook_names.rs` 54-57; `codex-rs/core/src/tools/handlers/unified_exec.rs` 144; `codex-rs/hooks/src/engine/matcher.rs` 12-30 |
| `PostToolUse` stdin carries `hook_event_name: "PostToolUse"`, `tool_name`, `tool_input` (`{"command": ...}` for shell) and `tool_response`. For shell, `tool_response` is a JSON string holding the command output. It is not an object and not the exit code. | `codex-rs/hooks/src/events/post_tool_use.rs` 124-148; `codex-rs/core/src/tools/context.rs` 520-541 |
| A non-zero shell exit still fires `PostToolUse`. Codex counts a shell call that ran as a success whatever its exit code, and it runs the hook for every success. | `codex-rs/core/src/tools/context.rs` 495-499; `codex-rs/core/src/tools/registry.rs` 1047-1067 |
| `PostToolUse` stdout is JSON with `hookSpecificOutput.additionalContext`. Codex deserializes `hookEventName` as an enum of known event names, and the schema fixes it to `PostToolUse`. | `codex-rs/hooks/src/schema.rs` 103-120, 229-240; `codex-rs/hooks/schema/generated/post-tool-use.command.output.schema.json` |
| `SessionStart` stdout may be plain text or JSON `hookSpecificOutput.additionalContext`. Either becomes model context. | `codex-rs/hooks/src/events/session_start.rs` 221-310; `codex-rs/hooks/src/engine/output_parser.rs` 93-100 |
| Codex spills hook `additionalContext` over about 2,500 tokens to a file and replaces it with a preview. A hook can override the limit with `additionalContextLimit`. | `codex-rs/hooks/src/output_spill.rs` 10-22; `codex-rs/protocol/src/hooks.rs` 168-177 |
| Codex runs hook commands through `$SHELL -c` and falls back to `/bin/sh`. | `codex-rs/hooks/src/engine/command_runner.rs` 542-548 |

The primer is about 1.5 kB, roughly 370 tokens, well under the limit.

## Not supported at this version

- No `PostToolUseFailure` event. The failure text arrives on `PostToolUse` in
  `tool_response`, so `hooks.json` registers only `PostToolUse`. The shared
  denial script treats any payload whose `hook_event_name` is not
  `PostToolUseFailure` as `PostToolUse`. It echoes that name, which is what
  Codex accepts.
- `PostToolUse` does not fire when the tool call itself errors, for example
  when the process cannot be spawned. It also does not fire for a command
  still running in the background (`process_id` set, so `tool_response` is
  absent). A missing tool that exits 127 in the shell is the case that works.
  Source: `codex-rs/core/src/tools/registry.rs` 1047-1067;
  `codex-rs/core/src/tools/context.rs` 530-532.
- The hook sees command output only, not the exit code. The shared script's
  signature match (`command not found`, the interactive-task refusal) is
  therefore the only trigger.
- Hook `timeout` is whole seconds.

## Checks run

`bash -n` on the shared scripts and a JSON parse of `hooks.json`, both through
`evals/test_sandbox_assets.py`. The codex tests there pipe a Codex-shaped
`PostToolUse` payload into the shared denial script. Nothing was run against a
real Codex binary.
