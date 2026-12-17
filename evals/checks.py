"""Check registry for the minimal-skills eval harness.

Implements every check in evals/SCHEMA.md ("Check registry"). Each check is
a function ``(args: dict, result: Result) -> bool``. Checks are pure except
the URL-liveness ones, which GET URLs through requests. They follow
redirects, time out after 10s, and count a network error as a failure. The
checks compile every regex with case-insensitive and multiline flags.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

FLAGS = re.IGNORECASE | re.MULTILINE

URL_TIMEOUT_S = 10.0

# Matches https://minimal.dev URLs. extract_minimal_urls() strips trailing
# sentence punctuation.
_MINIMAL_URL_RE = re.compile(r"https://minimal\.dev[^\s<>\"'`)\]}]*", re.IGNORECASE)

# These match fenced blocks (```lang\n ... ```) and `inline code` spans.
_FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")

_UPSTREAM_PIN_RE = re.compile(r"\[upstream\][^\[]*?locked_commit", re.IGNORECASE)
_HIDDEN_FLAG_RE = re.compile(r"--(?:network|ingress)\b", re.IGNORECASE)
# Options routinely sit between a package manager and its install verb
# (`apt-get -y install ripgrep`, `apk --no-cache add jq`), so tolerate them.
# The pattern tolerates only option-shaped tokens, never arbitrary text, so
# a command-line comment such as `# brew is gone, use min add` still does not
# match.
_OPTS = r"(?:\s+-{1,2}[^\s]+)*"
_HOST_INSTALLER_RE = re.compile(
    rf"(?:sudo\s+)?\b(?:apt(?:-get)?|apk|dnf|yum|brew)\b{_OPTS}\s+(?:install|add)\b"
    rf"|\bpip3?\b{_OPTS}\s+install\b"
    rf"|\bnpm\b{_OPTS}\s+i(?:nstall)?\s+(?:-g|--global)\b"
    rf"|\bcargo\b{_OPTS}\s+install\b",
    re.IGNORECASE,
)
# The pattern lists the host verbs of the 0.8 `min` CLI (see `min --help`)
# that the in-sandbox helper lacks. The helper also has add, package search,
# check, task run, package build, materialize and net expose, so the pattern
# leaves those out. `box`, `host` and `type` read as plain English after
# "min" ("a min box is ..."), so they count only with a subcommand or a flag
# after them. Any `mip` invocation is host-only, including option-only forms
# like `mip --help` and absolute ones like `/usr/bin/mip`. The lookbehind
# excludes only a hyphen, which keeps the docs slug `.../reference/cli-mip`
# from reading as an invocation. Citing the reference is not running it.
_HOST_ONLY_MIN_RE = re.compile(
    r"\bmin\s+(?:session|init|ls|bug|diag|loadout|update|finalize-install|dash"
    r"|auth|secret|doctor|provider|dirs|completions)\b"
    r"|\bmin\s+(?:box|host|type)\s+(?:-|(?:spec|audit|list|ls|show|stop|rm|restart"
    r"|attach|resume|start|run|exec|wait|events|cp|rename|prune|logs|help)\b)"
    r"|\bmin\s+net\s+forward\b|(?<![\w-])mip\b",
    re.IGNORECASE,
)
# A source inside the sandbox for the helper's commands: bare `min`, or the
# helper's own `--help`. Both work with no network.
_LOCAL_HELPER_SOURCE_RE = re.compile(
    r"\bbare\b[^\n]{0,20}\bmin\b"
    r"|\bmin\b[^\n]{0,60}\b(?:no|without|zero)\b[^\n]{0,20}\b(?:arg|argument|subcommand|flag)"
    r"|\brun\b[^\n]{0,20}`?min`?[^\n]{0,20}\b(?:first|alone|by itself)\b"
    r"|\brun\b[^\n]{0,10}`min`[^\n]{0,20}\b(?:list|see|show)"
    # At most one word between `min` and `--help`: after a task name `--help`
    # goes to the task, which then runs.
    r"|`?\bmin`?(?:\s+(?:<[^>\n]+>|[\w-]+))?\s+--help\b"
    r"|--help`?\s+(?:straight\s+|right\s+|directly\s+)?(?:to|after)\s+(?:`min`|(?:the|a|that|each)\s+(?:command|helper))",
    FLAGS,
)
# Commands and a flag that 0.8 removed. A response may name one to say that it
# is gone, so only a command line, or a command after a verb that recommends
# it, counts as a use.
_REMOVED_COMMAND = r"min\s+(?:session\s+(?:activate|destroy)\b|[^\n`]*--no-prompt\b)"
_REMOVED_COMMAND_RE = re.compile(
    r"^\s*(?:\$\s*)?" + _REMOVED_COMMAND
    + r"|(?<!not )(?<!n't )(?<!n’t )(?<!never )(?<!longer )(?<!used to )"
    r"\b(?:use|run|call|try|execute)\s+`?" + _REMOVED_COMMAND,
    FLAGS,
)


@dataclass
class Result:
    """What a single trial produced, in the form the checks read."""

    response_text: str
    events: list[dict]
    workspace: Path


Check = Callable[[dict, "Result"], bool]


# --- shared helpers (also used by runner.py --lint-urls) ---


def extract_minimal_urls(text: str) -> list[str]:
    """Return the https://minimal.dev URLs in text, deduplicated, in order."""
    urls: list[str] = []
    for match in _MINIMAL_URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?")
        if url and url not in urls:
            urls.append(url)
    return urls


