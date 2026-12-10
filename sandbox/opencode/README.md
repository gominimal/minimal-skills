# sandbox/opencode/

OpenCode wiring for the in-sandbox build, consumed by the OpenCode package in
`gominimal/pkgs`. Facts below were checked against `anomalyco/opencode` tag
`v2.4.6` (commit `9f37636147b5426080bb14cac524cca7ca71f116`). Paths in the
references are relative to that tag's tree.

## Files and install paths

| Repo file | Installed at | Purpose |
| --- | --- | --- |
| `plugins/minimal-sandbox.ts` | `/etc/opencode/plugins/minimal-sandbox.ts` | Adds the primer to the system prompt and appends the denial text to a failed shell call. |
| `../primer.md` | `/usr/share/opencode/minimal/primer.md` | Primer text, shared with every harness. |
| `../denial.md` | `/usr/share/opencode/minimal/denial.md` | Denial text, shared with every harness. |
| `../../skills/minimal-sandbox/` | `/etc/opencode/skills/minimal-sandbox/` | The Agent Skill, copied unchanged. |

`session-primer.sh`, `denial-triage.sh` and `hooks.json` are not used here.

## What the package must set

No wrapper flags, no environment variables and no config file. The package must
install `primer.md` and `denial.md` at the exact paths above, because the plugin
names them absolutely. This directory ships no `opencode.json`: the primer goes
in through the plugin so that it can be guarded.

The plugin reads two variables for tests only: `MINIMAL_SANDBOX_MIN_PATH`
(default `/usr/bin/min`) and `MINIMAL_SANDBOX_TEXT_DIR` (default
`/usr/share/opencode/minimal`).

## Behavior

- Primer: the plugin registers a `context` session hook that pushes the
  contents of `primer.md` onto `event.system` for each agent-loop request. The
  hook is registered only when `/usr/bin/min` is executable at plugin load, and
  a missing or empty `primer.md` adds nothing. The `compaction`, `generate` and
  `title` requests have their own hooks and are not given the primer. The text
  is added to the outgoing request only, not to stored history.
- Denial: the plugin does nothing unless `/usr/bin/min` is executable when the
  plugin loads. After a `shell` tool call that finishes with a non-zero exit
  code and output matching `/command not found|cannot run interactive tasks/i`,
  it appends the fixed text of `denial.md` to the result as one more text
  content part. Tool output is only tested, never copied into the injected
  text. A missing or empty `denial.md`, or any error in the hook, leaves the
  result unchanged. The plugin has no runtime dependency: `@opencode/plugin` is
  imported as a type only, and the interface is `Plugin.Plugin` because `Plugin`
  is a namespace in that package.

## What OpenCode does not support

- A config `instructions` entry is static and cannot depend on whether
  `/usr/bin/min` exists, so the primer is delivered by the plugin instead.
  Plugin hooks apply per request, so the primer is re-sent on every agent-loop
  request rather than being loaded once.
- A shell call that fails with status `error` (for example a missing working
  directory) cannot be amended. The `execute.after` event for that status
  carries only a `Tool.Error`, which the plugin API gives no supported way to
  rewrite. These failures do not produce the matched output, which bash
  prints from a call that starts and exits non-zero, so nothing is lost for the
  two target signatures.
- Calls made through Code Mode (`event.codemode`) are skipped, so the text
  never lands in a program's own result.
- A user or project `plugins` array can disable the plugin with `-minimal.sandbox`,
  because explicit config is applied after discovered plugins
  (`packages/core/src/config/plugin/source.ts:162`). System config does not stop
  that; only managed policies can.
- The system directory on macOS is `/Library/Application Support/opencode`, not
  `/etc/opencode`. The package targets Linux.
- OpenCode 1.x uses a different plugin API (`tool.execute.after` returned from
  `server()`). This plugin targets 2.x only and was not checked against 1.x.

## Upstream facts and references

All paths are in `anomalyco/opencode` at `v2.4.6`.

- System directory is `/etc/opencode` on Linux and works like the global
  directory, loading `opencode.json(c)`, `agents/`, `commands/`, `skills/` and
  `plugins/`: `services/site/src/docs/content/config.mdx:31-49`,
  `packages/core/src/config/discovery.ts:28-33`.
