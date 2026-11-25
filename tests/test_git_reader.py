# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""git_reader against a real throwaway repo in tmp_path."""

import subprocess

import pytest

from acezero.utils import git_reader


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "T")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    return tmp_path


def _commit(repo, files: dict[str, str | None], message: str) -> str:
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return git_reader.head_commit(repo)


def test_reads_commits_files_and_messages(repo):
    first = _commit(repo, {"src/a.py": "x = 1\n", "gone.txt": "g\n"}, "first")
    second = _commit(repo, {"src/a.py": "x = 2\n", "gone.txt": None, "b c.md": "b\n"},
                     "feat: second\n\nHand fixes: one.")

    assert len(second) == 40 and second != first
    assert git_reader.commit_message(repo, second) == "feat: second\n\nHand fixes: one.\n\n"
    assert git_reader.commit_parent(repo, second) == first
    assert sorted(git_reader.changed_files(repo, second)) == ["b c.md", "gone.txt", "src/a.py"]
    assert git_reader.show_file(repo, second, "src/a.py") == "x = 2\n"
    assert git_reader.show_file(repo, first, "src/a.py") == "x = 1\n"
    assert git_reader.show_file(repo, second, "gone.txt") is None


def test_root_commit_has_no_parent_and_lists_all_files(repo):
    root = _commit(repo, {"a.py": "1\n", "d/b.py": "2\n"}, "root")
    assert git_reader.commit_parent(repo, root) is None
    assert sorted(git_reader.changed_files(repo, root)) == ["a.py", "d/b.py"]


def test_short_sha_is_accepted(repo):
    sha = _commit(repo, {"a.py": "1\n"}, "root")
    assert git_reader.show_file(repo, sha[:12], "a.py") == "1\n"


def test_resolve_commit_expands_to_the_full_sha(repo):
    sha = _commit(repo, {"a.py": "1\n"}, "root")
    _git(repo, "tag", "v1")
    assert git_reader.resolve_commit(repo, sha[:7]) == sha
    assert git_reader.resolve_commit(repo, sha) == sha
    assert git_reader.resolve_commit(repo, "v1") == sha
    assert git_reader.resolve_commit(repo, "0" * 40) is None
    assert git_reader.resolve_commit(repo, f"{sha}:a.py") is None


def test_failures_return_none(repo, tmp_path_factory):
    _commit(repo, {"a.py": "1\n"}, "root")
    unknown = "0" * 40
    assert git_reader.commit_message(repo, unknown) is None
    assert git_reader.commit_parent(repo, unknown) is None
    assert git_reader.changed_files(repo, unknown) is None
    assert git_reader.show_file(repo, unknown, "a.py") is None

    not_a_repo = tmp_path_factory.mktemp("plain")
    assert git_reader.head_commit(not_a_repo) is None


def test_empty_repo_has_no_head(repo):
    assert git_reader.head_commit(repo) is None


def test_missing_git_binary_returns_none(repo, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert git_reader.head_commit(repo) is None


def test_renamed_files_maps_old_paths_to_new(repo):
    body = "".join(f"line {n}\n" for n in range(20))
    _commit(repo, {"tests/test_api_x.py": body, "src/x.py": "x = 1\n", "a.md": "a\n"}, "first")
    second = _commit(
        repo,
        {"tests/test_api_x.py": None, "tests/test_x.py": body + "line 20\n",
         "src/x.py": "x = 2\n", "a.md": None, "b.md": "b\n"},
        "rename",
    )

    assert git_reader.renamed_files(repo, second) == {"tests/test_api_x.py": "tests/test_x.py"}
    # changed_files still lists both sides of the rename.
    assert sorted(git_reader.changed_files(repo, second)) == [
        "a.md", "b.md", "src/x.py", "tests/test_api_x.py", "tests/test_x.py"]


def test_a_commit_without_renames_has_none(repo):
    root = _commit(repo, {"a.py": "1\n"}, "root")
    second = _commit(repo, {"a.py": "2\n", "b.py": "3\n"}, "edit")

    assert git_reader.renamed_files(repo, root) == {}
    assert git_reader.renamed_files(repo, second) == {}
    assert git_reader.renamed_files(repo, "0" * 40) is None
