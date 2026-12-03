"""Post an approved daily status report (DSR) to the team's Google Chat space.

Usage:
    python .claude/skills/dsr/post_dsr.py --file <dsr.txt>            # posts
    python .claude/skills/dsr/post_dsr.py --file <dsr.txt> --dry-run  # checks only, posts nothing

The webhook URL is a credential (anyone holding it can post). It is read from the
DSR_WEBHOOK_URL environment variable or from the project-root `.env` (gitignored), and is
never printed. Standard library only: no new dependency.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_KEY = "DSR_WEBHOOK_URL"
ALLOWED_PREFIX = "https://chat.googleapis.com/v1/spaces/"
MAX_CHARS = 4000  # Google Chat caps a text message at 4096 characters; keep a margin.
HEADINGS = ("What’s Accomplished:", "Blockers:", "Next Steps:")


def read_webhook_url() -> str | None:
    """Return the webhook URL from the environment, else from the project `.env`."""
    value = os.environ.get(ENV_KEY)
    if value:
        return value.strip()
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return None
    for line in env_file.read_text(encoding="utf-8").splitlines():
        key, sep, raw = line.partition("=")
        if sep and key.strip() == ENV_KEY:
            return raw.strip().strip('"').strip("'") or None
    return None


def check_structure(text: str) -> list[str]:
    """Return problems with the DSR text; an empty list means it follows the pattern."""
    problems: list[str] = []
    if not text.strip():
        return ["the report is empty"]
    if len(text) > MAX_CHARS:
        problems.append(f"the report is {len(text)} characters; the limit is {MAX_CHARS}")
    positions = []
    for heading in HEADINGS:
        index = text.find(heading)
        if index == -1:
            problems.append(f"missing heading '{heading}'")
        positions.append(index)
    if -1 in positions:
        return problems
    if positions != sorted(positions):
        problems.append("headings are out of order (expected Accomplished, Blockers, Next Steps)")
    else:
        sections = [
            text[positions[0] : positions[1]],
            text[positions[1] : positions[2]],
            text[positions[2] :],
        ]
        for heading, body in zip(HEADINGS, sections):
            if not any(line.lstrip().startswith("* ") for line in body.splitlines()[1:]):
                problems.append(f"section '{heading}' has no '* ' bullet")
    return problems


def post(url: str, text: str) -> tuple[int, str]:
    """Send the text as one Google Chat message; return (HTTP status, message name or error code)."""
    body = json.dumps({"text": text}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=UTF-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
            return response.status, str(payload.get("name", "ok"))
    except urllib.error.HTTPError as error:
        return error.code, "http_error"
    except urllib.error.URLError:
        return 0, "network_error"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Post an approved DSR to Google Chat.")
    parser.add_argument("--file", required=True, type=Path, help="UTF-8 text file with the approved DSR")
    parser.add_argument("--dry-run", action="store_true", help="validate only; do not post")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"error: file not found: {args.file}", file=sys.stderr)
        return 2
    text = args.file.read_text(encoding="utf-8").strip() + "\n"

    problems = check_structure(text)
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 3

    url = read_webhook_url()
    if not url:
        print(f"error: {ENV_KEY} is not set (add it to the project .env)", file=sys.stderr)
        return 4
    if not url.startswith(ALLOWED_PREFIX):
        print("error: the webhook URL is not a Google Chat space webhook; refusing to send", file=sys.stderr)
        return 5

    if args.dry_run:
        print(f"dry run ok: {len(text)} characters, structure valid, webhook configured. Nothing was posted.")
        return 0

    status, detail = post(url, text)
    if 200 <= status < 300:
        print(f"posted: HTTP {status}, message {detail}")
        return 0
    print(f"error: post failed (HTTP {status}, {detail})", file=sys.stderr)
    return 6


if __name__ == "__main__":
    sys.exit(main())
