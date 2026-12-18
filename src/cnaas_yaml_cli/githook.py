"""Install and maintain the git pre-commit hook in a settings repo.

The hook runs check.py --staged --new-only with the CLI's own python, so it
blocks commits that introduce yaml formatting or datamodel problems.

Behaviour:
  - asked once per repo; the answer is stored in the repo's git config
    (cnaas-yaml-cli.hook = installed | declined), nothing is committed
  - our hook (recognised by MARKER) is updated silently when outdated, e.g.
    after the CLI or its venv moved
  - an existing hook from someone else is kept: renamed to pre-commit.local
    and run first by our hook
  - if the CLI's python or check.py is gone the hook lets commits through
    with a warning (fail-open), same if check.py can't run (exit code 2)
"""

from __future__ import annotations

import os
import shlex
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

MARKER = "# managed-by: cnaas-yaml-cli"
HOOK_VERSION = 1
CONFIG_KEY = "cnaas-yaml-cli.hook"
LOCAL_HOOK = "pre-commit.local"
CHECK_PY = Path(__file__).parent / "check.py"

HOOK_TEMPLATE = """#!/bin/sh
{marker}
# hook-version: {version}
#
# Installed by cnaas-yaml-cli: checks formatting and datamodel of staged yaml
# files and blocks commits that introduce problems. This file is rewritten when
# the CLI updates it, put your own checks in {local} instead.
# Skip once with: git commit --no-verify

HOOK_DIR=$(dirname "$0")
if [ -x "$HOOK_DIR/{local}" ]; then
    "$HOOK_DIR/{local}" "$@" || exit $?
fi

PYTHON={python}
CHECK={check}
if [ ! -x "$PYTHON" ] || [ ! -f "$CHECK" ]; then
    echo "cnaas-yaml-cli: yaml check skipped, $PYTHON or $CHECK not found (start the CLI in this repo to update the hook)" >&2
    exit 0
fi

"$PYTHON" "$CHECK" --staged --new-only
status=$?
if [ "$status" -eq 2 ]; then
    echo "cnaas-yaml-cli: yaml check could not run, commit allowed" >&2
    exit 0
fi
if [ "$status" -ne 0 ]; then
    echo >&2
    echo "Commit blocked by cnaas-yaml-cli yaml check." >&2
    echo "Formatting can be fixed with: $PYTHON $CHECK --staged --fix  (then git add the files)" >&2
fi
exit "$status"
"""


class HookError(Exception):
    pass


def render_hook(python: str | None = None, check_py: Path | None = None) -> str:
    return HOOK_TEMPLATE.format(
        marker=MARKER,
        version=HOOK_VERSION,
        local=LOCAL_HOOK,
        python=shlex.quote(python or sys.executable),
        check=shlex.quote(str(check_py or CHECK_PY)),
    )


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=check)


def hooks_dir(repo: Path) -> Path:
    """Where git looks for hooks, honouring core.hooksPath and worktrees."""
    hooks_path = _git(repo, "config", "core.hooksPath", check=False).stdout.strip()
    if hooks_path:
        return (repo / os.path.expanduser(hooks_path)).resolve()
    git_path = _git(repo, "rev-parse", "--git-path", "hooks").stdout.strip()
    return (repo / git_path).resolve()


def get_preference(repo: Path) -> str | None:
    return _git(repo, "config", "--local", CONFIG_KEY, check=False).stdout.strip() or None


def set_preference(repo: Path, value: str) -> None:
    _git(repo, "config", "--local", CONFIG_KEY, value)


def hook_state(hook: Path, expected: str) -> str:
    """missing, current, outdated (ours but different) or foreign."""
    if not hook.exists():
        return "missing"
    try:
        content = hook.read_text()
    except (OSError, UnicodeDecodeError):
        return "foreign"
    if MARKER not in content:
        return "foreign"
    return "current" if content == expected else "outdated"


def _write_hook(hook: Path, content: str) -> None:
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(content)
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _install(hook: Path, content: str) -> str:
    message = f"Installed git pre-commit hook {hook}"
    if hook_state(hook, content) == "foreign":
        local = hook.with_name(LOCAL_HOOK)
        if local.exists():
            raise HookError(f"{hook} and {local} both exist, not installing the yaml check hook")
        hook.rename(local)
        message += f" (existing hook moved to {local.name} and still runs first)"
    _write_hook(hook, content)
    return message


def ensure_hook(
    repo: Path, ask: Callable[[str], bool], python: str | None = None, check_py: Path | None = None
) -> str | None:
    """Install or update the hook as needed. Returns a message for the user, or None."""
    repo = Path(repo)
    hook = hooks_dir(repo) / "pre-commit"
    content = render_hook(python, check_py)
    state = hook_state(hook, content)
    preference = get_preference(repo)

    if state == "current":
        return None
    if state == "outdated":
        _write_hook(hook, content)
        return f"Updated git pre-commit hook {hook}"
    if preference == "declined":
        return None
    if preference != "installed":
        question = (
            "Install a git pre-commit hook in this repo that blocks commits introducing "
            "yaml formatting/datamodel problems? [Y/n] "
        )
        if not ask(question):
            set_preference(repo, "declined")
            return "Not installing the pre-commit hook, run install-hook to install it later"
    message = _install(hook, content)
    set_preference(repo, "installed")
    return message


def install_hook(repo: Path, python: str | None = None, check_py: Path | None = None) -> str:
    """Explicit install, also when previously declined."""
    repo = Path(repo)
    hook = hooks_dir(repo) / "pre-commit"
    content = render_hook(python, check_py)
    if hook_state(hook, content) == "current":
        set_preference(repo, "installed")
        return f"Git pre-commit hook {hook} is already installed"
    if hook_state(hook, content) == "outdated":
        _write_hook(hook, content)
        message = f"Updated git pre-commit hook {hook}"
    else:
        message = _install(hook, content)
    set_preference(repo, "installed")
    return message
