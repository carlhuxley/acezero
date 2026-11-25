# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Read-only access to a git repository through the git CLI.

Hand-written so ACE-built modules can read git without importing
subprocess, which ACE's import filter blocks. Every function takes the repo
directory first and returns None instead of raising when git fails (not a
repo, unknown commit, git not installed).
"""

import subprocess
from pathlib import Path


def _git(repo: Path, *args: str) -> str | None:
    """stdout of `git -C repo <args>`, or None on any failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def head_commit(repo: Path) -> str | None:
    """Full SHA of HEAD."""
    out = _git(repo, "rev-parse", "--verify", "HEAD")
    return out.strip() if out else None


def resolve_commit(repo: Path, sha: str) -> str | None:
    """Full SHA of commit `sha` (short SHA, branch, tag...); None when it
    names no commit."""
    out = _git(repo, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
    return out.strip() if out else None


def commit_message(repo: Path, sha: str) -> str | None:
    """Full message (subject, body and trailers) of commit `sha`."""
    return _git(repo, "log", "-1", "--format=%B", f"{sha}^{{commit}}", "--")


def commit_parent(repo: Path, sha: str) -> str | None:
    """Full SHA of `sha`'s first parent; None for a root commit."""
    out = _git(repo, "rev-parse", "--verify", "--quiet", f"{sha}^1")
    return out.strip() if out else None


def changed_files(repo: Path, sha: str) -> list[str] | None:
    """Repo-relative posix paths changed by commit `sha` (vs. its parent,
    or every file for a root commit). A merge commit reports none."""
    out = _git(repo, "diff-tree", "--root", "--no-commit-id", "--name-only",
               "-r", "-z", "--no-renames", sha)
    if out is None:
        return None
    return [path for path in out.split("\0") if path]


def renamed_files(repo: Path, sha: str) -> dict[str, str] | None:
    """Old path -> new path for each file commit `sha` renames (git's -M
    rename detection, vs. its parent); {} when it renames none."""
    out = _git(repo, "diff-tree", "--root", "--no-commit-id", "-r", "-z", "-M",
               "--name-status", sha)
    if out is None:
        return None
    # -z output: "<status>\0<path>\0" per file, with two paths (old, new)
    # after a rename's "R<score>" or a copy's "C<score>".
    fields = out.split("\0")
    renames = {}
    i = 0
    while i < len(fields) and fields[i]:
        status = fields[i]
        if status[0] in "RC":
            if status[0] == "R":
                renames[fields[i + 1]] = fields[i + 2]
            i += 3
        else:
            i += 2
    return renames


def show_file(repo: Path, sha: str, path: str) -> str | None:
    """Content of repo-relative `path` at commit `sha`; None when absent."""
    return _git(repo, "show", f"{sha}:{path}")
