[Minimal sandbox] That failure usually means a missing tool or a host-only
operation. This environment is a Minimal sandbox: the host filesystem is not
mounted, there is no sudo, and host package managers (apt, apk, dnf, brew)
do not exist. Do not retry the same command, and do not fall back to a pip
or npm install, system-wide or project-local, for a tool the registry has.

- Missing tool: search the registry for it and install it with the `min`
  helper on PATH. Run `min` with no arguments for this sandbox's command
  list. Put `--help` straight after the command you pick, before any name,
  for the flags that decide whether `min` records the dependency or only
  installs it. This needs no internet. If the search finds no package,
  install with pip or npm instead, and say that the registry had none.
- Host-only operation (session lifecycle, project scaffolding, diagnostics,
  `mip`, or a task declared interactive): it cannot run from in here. Ask the
  user to run it on the host.

Do not run a `min` command from memory. Its subcommands change between
daemon releases. The minimal-sandbox skill covers the rest.
