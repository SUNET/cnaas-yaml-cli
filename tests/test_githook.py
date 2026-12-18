"""Tests for the git pre-commit hook: installation rules and real commits."""

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES_DIR

import datamodel_loader
import githook

GIT = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
F = "global/base_system.yml"


def git(repo, *args, check=True):
    env = {**os.environ, "CNAAS_YAML_CLI_DATAMODEL_DIR": str(datamodel_loader.DATAMODEL_DIR)}
    return subprocess.run([*GIT, *args], cwd=repo, capture_output=True, text=True, check=check, env=env)


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "settings"
    shutil.copytree(FIXTURES_DIR / "repo", repo)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fixtures")
    return repo


class Answers:
    """ask() callback that records questions and returns given answers."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []

    def __call__(self, question):
        self.questions.append(question)
        assert self.answers, f"unexpected question: {question}"
        return self.answers.pop(0)


def hook_path(repo):
    return repo / ".git" / "hooks" / "pre-commit"


def commit(repo, relpath, text):
    (repo / relpath).parent.mkdir(parents=True, exist_ok=True)
    (repo / relpath).write_text(text)
    git(repo, "add", relpath)
    return git(repo, "commit", "-m", f"change {relpath}", check=False)


# --- installation -----------------------------------------------------------------


def test_asks_and_installs(repo):
    ask = Answers(True)
    message = githook.ensure_hook(repo, ask)
    assert "Installed" in message
    assert len(ask.questions) == 1
    hook = hook_path(repo)
    assert githook.MARKER in hook.read_text()
    assert hook.stat().st_mode & stat.S_IXUSR
    assert githook.get_preference(repo) == "installed"


def test_declined_is_remembered(repo):
    assert "install-hook" in githook.ensure_hook(repo, Answers(False))
    assert not hook_path(repo).exists()
    assert githook.get_preference(repo) == "declined"
    assert githook.ensure_hook(repo, Answers()) is None  # not asked again


def test_current_hook_left_alone(repo):
    githook.ensure_hook(repo, Answers(True))
    before = hook_path(repo).stat().st_mtime_ns
    assert githook.ensure_hook(repo, Answers()) is None
    assert hook_path(repo).stat().st_mtime_ns == before


def test_outdated_hook_updated_without_asking(repo):
    githook.ensure_hook(repo, Answers(True), python="/old/venv/bin/python")
    message = githook.ensure_hook(repo, Answers())
    assert "Updated" in message
    assert sys.executable in hook_path(repo).read_text()


def test_outdated_hook_updated_even_if_declined_later(repo):
    githook.ensure_hook(repo, Answers(True), python="/old/venv/bin/python")
    githook.set_preference(repo, "declined")
    assert "Updated" in githook.ensure_hook(repo, Answers())


def test_reinstalled_if_deleted_after_install(repo):
    githook.ensure_hook(repo, Answers(True))
    hook_path(repo).unlink()
    assert "Installed" in githook.ensure_hook(repo, Answers())


def test_foreign_hook_is_chained(repo):
    hook = hook_path(repo)
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\necho foreign-hook-ran\nexit 0\n")
    hook.chmod(0o755)
    message = githook.ensure_hook(repo, Answers(True))
    assert "pre-commit.local" in message
    assert "foreign-hook-ran" in hook.with_name("pre-commit.local").read_text()
    result = commit(repo, F, "domain_name: changed\n")
    assert result.returncode == 0, result.stderr
    assert "foreign-hook-ran" in result.stdout + result.stderr


def test_failing_foreign_hook_still_blocks(repo):
    hook = hook_path(repo)
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 3\n")
    hook.chmod(0o755)
    githook.ensure_hook(repo, Answers(True))
    assert commit(repo, F, "domain_name: changed\n").returncode != 0


def test_foreign_hook_and_local_both_exist(repo):
    hooks = hook_path(repo).parent
    hooks.mkdir(parents=True, exist_ok=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\n")
    (hooks / "pre-commit.local").write_text("#!/bin/sh\n")
    with pytest.raises(githook.HookError):
        githook.ensure_hook(repo, Answers(True))
    assert githook.MARKER not in (hooks / "pre-commit").read_text()


def test_core_hooks_path(repo):
    git(repo, "config", "core.hooksPath", ".githooks")
    githook.ensure_hook(repo, Answers(True))
    assert githook.MARKER in (repo / ".githooks" / "pre-commit").read_text()
    assert not hook_path(repo).exists()


def test_install_hook_after_declining(repo):
    githook.ensure_hook(repo, Answers(False))
    assert "Installed" in githook.install_hook(repo)
    assert githook.get_preference(repo) == "installed"
    assert "already installed" in githook.install_hook(repo)


def test_paths_with_spaces_and_quotes(repo, tmp_path):
    odd = tmp_path / "it's a dir"
    odd.mkdir()
    check_copy = odd / "check.py"
    check_copy.write_text("import sys\nsys.exit(0)\n")
    githook.ensure_hook(repo, Answers(True), check_py=check_copy)
    assert commit(repo, F, "domain_name: changed\n").returncode == 0


# --- commits with the hook installed -------------------------------------------------


@pytest.fixture
def hooked(repo):
    githook.ensure_hook(repo, Answers(True))
    return repo


def test_commit_clean_change_allowed(hooked):
    result = commit(hooked, F, "domain_name: changed\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_commit_bad_format_blocked(hooked):
    result = commit(hooked, F, "domain_name:   changed\n")
    assert result.returncode == 1
    assert f"{F}: format:" in result.stderr  # git shows hook output on stderr
    assert "Commit blocked" in result.stderr
    assert "--staged --fix" in result.stderr


def test_commit_datamodel_error_blocked(hooked):
    result = commit(hooked, F, "domain_name: x\ninterfaces: []\n")
    assert result.returncode == 1
    assert f"{F}: datamodel: interfaces:" in result.stderr


def test_commit_with_old_problems_allowed(hooked):
    # commit a badly formatted file past the hook, then edit it normally
    (hooked / F).write_text("domain_name:   x\n")
    git(hooked, "add", F)
    git(hooked, "commit", "--no-verify", "-q", "-m", "old problem")
    result = commit(hooked, F, "domain_name:   y\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already there" in result.stderr


def test_commit_without_yaml_changes(hooked):
    result = commit(hooked, "README.md", "hello\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_missing_python_allows_commit(repo):
    githook.ensure_hook(repo, Answers(True), python="/nonexistent/python")
    result = commit(repo, F, "domain_name:   bad\n")
    assert result.returncode == 0
    assert "yaml check skipped" in result.stderr


def test_check_that_cannot_run_allows_commit(repo, tmp_path):
    broken_check = tmp_path / "check.py"
    broken_check.write_text("import sys\nsys.exit(2)\n")
    githook.ensure_hook(repo, Answers(True), check_py=broken_check)
    result = commit(repo, F, "domain_name:   bad\n")
    assert result.returncode == 0
    assert "could not run" in result.stderr


# --- CLI integration ---------------------------------------------------------------


def test_cli_offers_hook_on_cd(run, repo):
    result = run(f"cd {repo}", inputs=["y"])
    assert "pre-commit hook" in result.prompts[0]
    assert "Installed git pre-commit hook" in result.output
    assert hook_path(repo).exists()
    # cd again: no question
    assert run(f"cd {repo}").prompts == []


def test_cli_install_hook_command(run, repo):
    run(f"cd {repo}", inputs=["n"])
    assert not hook_path(repo).exists()
    result = run("install_hook")
    assert "Installed git pre-commit hook" in result.output
    assert hook_path(repo).exists()


def test_cli_hook_problem_does_not_crash(run, repo, monkeypatch):
    def broken(*args, **kwargs):
        raise githook.HookError("boom")

    monkeypatch.setattr(githook, "ensure_hook", broken)
    result = run(f"cd {repo}")
    assert "Could not install git pre-commit hook: boom" in result.output


def test_cli_starts_in_repo_without_hook_prompt_when_declined(settings_repo):
    assert githook.get_preference(Path(settings_repo)) == "declined"
