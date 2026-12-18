"""Check settings yaml files: formatting and datamodel validation.

Formatting: a file is correctly formatted when loading and dumping it with the
CLI's yaml settings (yamlio) gives back exactly the same text, so anything the
CLI writes passes. That means block style lists/dicts; a leading "---" is allowed.

Datamodel: the file is validated with the model for its filename, and top level
keys that don't belong in the file are reported (cnaas-nms ignores them).

Usage (no cmd2 needed, used by the git hook and CI):

    check.py [--fix] [--staged] [--new-only] [--base REF] [--datamodel-ref REF] [files...]
    cnaas-yaml-check ...        (same, when installed with pip)

--new-only compares with the last commit (HEAD) and only reports problems the
change introduces, so files with old problems can still be edited:
  - formatting only counts if the committed version was formatted correctly
  - datamodel/parse problems only count if they weren't in the committed version
  - new files are checked fully

--base REF does the same for CI: files changed since the branch point with REF
(git merge-base REF HEAD) are checked against their version at that point.

Exit codes: 0 ok, 1 problems found, 2 the check itself could not run.
"""

from __future__ import annotations

import argparse
import difflib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import datamodel_loader
import ruamel.yaml
from pydantic import BaseModel, ValidationError
from yamlio import dump_str, has_document_start, yaml

YAML_SUFFIXES = (".yml", ".yaml")
EXIT_OK, EXIT_PROBLEMS, EXIT_ERROR = 0, 1, 2
MAX_DIFF_LINES = 30


@dataclass
class Problem:
    path: str
    kind: str  # "parse", "format" or "datamodel"
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.kind}: {self.message}"


def is_settings_file(path: str) -> bool:
    """Yaml files, skipping hidden files/dirs like .gitlab-ci.yml or .github/."""
    parts = PurePosixPath(path).parts
    return path.endswith(YAML_SUFFIXES) and not any(part.startswith(".") for part in parts)


def formatted(text: str) -> tuple[str | None, Any]:
    """Return (correctly formatted text, parsed data). Text is None for files
    without content (empty or only comments), which are always fine."""
    data = yaml.load(text)
    if data is None:
        return None, None
    return dump_str(data, document_start=has_document_start(text)), data


def _format_problem(path: str, text: str, expected: str) -> Problem:
    diff = list(
        difflib.unified_diff(
            text.splitlines(keepends=True),
            expected.splitlines(keepends=True),
            fromfile=f"{path} (current)",
            tofile=f"{path} (expected)",
        )
    )
    if len(diff) > MAX_DIFF_LINES:
        diff = [*diff[:MAX_DIFF_LINES], f"... {len(diff) - MAX_DIFF_LINES} more diff lines\n"]
    return Problem(path, "format", "not formatted like the CLI writes it, run with --fix\n" + "".join(diff).rstrip())


def _datamodel_problems(path: str, data: Any, model: type[BaseModel]) -> list[Problem]:
    if data is None:
        return []
    if not isinstance(data, dict):
        return [Problem(path, "datamodel", "top level must be a mapping (key: value)")]
    problems = [
        Problem(path, "datamodel", f"{key}: not a valid setting in this file (valid: {', '.join(sorted(model.model_fields))})")
        for key in data
        if key not in model.model_fields
    ]
    try:
        model.model_validate(data)
    except ValidationError as e:
        for error in e.errors():
            location = " -> ".join(str(part) for part in error["loc"]) or "top level"
            problems.append(Problem(path, "datamodel", f"{location}: {error['msg']}"))
    return problems


def check_text(path: str, text: str, model: type[BaseModel] | None) -> list[Problem]:
    """Check one file's content. model None skips datamodel validation."""
    try:
        expected, data = formatted(text)
    except ruamel.yaml.YAMLError as e:
        return [Problem(path, "parse", str(e).replace("\n", " "))]
    problems = []
    if expected is not None and expected != text:
        problems.append(_format_problem(path, text, expected))
    if model is not None:
        problems.extend(_datamodel_problems(path, data, model))
    return problems


def fix_file(path: Path) -> bool:
    """Rewrite a file with the expected formatting. Returns True if it changed."""
    text = path.read_text()
    expected, _ = formatted(text)
    if expected is None or expected == text:
        return False
    path.write_text(expected)
    return True


def new_problems(problems: list[Problem], baseline: list[Problem] | None) -> tuple[list[Problem], int]:
    """Split problems into (introduced since baseline, number already present).
    baseline None means the file is new, so everything counts."""
    if baseline is None:
        return problems, 0
    old_format = any(p.kind == "format" for p in baseline)
    old_messages = {(p.kind, p.message) for p in baseline if p.kind != "format"}
    new = [
        p
        for p in problems
        if not (p.kind == "format" and old_format) and (p.kind == "format" or (p.kind, p.message) not in old_messages)
    ]
    return new, len(problems) - len(new)


# --- command line ------------------------------------------------------------


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _git_files(cwd: Path, staged: bool) -> list[str]:
    if staged:
        output = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", cwd=cwd)
    else:
        output = _git("ls-files", "-z", cwd=cwd)
    return [f for f in output.split("\0") if f and is_settings_file(f)]