- System config loads after every other source and so has the highest
  precedence; non-conflicting settings are kept:
  `packages/core/src/config.ts:341-345,409` (`managedSettings` in `above`),
  `config.mdx:104-110`.
- Skills are read from `skills/` (and `skill/`) of every config directory,
  system directory included: `packages/core/src/config/plugin/skill.ts:122-126`.
  The skills docs page does not list the system directory in its discovery
  table (`services/site/src/docs/content/skills.mdx:44-49`); the code does.
- Plugins are discovered from `plugin/` and `plugins/` of every config
  directory, and a loose `.ts` or `.js` file is accepted:
  `packages/core/src/plugin/source-directory.ts:7-33`,
  `packages/core/src/config/plugin/source.ts:131-134`,
  `packages/core/src/plugin/module.ts:113-119`.
- Session hooks: `ctx.session.hook("context", ...)` replaces
  `experimental.chat.system.transform`; the callback edits `event.system`, an
  array of `{ type: "text", text }` parts. `context` runs for the agent loop,
  and other request kinds need their own hook:
  `services/site/src/docs/content/build/plugins/migrate-v1.mdx:189`,
  `server.mdx:1484-1497`, `packages/plugin/src/promise/session.ts:41,209-214`.
- Plugin shape: a default export with a string `id` and a `setup` function,
  `Plugin.define` being an identity function:
  `packages/core/src/plugin/module.ts:81-93`,
  `packages/plugin/src/promise/plugin.ts:69-76` (interface `Plugin`, exported as
  namespace `Plugin` by `packages/plugin/src/promise/index.ts:3`),
  `services/site/src/docs/content/build/plugins/index.mdx:9-18`. `setup`
  receives `ctx`; hooks are registered with `ctx.tool.hook(name, callback)`.
- After-tool hook is `ctx.tool.hook("execute.after", ...)`, the V2 successor of
  V1 `tool.execute.after`: `packages/plugin/src/promise/tool.ts:51-81`,
  `services/site/src/docs/content/build/plugins/migrate-v1.mdx:186`,
  `services/site/src/docs/content/build/plugins/server.mdx:1942-1967`.
- The event has `tool`, `codemode`, `status` (`"completed"` or `"error"`) and,
  for `completed`, a mutable `result` of `{ output?, content?, metadata? }`:
  `packages/plugin/src/promise/tool.ts:62-80`,
  `packages/schema/src/tool.ts:141-145`.
- The shell tool is named `shell`: `packages/core/src/tool/plugin/shell.ts:31`.
  A non-zero exit still settles as `completed`, with the text in `content`
  (output, then an `Exit code: N` notice) and `metadata.exit`:
  `packages/core/src/tool/plugin/shell.ts:127-149`,
  `packages/core/src/shell/result.ts:54-77`.
- Appending context the model reads: the callback may replace `event.result`;
  the value left after the hooks run is normalized and becomes the call's
  content: `packages/core/src/tool.ts:299-314`, `packages/core/src/plugin/hooks.ts:94-100`
  (the same event object is passed to each callback). The documented example
  assigns `event.result = { ...event.result, ... }`:
  `server.mdx:1942-1945`.
- `execute.after` callbacks cannot fail the call by contract (no failure
  channel), and the plugin catches its own errors anyway:
  `packages/core/src/plugin/hooks.ts:26-33`.
- Plugins import `effect` and `@opencode/plugin` from the host, so no install
  step is needed: `packages/plugin/src/runtime-modules.ts:6`.

## Checks run

- `plugins/minimal-sandbox.ts`: `node --experimental-strip-types --check` does
  not accept TypeScript on Node 26.13.1 (`--check` parses the raw file), so the
  file was stripped with `module.stripTypeScriptTypes` and the result passed
  `node --check`. `bun` is not installed. The `test_opencode_*` tests in
  `evals/test_sandbox_assets.py` load the real file under
  `node --experimental-strip-types` with a stub `ctx` and cover the primer, the match, the
  non-matching cases, the missing `min` and the missing text file. The plugin is
  not type-checked against `@opencode/plugin` and was not run inside OpenCode.
