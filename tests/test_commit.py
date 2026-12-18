"""Tests for the commit / commit_and_push commands with the yaml check."""

import shutil
import subprocess

import pytest
from conftest import FIXTURES_DIR

GIT = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
F = "global/base_system.yml"


def git(repo, *args):
    return subprocess.run([*GIT, *args], cwd=repo, capture_output=True, text=True, check=True).stdout


def commit_count(repo):
    return int(git(repo, "rev-list", "--count", "HEAD"))


@pytest.fixture
def repo(tmp_path, run, monkeypatch):
    repo = tmp_path / "settings"
    shutil.copytree(FIXTURES_DIR / "repo", repo)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fixtures")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "cnaas-yaml-cli.hook", "declined")
    run(f"cd {repo}")  # make the app use this repo
    monkeypatch.chdir(repo)
    return repo


def test_clean_change_commits_without_questions(run, repo):
    (repo / F).write_text("domain_name: changed\n")
    result = run("commit", inputs=["my change"])
    assert result.prompts == ["Enter commit message: "]
    assert commit_count(repo) == 2
    assert git(repo, "log", "-1", "--format=%s").strip() == "my change"


def test_format_problem_fixed_and_committed(run, repo):
    (repo / F).write_text("domain_name:   changed\n")
    result = run("commit", inputs=["y", "msg"])
    assert result.prompts[0].startswith("Fix formatting automatically?")
    assert f"{F}: format:" in result.output
    assert "Fixed formatting: " + F in result.output
    assert commit_count(repo) == 2
    assert git(repo, "show", f"HEAD:{F}") == "domain_name: changed\n"


def test_format_problem_not_fixed_aborts(run, repo):
    (repo / F).write_text("domain_name:   changed\n")
    result = run("commit", inputs=["n", "n"])
    assert result.prompts[1].startswith("Commit anyway?")
    assert "Commit aborted" in result.output
    assert commit_count(repo) == 1
    assert (repo / F).read_text() == "domain_name:   changed\n"


def test_commit_anyway_passes_the_hook(run, repo):
    run("install_hook")
    (repo / F).write_text("domain_name:   changed\n")
    run("commit", inputs=["n", "y", "msg"])
    assert commit_count(repo) == 2
    assert git(repo, "show", f"HEAD:{F}") == "domain_name:   changed\n"


def test_datamodel_problem_no_fix_offered(run, repo):
    (repo / F).write_text("domain_name: x\ninterfaces: []\n")
    result = run("commit", inputs=["n"])
    assert result.prompts == ["Commit anyway? [y/N] "]
    assert f"{F}: datamodel: interfaces:" in result.output
    assert commit_count(repo) == 1


def test_fix_leaves_datamodel_problem(run, repo):
    (repo / F).write_text("domain_name:   x\ninterfaces: []\n")
    result = run("commit", inputs=["y", "n"])
    assert "Fixed formatting: " + F in result.output
    assert (repo / F).read_text() == "domain_name: x\ninterfaces: []\n"
    assert result.prompts[1].startswith("Commit anyway?")
    assert commit_count(repo) == 1


def test_old_problems_dont_ask(run, repo):
    (repo / F).write_text("domain_name:   x\n")
    git(repo, "commit", "-qam", "old problem")
    (repo / F).write_text("domain_name:   y\n")
    result = run("commit", inputs=["msg"])
    assert result.prompts == ["Enter commit message: "]
    assert commit_count(repo) == 3


def test_untracked_files_not_checked(run, repo):
    # commit -a doesn't commit untracked files, so they are not checked
    (repo / "devices/new").mkdir()
    (repo / "devices/new/base_system.yml").write_text("domain_name:   x\n")
    (repo / F).write_text("domain_name: changed\n")
    result = run("commit", inputs=["msg"])
    assert result.prompts == ["Enter commit message: "]


def test_empty_message_aborts(run, repo):
    (repo / F).write_text("domain_name: changed\n")
    result = run("commit", inputs=[""])
    assert "Empty commit message" in result.output
    assert commit_count(repo) == 1


def test_failing_hook_reported_not_crashing(run, repo):
    hook = repo / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho custom hook says no >&2\nexit 1\n")
    hook.chmod(0o755)
    (repo / F).write_text("domain_name: changed\n")
    result = run("commit", inputs=["msg"])
    assert "Commit failed" in result.output
    assert "custom hook says no" in result.output
    assert commit_count(repo) == 1


def test_nothing_to_commit(run, repo):
    result = run("commit")
    assert "nothing to commit" in result.output


def test_commit_and_push(run, repo, tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "-u", "origin", "HEAD")
    (repo / F).write_text("domain_name: changed\n")
    run("commit_and_push", inputs=["msg"])
    assert git(remote, "log", "-1", "--format=%s").strip() == "msg"


def test_commit_and_push_aborted_does_not_push(run, repo, tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "-u", "origin", "HEAD")
    (repo / F).write_text("domain_name: changed\n")
    git(repo, "commit", "-qam", "local only")  # an unpushed commit
    (repo / F).write_text("domain_name:   bad\n")
    run("commit_and_push", inputs=["n", "n"])
    assert git(remote, "log", "-1", "--format=%s").strip() == "fixtures"


def test_do_commit_returns_none(app, repo, monkeypatch):
    (repo / F).write_text("domain_name: changed\n")
    monkeypatch.setattr("builtins.input", lambda prompt="": "msg")
    assert app.do_commit(app.statement_parser.parse("commit")) is None