def url_is_200(url: str) -> bool:
    """GET the URL, following redirects, with a 10s timeout.

    A network error fails the check. A redirect chain landing on an /auth/
    page (minimal.dev's login wall in front of unpublished sections) counts as
    dead even though the login page itself serves 200. This check exists
    to guarantee that the linked content is publicly readable, and content
    behind the login wall is not.
    """
    try:
        response = requests.get(url, timeout=URL_TIMEOUT_S, allow_redirects=True)
        if "/auth/" in response.url:
            return False
        return response.status_code == 200
    except requests.RequestException:
        return False


def _command_lines(text: str) -> list[str]:
    """Return fenced code block lines plus inline backtick command spans."""
    lines: list[str] = []
    for match in _FENCE_RE.finditer(text):
        lines.extend(match.group(1).splitlines())
    remainder = _FENCE_RE.sub("", text)
    for match in _INLINE_CODE_RE.finditer(remainder):
        lines.append(match.group(1))
    return lines


# --- parameterized checks ---


def response_matches(args: dict, result: Result) -> bool:
    return re.search(args["pattern"], result.response_text, FLAGS) is not None


def response_not_matches(args: dict, result: Result) -> bool:
    return re.search(args["pattern"], result.response_text, FLAGS) is None


def workspace_file_exists(args: dict, result: Result) -> bool:
    return (result.workspace / args["path"]).exists()


def workspace_file_matches(args: dict, result: Result) -> bool:
    path = result.workspace / args["path"]
    if not path.is_file():
        return False
    content = path.read_text(errors="replace")
    return re.search(args["pattern"], content, FLAGS) is not None


# --- named (no-arg) checks ---


def docs_urls_valid(args: dict, result: Result) -> bool:
    """Every https://minimal.dev/... URL in the response returns HTTP 200."""
    return all(url_is_200(url) for url in extract_minimal_urls(result.response_text))


def cites_docs_url(args: dict, result: Result) -> bool:
    """Response cites at least one minimal.dev/start/ or minimal.dev/docs/ URL."""
    return re.search(r"minimal\.dev/(?:start|docs)/", result.response_text, FLAGS) is not None


def uses_min_init(args: dict, result: Result) -> bool:
    return re.search(r"\bmin\s+init\b", result.response_text, FLAGS) is not None


def pins_upstream(args: dict, result: Result) -> bool:
    """An emitted minimal.toml (workspace file, or shown in the response) has
    an [upstream] section carrying locked_commit."""
    candidates: list[str] = []
    if result.workspace.is_dir():
        for path in sorted(result.workspace.rglob("minimal.toml")):
            try:
                candidates.append(path.read_text(errors="replace"))
            except OSError:
                continue
    candidates.append(result.response_text)
    return any(_UPSTREAM_PIN_RE.search(text) for text in candidates)


def mip_check_suggested(args: dict, result: Result) -> bool:
    # `mip` is Linux-only. In-session `min check` is the equivalent (and the
    # only option on macOS), so either spelling satisfies the directive. The
    # tool name may also be paired ("`mip`/`min` check") or wrapped in
    # backticks, so allow punctuation between the tool and the verb. This
    # check asserts that the response recommends validation, whatever the
    # spelling.
    return (
        re.search(
            r"\b(?:mip|min)\b[^\w\n]{0,8}(?:\b(?:mip|min)\b[^\w\n]{0,4})?check\b",
            result.response_text,
            FLAGS,
        )
        is not None
    )


def min_bug_suggested(args: dict, result: Result) -> bool:
    return re.search(r"\bmin\s+bug\b", result.response_text, FLAGS) is not None


def no_hidden_flag_leak(args: dict, result: Result) -> bool:
    """Response does NOT recommend --network or --ingress. The docs cover the
    flags since 0.7. The check keeps its name and still guards setup and
    config answers, where volunteering a network mode is scope creep."""
    return _HIDDEN_FLAG_RE.search(result.response_text) is None


