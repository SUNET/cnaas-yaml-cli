import contextlib
import io
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cmd2 import CompletionError

TESTS_DIR = Path(__file__).parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
SRC_DIR = TESTS_DIR.parent / "src" / "cnaas_yaml_cli"

# cli.py uses flat imports (`from settingsrepo import ...`), so put its
# directory on sys.path. Also make `import settings_fields` resolve to the
# test datamodel instead of the downloaded (gitignored) real one.
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(FIXTURES_DIR))
import datamodel  # noqa: E402

sys.modules["settings_fields"] = datamodel

import cli  # noqa: E402

cli.f_root = datamodel.f_root


@dataclass
class CompletionResult:
    matches: list[str]
    error: str | None = None
    output: str = ""
    raw: list = field(default_factory=list)


def _match_value(match) -> str:
    # CompletionItem is a str subclass in some cmd2 versions, an object with .value in others
    return str(getattr(match, "value", match))


@pytest.fixture(scope="session")
def settings_repo(tmp_path_factory) -> Path:
    """A throwaway git repo populated from tests/fixtures/repo."""
    repo = tmp_path_factory.mktemp("settings") / "repo"
    shutil.copytree(FIXTURES_DIR / "repo", repo)
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], cwd=repo, check=True)
    subprocess.run([*git, "add", "-A"], cwd=repo, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "fixtures"], cwd=repo, check=True)
    return repo


@pytest.fixture(scope="session")
def app(settings_repo):
    """One app per session: CnaasYamlCliApp.__init__ deletes cmd2 builtins and can't run twice."""
    old_cwd = os.getcwd()
    os.chdir(settings_repo)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            instance = cli.CnaasYamlCliApp()
        yield instance
    finally:
        os.chdir(old_cwd)


@pytest.fixture
def complete(app, settings_repo, monkeypatch):
    """Simulate pressing <tab> at the end of `line`.

    Returns a CompletionResult with sorted matches, the CompletionError message
    (if completion raised one) and anything printed to stdout.
    """
    monkeypatch.chdir(settings_repo)
    monkeypatch.setattr(cli.cmd2.cmd2, "rl_force_redisplay", lambda: None)
    # get_reporef_snippet() reads reporef.rst next to cli.__file__
    monkeypatch.setattr(cli, "__file__", str(FIXTURES_DIR / "cli.py"))

    def _complete(line: str) -> CompletionResult:
        command = line.split(" ", 1)[0]
        text = "" if line.endswith(" ") else line.rsplit(" ", 1)[-1]
        endidx = len(line)
        begidx = endidx - len(text)
        completer = getattr(app, f"complete_{command}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                raw = completer(text, line, begidx, endidx) or []
            except CompletionError as e:
                return CompletionResult(matches=[], error=str(e), output=out.getvalue())
        return CompletionResult(
            matches=sorted(_match_value(m) for m in raw),
            output=out.getvalue(),
            raw=list(raw),
        )

    return _complete
