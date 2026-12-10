#!/usr/bin/env python3
"""Assert gominimal/minimal's README matches the minimal-setup skill.

The README's install command and "Start in two commands" block, and the
minimal-setup skill's install and onboarding steps, describe the same
commands in two different repositories. No automation keeps them in sync,
so this static canary fails when either side drifts. Without it, the skill
would go on teaching a stale (or made-up) command.

The script uses only the stdlib, like evals/docs_hash.py, because it runs in
the lint-urls job with no guarantee of installed dependencies.
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

TIMEOUT_S = 30
DEFAULT_README_URL = (
    "https://raw.githubusercontent.com/gominimal/minimal/release/0.8.x/README.md"
)
# Anchored to the repository, not the caller's working directory, so the
# check behaves the same from `evals/`, the repo root, or CI.
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL_PATH = str(REPO_ROOT / "skills" / "minimal-setup" / "SKILL.md")
# This check's whole claim is "the README on the gominimal/minimal branch the
# skills target (release/0.8.x while they teach 0.8) still lists these
# commands". Fetching (or following a redirect to) anything else would
# compare the skill against a document it never read.
ALLOWED_URL_PREFIX = "https://raw.githubusercontent.com/gominimal/minimal/"

_HEADING_RE = re.compile(r"^###[ \t]+(Start in \S+ commands)[ \t]*$", re.MULTILINE)
# Matches any fenced block, whatever its language tag.
_FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_INSTALL_HEADING_RE = re.compile(r"^##[ \t]+Install[ \t]*$", re.MULTILINE)
_ONBOARD_HEADING_RE = re.compile(r"^##[ \t]+Onboard a project[ \t]*$", re.MULTILINE)
_NEXT_H2_RE = re.compile(r"^##[ \t]+\S", re.MULTILINE)
_BACKTICK_RE = re.compile(r"`([^`\n]+)`")
# Order matters. This is also the order the onboarding steps present them in.
_ONBOARD_VERBS = ("min auth login", "min")
# An install URL has the shape `go.minimal.dev/<channel>/<origin>`, and the
# comparison ignores both segments. The origin names where the command was
# copied from (the README uses `gh`, the skill `skill`) and changes only how
# the fetch is counted. The channel differs on purpose for now. The skills
# teach 0.8, which ships on the preview channel, while the upstream README
# stays on the stable channel until it moves to preview. The comparison also
# drops quotes around the URL, since the README single-quotes it and the
# skill does not.
_INSTALL_URL_RE = re.compile(
    r"""(['"]?)(https://go\.minimal\.dev)(?:/[A-Za-z0-9._-]+){0,2}/?\1(?=\s|$)"""
)
# The skill's own install command, channel and origin included.
# skill_origin_problem() checks it apart from the comparison, which ignores
# both.
SKILL_INSTALLER = (
    'curl --proto "=https" --tlsv1.2 -fsSL https://go.minimal.dev/preview/skill | sh'
)


def _normalize(line: str) -> str:
    return " ".join(line.split())


def _fence_lines(block: str) -> list[str]:
    """Non-empty, non-comment lines of a fenced code block, whitespace-normalized."""
    lines = []
    for raw in block.splitlines():
        line = _normalize(raw)
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def _installer(text: str, where: str) -> str:
    """Return the first command of the first fenced block under '## Install'."""
    install_match = _INSTALL_HEADING_RE.search(text)
    if not install_match:
        raise ValueError(f"no '## Install' heading found in {where}")
    fence_match = _FENCE_RE.search(text, install_match.end())
    if not fence_match:
        raise ValueError(f"no fenced block found under '## Install' in {where}")
    lines = _fence_lines(fence_match.group(1))
    if not lines:
        raise ValueError(f"the fenced block under '## Install' in {where} has no command")
    return lines[0]


def readme_commands(text: str) -> list[str]:
    """[installer, *commands of the first fenced block under 'Start in ... commands'].

    This extractor does not enforce the heading's stated count. A README that
    says "two commands" while listing three is a drift for main() to report,
    and the extractor still returns its commands.
    """
    installer = _installer(text, "the README")
    heading_match = _HEADING_RE.search(text)
    if not heading_match:
        raise ValueError(
            "no '### Start in <N> commands' heading found in the README"
        )
    fence_match = _FENCE_RE.search(text, heading_match.end())
    if not fence_match:
        raise ValueError(
            f"no fenced block found after {heading_match.group(1)!r}"
        )
    return [installer, *_fence_lines(fence_match.group(1))]


def skill_commands(text: str) -> list[str]:
    """[installer, "min auth login", "min"] from SKILL.md."""
    installer = _installer(text, "SKILL.md")

    onboard_match = _ONBOARD_HEADING_RE.search(text)
    if not onboard_match:
        raise ValueError("no '## Onboard a project' heading found in SKILL.md")
    next_heading = _NEXT_H2_RE.search(text, onboard_match.end())
    section_end = next_heading.start() if next_heading else len(text)
    section = text[onboard_match.end():section_end]

    found: list[str] = []
    for match in _BACKTICK_RE.finditer(section):
        span = _normalize(match.group(1))
        if span in _ONBOARD_VERBS and span not in found:
            found.append(span)
    missing = [verb for verb in _ONBOARD_VERBS if verb not in found]
    if missing:
        raise ValueError(
            "the '## Onboard a project' section is missing backticked "
            "command(s): " + ", ".join(repr(m) for m in missing)
        )
    # The skill's steps fix the order: sign in, then start. The prose may
    # mention them in any order, so emit them in _ONBOARD_VERBS order rather
    # than in order of first appearance.
    return [installer, *[verb for verb in _ONBOARD_VERBS if verb in found]]


def comparable(command: str) -> str:
    """Return the command with its go.minimal.dev URL unquoted, host only."""
    return _INSTALL_URL_RE.sub(r"\2", command)


def skill_origin_problem(installer: str) -> str | None:
    """Why the skill's install command is not SKILL_INSTALLER, or None when it is."""
    if installer == SKILL_INSTALLER:
        return None
    return (
        f"minimal-setup skill installs with {installer!r}. It should be "
        f"{SKILL_INSTALLER!r}, the https URL with the preview channel and "
        'the skill origin, --proto "=https" and --tlsv1.2'
    )


def compare(readme: list[str], skill: list[str]) -> list[str]:
    """Return human-readable diff lines. An empty list means parity.

    The comparison unquotes the install URL and removes its channel and
    origin segments, so the README's `'https://go.minimal.dev/stable/gh'` and
    the skill's `https://go.minimal.dev/preview/skill` are the same command.
    """
    diffs: list[str] = []
    for i in range(max(len(readme), len(skill))):
        r = readme[i] if i < len(readme) else None
        s = skill[i] if i < len(skill) else None
        if r is not None and s is not None and comparable(r) == comparable(s):
            continue
        if s is None:
            diffs.append(
                f"command {i + 1}: README has {r!r}, which is not one of the "
                "commands the minimal-setup skill's install and onboarding steps run"
            )
        elif r is None:
            diffs.append(
                f"command {i + 1}: minimal-setup skill runs {s!r}, which the README block lacks"
            )
        else:
            diffs.append(
                f"command {i + 1}: README has {r!r}, but the minimal-setup skill has {s!r}"
            )
    return diffs


def check_url(url: str) -> str:
    """Return `url` if it addresses a file this check is allowed to fetch."""
    if not url.startswith(ALLOWED_URL_PREFIX):
        raise ValueError(
            f"refusing {url!r}: this check fetches only {ALLOWED_URL_PREFIX}... URLs"
        )
    return url


class _BoundedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only while they stay under ALLOWED_URL_PREFIX.

    By default urlopen follows a redirect anywhere. The fetched bytes would
    then be some other document, and this check would go on reporting results
    against the gominimal/minimal README.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_BoundedRedirectHandler)


