import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from cmd2 import CompletionError

TESTS_DIR = Path(__file__).parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
UPSTREAM_DIR = FIXTURES_DIR / "upstream"
SRC_DIR = TESTS_DIR.parent / "src" / "cnaas_yaml_cli"

# cli.py uses flat imports (`from settingsrepo import ...`)
sys.path.insert(0, str(SRC_DIR))
import datamodel_loader  # noqa: E402


def fetch_fixture(url: str) -> str:
    """Serve tests/fixtures/upstream instead of raw.githubusercontent.com."""
    relpath = url.split("/refs/", 1)[1].split("/", 2)[2]  # drop "<heads|tags>/<name>/"
    path = UPSTREAM_DIR / relpath
    if not path.is_file():
        raise datamodel_loader.DatamodelError(f"404 {url}")
    return path.read_text()


# Download the fixture datamodel into a temporary dir before cli.py loads it,
# so a real downloaded datamodel in src/ never affects the tests.
REAL_DATAMODEL_DIR = datamodel_loader.DATAMODEL_DIR


def _snapshot(directory: Path) -> dict[str, float]:
    if not directory.exists():
        return {}
    return {str(p): p.stat().st_mtime for p in directory.rglob("*") if "__pycache__" not in p.parts}


_real_before = _snapshot(REAL_DATAMODEL_DIR)
datamodel_loader.DATAMODEL_DIR = Path(tempfile.mkdtemp(prefix="cnaas-datamodel-")) / "datamodel"
datamodel_loader.download("heads/test", fetch=fetch_fixture)

import cli  # noqa: E402

assert cli.DATAMODEL is not None
assert _snapshot(REAL_DATAMODEL_DIR) == _real_before, f"tests modified the real datamodel in {REAL_DATAMODEL_DIR}"
DATAMODEL = cli.DATAMODEL


@dataclass
class CompletionResult:
    matches: list[str]
    error: str | None = None
    output: str = ""
    appends_space: bool = True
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
    # don't offer the pre-commit hook when the app starts here
    subprocess.run([*git, "config", "--local", "cnaas-yaml-cli.hook", "declined"], cwd=repo, check=True)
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
        app.allow_appended_space = True  # cmd2 resets this before each completion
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
            appends_space=app.allow_appended_space,
        )

    return _complete


@dataclass
class CommandResult:
    output: str
    prompts: list[str]
    repo: Path

    def read(self, relpath: str):
        """Parsed yaml content of a file in the repo after the command."""
        return cli.yaml.load((self.repo / relpath).read_text())

    def text(self, relpath: str) -> str:
        return (self.repo / relpath).read_text()


@pytest.fixture
def work_repo(tmp_path, monkeypatch) -> Path:
    """Fresh, writable copy of tests/fixtures/repo for commands that modify files."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURES_DIR / "repo", repo)
    monkeypatch.chdir(repo)
    return repo


@pytest.fixture
def run(app, work_repo, monkeypatch):
    """Run a command line like the user typed it, e.g. run("set f.yml key value").

    inputs: answers for each input() prompt, in order. Asking for more input than
    given fails the test, so unexpected prompts are noticed.
    """
    monkeypatch.setattr(cli, "__file__", str(FIXTURES_DIR / "cli.py"))
    monkeypatch.setattr(cli.console, "width", 300)  # no line wrapping in captured output

    def _run(line: str, inputs: list[str] | None = None) -> CommandResult:
        answers = list(inputs or [])
        prompts: list[str] = []

        def fake_input(prompt=""):
            prompts.append(prompt)
            if not answers:
                raise AssertionError(f"unexpected input() prompt: {prompt!r} (prompts so far: {prompts})")
            return answers.pop(0)

        monkeypatch.setattr("builtins.input", fake_input)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            app.onecmd(line)
        assert not answers, f"unused inputs {answers}, prompts were {prompts}"
        return CommandResult(output=out.getvalue(), prompts=prompts, repo=work_repo)

    return _run
