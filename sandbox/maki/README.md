# sandbox/maki/

Integration notes for [Maki](https://github.com/tontinton/maki) in the
in-sandbox package. This directory holds no executable asset. Maki at v0.7.4
has no system config path and no session-start hook. It also has no flag or
environment variable that loads a plugin or a skill from a path outside the
user's home or the project. The only supported channel is the system prompt
flag, so the whole integration is a wrapper contract.

Facts below were checked against tontinton/maki tag `v0.7.4` (commit
`56df5dbb76eda44e389b6cc9c199cbd66830697f`). Paths are relative to that tree.

## Files

- `README.md`: this contract. Nothing else is installed from this directory.

This directory ships no Lua plugin. See [Plugin loading](#plugin-loading).

## Install paths in the package

| Source | Installed at |
|--------|--------------|
| `sandbox/primer.md` | `/usr/share/maki/minimal/primer.md` |
| `sandbox/denial.md` | not installed for Maki. No mechanism can deliver it. |
| `skills/minimal-sandbox/` | not installed for Maki. See [Skills](#skills). |

## Wrapper contract

The `maki` the package puts on `PATH` is a bash script. It runs the real
binary by absolute path, so it never invokes itself. The package chooses that
path, and `/usr/libexec/maki/maki` below stands for it. The wrapper runs the
command below when all of these hold:

- `/usr/share/maki/minimal/primer.md` is readable.
- `/usr/bin/min` is executable.
- The caller did not pass `--append-system-prompt` themselves.
- The invocation is not one of the rejecting subcommands listed under
  [Upstream facts](#upstream-facts).

```bash
exec /usr/libexec/maki/maki --append-system-prompt "$(< /usr/share/maki/minimal/primer.md)" "$@"
```

The flag goes before any subcommand. `$(< file)` strips trailing newlines.
Maki appends the text after a `\n` join, so this is harmless.

When the file is missing or `/usr/bin/min` is not executable, the wrapper
passes the arguments through unchanged.

If the caller already passed `--append-system-prompt`, the wrapper must not add
a second one. Clap takes a single value for the option, so a repeat is either
rejected or overrides one of the two texts. Concatenating the two values is
the wrapper's choice. This contract does not specify it.

The wrapper passes the flag again on every `-c` / `-r` resume. The docs
(`site/docs/content/cli/_index.md:70`) say other text, or none, rebuilds the
prompt and restarts the cache.

## Upstream facts

Flag spelling and type:

- `--append-system-prompt` takes one text value, not a file path.
  `src/cli.rs:186-187`: `#[arg(long)] pub append_system_prompt: Option<String>`.
  Docs: `site/docs/content/cli/_index.md:66`, ``| `--append-system-prompt <TEXT>` | Add text to the end of the main agent's system prompt.``
- There is no file-path variant in v0.7.4. `--system-prompt <TEXT>` replaces
  the whole prompt (`src/cli.rs:183`). The wrapper must not use it, because it
  drops project instructions (`cli/_index.md:65`).

Where it applies:

- The flag applies to the interactive TUI, `--print`, SDK
  (`--print --input-format stream-json`) and `maki acp`. `src/cli.rs:19-25`
  defines `HOST_PROMPT_PATHS` as Tui, Print, Sdk, Acp, SystemPromptPreview.
  The docs matrix is at `cli/_index.md:32`,
  `| --system-prompt, --append-system-prompt | yes | yes | yes |`.
- A top-level positional is the initial prompt. `run_path`
  (`src/cli.rs:311-323`) returns Tui, Print or Sdk whenever no subcommand is
  given. So `maki "fix the bug"` and `maki -p "..."` accept the flag.
- Every subcommand other than `acp` rejects the flag, with one exception the
  wrapper does not use.
  - `maki prompt` or `maki prompt system` without `--tools` is a preview path
    (`src/cli.rs:313-319`).
  - `maki prompt research`, `maki prompt general` and `maki prompt --tools` are
    rejected (`src/cli.rs:718-719`, cases `subagent_prompt_append` and
    `tools_prompt_replace`).
  - The wrapper treats `prompt` as a rejecting subcommand and does not add the
    flag. That loses nothing, because `prompt` is a preview and not a run.
  - Rejecting names: `auth`, `models`, `session`, `index`, `mcp`, `update`,
    `rollback`, `prompt`, `migrate`, `trust` and `help`.
  - Passing the flag to one makes Maki exit with an error (`src/cli.rs:717`,
    case `models_append`).
- The wrapper finds the subcommand the way clap does. It scans the arguments in
  order, skips each option that takes a value together with that value, and
  takes the first remaining non-flag argument. If that argument is a rejecting
  name, the wrapper passes the arguments through unchanged. Otherwise the
  wrapper adds the flag, including when the argument is absent, is `acp`, or
  is an initial prompt. Options that take a value:
  `-m`/`--model`, `-r`/`-s`/`--resume`/`--session`, `--image`,
  `--output-format`, `--input-format`, `--session-id`, `--max-turns`,
  `--max-budget-usd`, `--system-prompt`, `--append-system-prompt`,
  `--permission-mode`, `--allowed-tools`, `--disallowed-tools`,
  `--background-timeout`, and the hidden `--permission-prompt-tool`,
  `--fallback-model`, `--settings`, `--setting-sources`, `--add-dir`,
  `--mcp-config`, `--tools`, `--betas`, `--max-thinking-tokens`, `--effort`,
  `--json-schema`, `--thinking` and `--thinking-display`. A value joined with
  `=` is one argument and needs no skipping.
- Subagents do not receive it. `maki-agent/src/agent/frame.rs:104`: "Subagents
  never see it." Docs `cli/_index.md:66`: "Subagents do not get it, so put text
  they need in `AGENTS.local.md`." The package cannot write that file
  without touching the project or `$HOME`, so subagents get no primer. This
  is a gap.

Handling of the text:

- Empty text counts as unset (`frame.rs:112-113`).
- Maki appends the text after `\n` to the rendered system prompt
  (`frame.rs:147-149`).
- Maki enforces no length limit in its source at this tag (searched
  `src/cli.rs` and `frame.rs`). The practical limit is the operating system's
  per-argument cap. `primer.md` is about 1.5 kB.

## Skills

Maki reads Agent Skills (`SKILL.md`), but only from fixed locations
(`site/docs/content/skills/_index.md:16-23`):

1. `~/.config/maki/skills/`
2. `~/.claude/skills/`, `~/.config/opencode/skills/`, `~/.agents/skills/`
3. walking up from the cwd to the `.git` root: `.maki/skills/`,
   `.claude/skills/`, `.opencode/skills/`, `.agents/skills/`

No flag or environment variable sets the search path, and every location is
under `$HOME` or the project. The package must not write there, so
`skills/minimal-sandbox/` is not installed for Maki. This is a gap.

## Plugin loading

A Lua plugin cannot be loaded from a flag or environment variable at v0.7.4,
so `minimal-sandbox.lua` is deliberately not written.

- Maki runs only `init.lua` in `~/.config/maki/` (global) and `<project>/.maki/`
  (`site/docs/content/plugins/_index.md:18-24`: "init.lua  the only file maki
  runs").
- `maki-storage/src/paths.rs:225-229` resolves the config dir with
  `etcetera::choose_base_strategy()` and `config_dir().join("maki")`. No
  Maki-specific variable overrides it. Redirecting through the base strategy
  (for example an XDG variable) would also hide the user's own config. The
  base strategy's behavior lives in the third-party `etcetera` crate, which
  was not read.
- The only plugin-related flag is `--no-plugins` (`src/cli.rs:137`, field
  `no_plugins`). It disables plugins.
- No `/etc` or `/usr/share` search path exists in `maki-lua/src` or
  `maki-config/src`.

For reference, a plugin would use the `tool.bash.output` slot
(`site/docs/content/hooks/_index.md`, table of tool slots). That slot passes
`{ text, is_error }`. But the plugin would have to live in `~/.config/maki/`,
which the package may not write.

## What Maki does not support

- Maki has no installable hook for denial recovery text after a failed shell
  call.
- Maki gives subagents no session-start primer.
- Maki has no settable skills path, so it cannot load the `minimal-sandbox`
  skill.
- Maki has no system-wide config path.