def changed_files(cwd: Path) -> list[str]:
    """Tracked yaml files that differ from HEAD (staged or not), i.e. what
    `git commit -a` would commit. All tracked files if there is no commit yet."""
    if _git_ok(cwd, "rev-parse", "--verify", "-q", "HEAD"):
        output = _git("diff", "HEAD", "--name-only", "--diff-filter=ACMR", "-z", cwd=cwd)
    else:
        output = _git("ls-files", "-z", cwd=cwd)
    return [f for f in output.split("\0") if f and is_settings_file(f)]


def _git_ok(cwd: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False).returncode == 0


@dataclass
class Result:
    problems: list[Problem]
    fixed: list[str]
    existing: int  # problems not counted because they were already in HEAD (new_only)


def check_files(
    cwd: Path,
    files: list[str],
    datamodel: datamodel_loader.Datamodel | None,
    *,
    staged: bool = False,
    new_only: bool = False,
    fix: bool = False,
    baseline_ref: str = "HEAD",
) -> Result:
    """Check files (paths relative to cwd). staged reads the git index instead of
    the working tree, new_only ignores problems already in baseline_ref, fix
    rewrites formatting problems in the working tree."""
    result = Result([], [], 0)
    for file in files:
        path = cwd / file
        try:
            text = _git("show", f":{file}", cwd=cwd) if staged else path.read_text()
        except (OSError, subprocess.CalledProcessError) as e:
            result.problems.append(Problem(file, "parse", f"could not read: {e}"))
            continue
        model = datamodel.model_for_file(file) if datamodel else None
        file_problems = check_text(file, text, model)
        if new_only and file_problems:
            try:
                baseline = check_text(file, _git("show", f"{baseline_ref}:./{file}", cwd=cwd), model)
            except subprocess.CalledProcessError:
                baseline = None  # new file, or no commits yet
            file_problems, already = new_problems(file_problems, baseline)
            result.existing += already
        if fix and any(p.kind == "format" for p in file_problems):
            if fix_file(path):
                result.fixed.append(file)
            file_problems = [p for p in file_problems if p.kind != "format"]
        result.problems.extend(file_problems)
    return result


def _load_datamodel(ref: str | None) -> datamodel_loader.Datamodel | None:
    model = datamodel_loader.load()
    if model is None and ref:
        datamodel_loader.download(ref)
        model = datamodel_loader.load()
    return model


def main(argv: list[str] | None = None, datamodel: datamodel_loader.Datamodel | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check formatting and datamodel of CNaaS settings yaml files.")
    parser.add_argument("files", nargs="*", help="files to check (default: all yaml files tracked by git)")
    parser.add_argument("--staged", action="store_true", help="check the staged version of staged files (git hook)")
    parser.add_argument("--fix", action="store_true", help="rewrite files that are not formatted correctly")
    parser.add_argument("--datamodel-ref", help="download this datamodel if none is installed, ex tags/v1.7.0")
    parser.add_argument("--no-datamodel", action="store_true", help="only check formatting")
    parser.add_argument(
        "--new-only", action="store_true", help="only report problems that are not in the last commit (HEAD)"
    )
    parser.add_argument(
        "--base",
        metavar="REF",
        help="CI: only check files changed since the branch point with REF (ex origin/main) "
        "and only report problems that were not there already",
    )
    args = parser.parse_args(argv)
    if args.base and (args.staged or args.files):
        parser.error("--base can't be combined with --staged or file arguments")

    cwd = Path.cwd()
    baseline_ref = "HEAD"
    try:
        if args.base:
            cwd = Path(_git("rev-parse", "--show-toplevel", cwd=cwd).strip())
            baseline_ref = _git("merge-base", args.base, "HEAD", cwd=cwd).strip()
            output = _git("diff", baseline_ref, "--name-only", "--diff-filter=ACMR", "-z", cwd=cwd)
            files = [f for f in output.split("\0") if f and is_settings_file(f)]
        elif args.staged or not args.files:
            cwd = Path(_git("rev-parse", "--show-toplevel", cwd=cwd).strip())
            files = _git_files(cwd, staged=args.staged)
        else:
            files = args.files
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        detail = e.stderr.strip() if isinstance(e, subprocess.CalledProcessError) and e.stderr else e
        print(f"check: could not list files with git: {detail}", file=sys.stderr)
        return EXIT_ERROR

    if datamodel is None and not args.no_datamodel:
        try:
            datamodel = _load_datamodel(args.datamodel_ref)
        except Exception as e:
            print(f"check: could not load datamodel: {e}", file=sys.stderr)
            return EXIT_ERROR
        if datamodel is None:
            print("check: no datamodel installed, only checking formatting (run get-datamodel)", file=sys.stderr)

    result = check_files(
        cwd,
        files,
        datamodel,
        staged=args.staged,
        new_only=args.new_only or bool(args.base),
        fix=args.fix,
        baseline_ref=baseline_ref,
    )
    problems, fixed, existing = result.problems, result.fixed, result.existing

    for file in fixed:
        print(f"fixed formatting: {file}" + (" (run git add to stage the fix)" if args.staged else ""))
    for problem in problems:
        print(problem)
    if existing:
        print(f"{existing} problem(s) that were already there before this change were not counted (run without --new-only/--base to see all)")
    if problems:
        print(f"\n{len(problems)} problem(s) in {len({p.path for p in problems})} file(s)")
        return EXIT_PROBLEMS
    if args.staged and fixed:
        return EXIT_PROBLEMS  # the staged content is still the unfixed version
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