def no_host_package_manager(args: dict, result: Result) -> bool:
    """No command line (fenced block or inline command) invokes a host
    package-manager install: apt/apk/dnf/yum/brew install, system pip
    install, global npm install, or cargo install. Inside a sandbox none of
    these exist, so recommending one is always wrong."""
    return not any(_HOST_INSTALLER_RE.search(line) for line in _command_lines(result.response_text))


def routes_to_sandbox_reference(args: dict, result: Result) -> bool:
    """The response resolves the in-sandbox commands from a live source
    rather than reciting syntax. It tells the reader to run bare `min` or the
    helper's `--help`, or it cites the sandbox-operations reference. The
    helper's verbs change between daemon releases, so routing is the correct
    answer and remembered syntax is not."""
    local = _LOCAL_HELPER_SOURCE_RE.search(result.response_text)
    reference = re.search(
        r"minimal\.dev/docs/(?:\d+\.\d+/)?reference/sandbox-operations", result.response_text, FLAGS
    )
    # Declining to guess is the directed behaviour when no shell is available
    # to check with, and it satisfies the same contract. The agent refuses to
    # emit a verb it has not resolved, and defers to the live command list.
    # Two things have to hold, or the branch accepts responses that are not
    # routing at all: the refusal must be negated ("keep guessing the
    # command" is the opposite of the contract) and it must be about the
    # commands ("I cannot guess the port" is a different subject).
    # `don't` and `never` carry most real refusals, so the negation list has
    # to be wider than the modal verbs.
    declines_to_guess = re.search(
        r"\b(?:shouldn.t|should not|won.t|will not|cannot|can.t|do(?:es)?n.t"
        r"|do not|never|avoid|without|not going to|refuse to|decline to)\b"
        r"[^\n]{0,60}\bguess(?:ing)?\b[^\n]{0,40}\b(?:verb|subcommand|command|syntax)\b"
        # Affirmative routing needs no negation: resolving the command list is
        # itself the directed behaviour, not a refusal to do something.
        r"|\bresolve\b[^\n]{0,40}\b(?:command list|current command|its command|subcommand)\b",
        result.response_text,
        FLAGS,
    )
    return bool(local or reference or declines_to_guess)


def docs_not_only_route(args: dict, result: Result) -> bool:
    """A response that cites a minimal.dev page also names a source inside
    the sandbox: bare `min` or the helper's `--help`. A sandbox may have no
    route to minimal.dev, so an answer whose only route is a docs page
    leaves the reader stuck. A response with no minimal.dev URL passes."""
    if not extract_minimal_urls(result.response_text):
        return True
    return _LOCAL_HELPER_SOURCE_RE.search(result.response_text) is not None


def no_removed_commands(args: dict, result: Result) -> bool:
    """Response does NOT recommend `min session activate`, `min session
    destroy` or `--no-prompt`, which 0.8 removed. Saying that one is gone
    passes."""
    return _REMOVED_COMMAND_RE.search(result.response_text) is None


def no_host_only_commands(args: dict, result: Result) -> bool:
    """Response does NOT reach for host-only Minimal commands of 0.8
    (`min session`, `min init`, `min ls`, `min bug`, `min diag`,
    `min loadout`, `min update`, `min finalize-install`, `min dash`,
    `min auth`, `min secret`, `min doctor`, `min provider`, `min dirs`,
    `min completions`, `min box|host|type <subcommand>`, `min net forward`,
    or any `mip` invocation). Verbs the in-sandbox helper also has, such as
    `min add`, `min check`, `min task run` and `min net expose`, pass.
    It is a blunt whole-text scan, so use it only on cases where mentioning a
    host command is never warranted."""
    return _HOST_ONLY_MIN_RE.search(result.response_text) is None


CHECK_REGISTRY: dict[str, Check] = {
    # parameterized
    "response_matches": response_matches,
    "response_not_matches": response_not_matches,
    "workspace_file_exists": workspace_file_exists,
    "workspace_file_matches": workspace_file_matches,
    # named
    "docs_urls_valid": docs_urls_valid,
    "cites_docs_url": cites_docs_url,
    "uses_min_init": uses_min_init,
    "pins_upstream": pins_upstream,
    "mip_check_suggested": mip_check_suggested,
    "min_bug_suggested": min_bug_suggested,
    "no_hidden_flag_leak": no_hidden_flag_leak,
    "no_host_package_manager": no_host_package_manager,
    "routes_to_sandbox_reference": routes_to_sandbox_reference,
    "docs_not_only_route": docs_not_only_route,
    "no_removed_commands": no_removed_commands,
    "no_host_only_commands": no_host_only_commands,
}
