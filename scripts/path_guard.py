#!/usr/bin/env python3
"""Decide whether a pull request needs the owner's approval.

Runs from main, never from the pull request, so a change cannot edit its own
guard. Reads the changed files as GitHub's API returns them, on standard input.
"""

import json
import sys

PROTECTED = (
    ".github/",
    "model/",
    "tests/",
    "formal/",
    "baselines/",
    "scripts/",
    "layout/",
    "agents/",
    "CLAUDE.md",
)

# GitHub lists at most this many files for one pull request.
API_FILE_LIMIT = 3000


def protected_files(files):
    names = set()
    for file in files:
        names.add(file["filename"])
        if "previous_filename" in file:
            names.add(file["previous_filename"])
    return sorted(name for name in names if name.startswith(PROTECTED))


def needs_approval(files):
    return len(files) >= API_FILE_LIMIT or bool(protected_files(files))


def main():
    files = json.load(sys.stdin)
    if not files:
        sys.exit("The pull request has no changed files, so nothing can be judged.")
    for name in protected_files(files):
        print(f"protected: {name}", file=sys.stderr)
    print("true" if needs_approval(files) else "false")


if __name__ == "__main__":
    main()
