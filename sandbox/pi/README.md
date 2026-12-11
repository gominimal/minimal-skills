# Pi integration

Wiring for the Pi coding agent (`@earendil-works/pi-coding-agent`). The facts below were checked against upstream tag `v1.8.0` of `earendil-works/pi` (package version 1.8.0, commit `867444aa64f64a5dd69efe74a620530fa5fd37ea`). Paths in the references are relative to `packages/coding-agent/` in that tag.

## Files

- `extension.ts`: a Pi extension. It does two things, and only when `/usr/bin/min` is executable:
  - At the start of each run it adds the text of `primer.md` to the system prompt as a section named `minimal_sandbox`.
  - When a `bash` tool result contains `command not found`, `fish: unknown command` or `cannot run interactive tasks` (case-insensitive), it appends the text of `denial.md` as an extra text block on that result.

  It never copies tool output into the text it injects. A missing or empty text file is skipped without an error. It imports only Node built-ins plus a type-only import from Pi, which is erased at load time.
- `../primer.md`, `../denial.md`: the shared text, single-sourced in `sandbox/`. The extension reads them from its own directory.
- `../../skills/minimal-sandbox/`: the Agent Skill, installed unchanged.

## Install paths

| Source | Installed path |
| --- | --- |
| `sandbox/pi/extension.ts` | `/usr/share/pi/minimal/extension.ts` |
| `sandbox/primer.md` | `/usr/share/pi/minimal/primer.md` |
| `sandbox/denial.md` | `/usr/share/pi/minimal/denial.md` |
| `skills/minimal-sandbox/` | `/usr/share/pi/minimal/skills/minimal-sandbox/` |

The text files must sit in the same directory as `extension.ts`.

## Wrapper flags

Pi has no system-wide configuration path. The config directory defaults to `~/.pi/agent`. Only `PI_CODING_AGENT_DIR` or `--agent-dir` moves it (`docs/environment-variables.md:81`). The package therefore installs a wrapper. When `/usr/share/pi/minimal` exists, the wrapper runs `pi` with exactly:

```
-e /usr/share/pi/minimal/extension.ts --skill /usr/share/pi/minimal/skills/minimal-sandbox
```

followed by the user's own arguments. The long form `--extension` is equivalent to `-e`. Both flags may be repeated, so they combine with the user's own `-e` and `--skill` flags.

## Upstream facts

- An extension is a default-exported function that receives `ExtensionAPI`. It may be sync or async (`docs/extensions.md:188-213`). The loader imports the module with jiti and ignores a module whose default export is not a function (`src/core/extensions/loader.ts:611-620`).
- TypeScript loads without compilation, through jiti (`docs/extensions.md:211`). `-e` accepts a file or a directory and is repeatable (`docs/cli.md:198-199`; `src/cli/args.ts:230-232`, which pushes each value onto a list).
- The skill flag is `--skill <path>`. It takes a file or directory and is repeatable (`docs/cli.md:204-205`; `src/cli/args.ts:237-239`). A skill directory contains `SKILL.md` (`docs/skills.md:11-15`).
- `before_agent_start` runs once per run, before the agent loop (`docs/extensions.md:318,615-660`). The event carries `systemPromptOptions`. Its `sections` is a mutable map of custom prompt sections keyed by tag name (`docs/extensions.md:636`; `src/core/extensions/types.ts:962-968`). Pi renders each as `<name>` ... `</name>` (`src/core/system-prompt.ts:187-190`). Names must match `/^[a-z][a-z0-9_-]*$/` (`src/core/system-prompt.ts:58,145`).
- The docs recommend editing `sections` over returning `systemPrompt`. Pi diffs sections and patches only what changed. A returned `systemPrompt` replaces the whole prompt and misses the cache (`docs/extensions.md:657`).
  - `examples/extensions/prompt-customizer.ts:44` sets `event.systemPromptOptions.sections.<name>` the same way.
  - Pi rebuilds the options from the base options on every run (`src/core/extensions/runner.ts:1440-1445`; `src/core/system-prompt.ts:63-76`). The extension therefore sets the section on each run rather than once.
- `tool_result` fires after execution and can modify the result (`docs/extensions.md:1040-1048`).
  - The event has `toolName`, `toolCallId`, `input`, `content` (text and image blocks), `structuredContent`, `isError` and `usage` (`src/core/extensions/types.ts:1297-1318`).
  - A handler returns a partial patch with any of `content`, `details`, `structuredContent`, `isError`, `usage`. Pi keeps omitted fields (`docs/extensions.md:1049-1052`; `src/core/extensions/types.ts:1513-1519`; `src/core/extensions/runner.ts:1203-1260`).
  - Replacing `content` without returning `structuredContent` drops the structured content (`docs/extensions.md:1052`; `src/core/extensions/runner.ts:1220-1224`). The extension therefore passes the existing value back unchanged.
- The built-in bash tool is named `bash` (`src/core/extensions/types.ts:1315-1317`). A non-zero exit returns `isError: true` with the output and `Command exited with code N` in the text content (`src/core/tools/bash.ts:454-461`). So `command not found` output reaches `tool_result` as text.
- Pi logs a handler error and the agent continues (`docs/extensions.md:3279`; `src/core/extensions/runner.ts:1235-1246`).
- Upstream's own example locates files beside the extension with `dirname(fileURLToPath(import.meta.url))` (`examples/extensions/doom-overlay/wad-finder.ts:7`).

## Not supported or not verified

- Pi has no system config path, so there is no config file to install. The behavior depends on the wrapper passing the flags above. A plain `pi` that bypasses the wrapper gets neither the extension nor the skill.
- The extension matches only the built-in `bash` tool. On Windows Pi names the shell tool `powershell` (`src/core/extensions/types.ts:1320-1323`). This integration targets Linux sandboxes and ignores it.
- The extension adds the primer as a prompt section. If another extension or `forceSystemPrompt` replaces the complete prompt, the section is not part of the replacement (`docs/extensions.md:657`).
- The extension attaches the denial text only to a failed result (`isError: true`). A successful command that prints `command not found` gets nothing. The text arrives in the same turn. Unlike the Claude Code hook, Pi has no separate failure event. Pi reports a failed bash command through `tool_result` with `isError: true`, and the extension uses that event.
- Pi's `!` and `!!` user shell commands go through `user_bash`, not `tool_result` (`docs/extensions.md:1078-1085`). The extension therefore does not add the denial text for them.
- Extensions run with the user's full permissions (`docs/extensions.md:7`). This one reads two files and writes nothing.

## Checks

`evals/test_sandbox_assets.py` runs `extension.ts` under `node --experimental-strip-types` against a stub of the Pi API (the `test_pi_*` functions). Those tests cover the injected text, silence without `min`, silence when a text file is missing, and non-bash and unrelated results. They do not load the extension inside a real Pi process.
