#!/usr/bin/env python3
"""Hash the prose of a minimal.dev docs page, ignoring site chrome.

The drift canary exists to notice when a page the skills cite says something
different. It previously hashed the whole HTTP response, which also covers
Astro's per-build asset fingerprints (`_astro/HtmlDocument.<hash>.css`).
Those rotate on every site deploy, so an unrelated deploy marked all nine
tracked pages as drifted at once, and the canary stayed red for days. People
stop reading a canary that stays red.

It uses only the standard library, because it runs in a job with no Python
dependencies installed.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_S = 30
# The canary's whole claim is "this specific page still says what the skill
# says it says". Hashing anything else, such as a redirect target or a file:
# URL from a stray argv, records another document's bytes under a minimal.dev
# key. The canary then keeps reporting green about a page it never read.
ALLOWED_SCHEME = "https"
ALLOWED_HOST = "minimal.dev"
# A tracked reference page has real prose. Shorter text means the extraction
# broke, for example because the markup changed, the site served an error
# page, or the page rendered empty. A hash of that text would be a silent
# false negative, and the canary would stay green when it should fail.
MIN_TEXT_LEN = 500

_MAIN_RE = re.compile(r"<main\b[^>]*>(.*?)</main>", re.S | re.I)
_DROP_RE = re.compile(r"<(script|style|svg|noscript)\b.*?</\1>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def extract_text(page: str, url: str) -> str:
    match = _MAIN_RE.search(page)
    if not match:
        raise ValueError(f"no <main> element found at {url}")
    body = _DROP_RE.sub(" ", match.group(1))
    text = _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", body))).strip()
    if len(text) < MIN_TEXT_LEN:
        raise ValueError(
            f"extracted only {len(text)} chars of text at {url}; "
            "the page markup probably changed, so fix the extractor instead "
            "of trusting this hash"
        )
    return text


def check_url(url: str) -> str:
    """Return `url` if it addresses a page this canary is allowed to hash."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != ALLOWED_SCHEME or parsed.hostname != ALLOWED_HOST:
        raise ValueError(
            f"refusing {url!r}: only {ALLOWED_SCHEME}://{ALLOWED_HOST}/ pages "
            "are hashed"
        )
    return url


class _BoundedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only while they stay on minimal.dev.

    By default urlopen follows a redirect to any host. If a tracked page
    started to answer with a 3xx redirect to a CDN or a marketing host, it
    would still hash cleanly, and the snapshot would start tracking that other
    document with no warning. That failure is silent, so this handler blocks
    it instead of warning about it.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_BoundedRedirectHandler)


def hash_url(url: str) -> str:
    request = urllib.request.Request(
        check_url(url), headers={"User-Agent": "minimal-skills-docs-drift"}
    )
    with _OPENER.open(request, timeout=TIMEOUT_S) as response:
        # Check the final URL too. A redirect chain that the handler let
        # through still ends at some URL, and urlopen read the page at that
        # URL.
        check_url(response.geturl())
        page = response.read().decode("utf-8", "replace")
    return hashlib.sha256(extract_text(page, url).encode("utf-8")).hexdigest()


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: docs_hash.py URL [URL ...]", file=sys.stderr)
        return 2
    out: dict[str, str] = {}
    for url in argv:
        try:
            out[url] = hash_url(url)
        # Report the error and fail. Never hash junk.
        except Exception as exc:  # noqa: BLE001
            print(f"error: {url}: {exc}", file=sys.stderr)
            return 1
    json.dump(out, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