def fetch_readme(url: str) -> str:
    request = urllib.request.Request(
        check_url(url), headers={"User-Agent": "minimal-skills-readme-parity"}
    )
    with _OPENER.open(request, timeout=TIMEOUT_S) as response:
        check_url(response.geturl())
        return response.read().decode("utf-8", "replace")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="readme_parity.py",
        description=(
            "Assert the gominimal/minimal README's install command and "
            "'Start in two commands' block match the minimal-setup skill."
        ),
    )
    parser.add_argument(
        "--readme-url", default=DEFAULT_README_URL,
        help=f"README URL to fetch (default: {DEFAULT_README_URL})",
    )
    parser.add_argument(
        "--readme-file",
        help="local README.md path instead of --readme-url, for offline use or testing",
    )
    parser.add_argument(
        "--skill", default=DEFAULT_SKILL_PATH,
        help=f"path to the SKILL.md to compare against (default: {DEFAULT_SKILL_PATH})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        if args.readme_file:
            readme_text = Path(args.readme_file).read_text()
        else:
            readme_text = fetch_readme(args.readme_url)
        skill_text = Path(args.skill).read_text()
    except (OSError, ValueError, urllib.error.URLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        readme_cmds = readme_commands(readme_text)
        skill_cmds = skill_commands(skill_text)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    heading = _HEADING_RE.search(readme_text).group(1)  # readme_commands proved this matches
    diffs = compare(readme_cmds, skill_cmds)
    origin_problem = skill_origin_problem(skill_cmds[0])
    if origin_problem:
        diffs.append(origin_problem)
    if not re.search(r"\b(two|2)\b", heading.lower()):
        diffs.append(
            f"README heading says {heading!r}, but it should state 'two' (or '2')"
        )
    if len(readme_cmds) - 1 != len(_ONBOARD_VERBS):
        diffs.append(
            f"README block lists {len(readme_cmds) - 1} command(s). The skill runs two"
        )

    if diffs:
        print("README/minimal-setup command parity check FAILED:")
        for line in diffs:
            print(f"  - {line}")
        return 1

    print(f"README and minimal-setup skill agree on {len(readme_cmds)} commands:")
    for cmd in readme_cmds:
        print(f"  - {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
