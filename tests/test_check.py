"""Tests for check.py: formatting and datamodel checks, and its command line."""

import os
import subprocess
import sys

import check
import pytest
from conftest import DATAMODEL, FIXTURES_DIR


def case(text, kinds, fixed=None, *, filename="global/base_system.yml", id=None):
    """kinds: expected problem kinds in order. fixed: expected text after --fix."""
    return pytest.param(filename, text, kinds, fixed, id=id)


CHECK_CASES = [
    # fine as written
    case("domain_name: x\n", [], id="clean"),
    case("", [], id="empty file"),
    case("# only a comment\n", [], id="only comments"),
    case("# header\ndomain_name: x  # trailing comment\n", [], id="comments kept"),
    case("domain_name: x\n\n\ndot1x_multi_host: true\n", [], id="blank lines kept"),
    case("domain_name: 'x'\ncli_prepend_str: \"y\"\n", [], id="quotes kept"),
    case("---\ndomain_name: x\n", [], id="document start allowed"),
    case("cli_prepend_str: " + "a" * 300 + "\n", [], id="long line not wrapped"),
    case("cli_prepend_str: |\n  line1\n  line2\n", [], id="block string"),
    case("ntp_servers:\n  - host: a\n", [], id="list indent"),
    # formatting
    case("ntp_servers:\n- host: a\n", ["format"], "ntp_servers:\n  - host: a\n", id="list not indented"),
    case("domain_name:   x\n", ["format"], "domain_name: x\n", id="extra spaces"),
    case("domain_name: x", ["format"], "domain_name: x\n", id="no final newline"),
    # inline lists/dicts are allowed (yamlio.FORCE_BLOCK_STYLE is off)...
    case("arista_models_32bit: [a, b]\n", [], id="inline list"),
    case("upgrade_post_waittime: {default: 300}\n", [], id="inline dict"),
    case("syslog_servers: [{host: a, port: 1}]\n", [], id="inline list of multi-key dicts"),
    case("arista_models_32bit: []\nport_template_options: {}\n", [], id="empty inline"),
    case("arista_models_32bit: [ a,b ]\n", ["format"], "arista_models_32bit: [a, b]\n", id="inline list spacing"),
    # ...except single-key dicts in an inline list, ruamel would write [host: a]
    case(
        "ntp_servers: [{host: a}, {host: b}]\n",
        ["format"],
        "ntp_servers:\n  - host: a\n  - host: b\n",
        id="inline list of single-key dicts",
    ),
    case("---\ndomain_name:  x\n", ["format"], "---\ndomain_name: x\n", id="document start kept on fix"),
    # parse errors
    case("domain_name: [\n", ["parse"], id="broken yaml"),
    case("domain_name: x\ndomain_name: y\n", ["parse"], id="duplicate key"),
    # datamodel
    case("interfaces: []\n", ["datamodel"], id="key belongs in another file"),
    case("dot1x_multi_host: maybe\n", ["datamodel"], id="wrong type"),
    case("ntp_servers:\n  - port: 1\n", ["datamodel"], id="missing required field"),
    case("  - a\n", ["datamodel"], id="top level list"),
    case("interfaces:\n  - name: Ethernet1\n", ["datamodel"], filename="devices/sw1/interfaces.yml", id="interfaces missing ifclass"),
    case("vxlans:\n  v1:   {vni: 1}\n", ["format", "datamodel", "datamodel"], filename="global/vxlans.yml", id="format and datamodel"),
]


@pytest.mark.parametrize(("filename", "text", "kinds", "fixed"), CHECK_CASES)
def test_check_text(filename, text, kinds, fixed, tmp_path):
    problems = check.check_text(filename, text, DATAMODEL.model_for_file(filename))
    assert [p.kind for p in problems] == kinds, "\n".join(map(str, problems))
    if fixed is not None:
        path = tmp_path / "file.yml"
        path.write_text(text)
        assert check.fix_file(path)
        assert path.read_text() == fixed
        assert not [p for p in check.check_text(filename, fixed, None) if p.kind == "format"]


def test_force_block_style(monkeypatch, tmp_path):
    import yamlio

    monkeypatch.setattr(yamlio, "FORCE_BLOCK_STYLE", True)
    text = "upgrade_post_waittime: {default: 300}\narista_models_32bit: [a, b]\n"
    assert [p.kind for p in check.check_text("base_system.yml", text, None)] == ["format"]
    path = tmp_path / "f.yml"
    path.write_text(text)
    check.fix_file(path)
    assert path.read_text() == "upgrade_post_waittime:\n  default: 300\narista_models_32bit:\n  - a\n  - b\n"


def test_format_problem_shows_diff():
    [problem] = check.check_text("x.yml", "ntp_servers:\n- host: a\n", None)
    assert "-- host: a" in problem.message
    assert "+  - host: a" in problem.message
    assert "--fix" in problem.message


def test_datamodel_problem_shows_location():
    problems = check.check_text("global/routing.yml", "vrfs:\n  - name: A\n    vrf_id: x\n", DATAMODEL.model_for_file("routing.yml"))
    assert [str(p) for p in problems] == [
        "global/routing.yml: datamodel: vrfs -> 0 -> vrf_id: Input should be a valid integer, unable to parse string as an integer"
    ]


def test_model_none_skips_datamodel():
    assert check.check_text("base_system.yml", "interfaces: []\n", None) == []


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("global/base_system.yml", True),
        ("devices/sw1/interfaces.yaml", True),
        (".gitlab-ci.yml", False),
        (".github/workflows/check.yml", False),
        ("README.md", False),
    ],
)
def test_is_settings_file(path, expected):
    assert check.is_settings_file(path) == expected


def test_all_fixture_files_pass():
    for path in sorted((FIXTURES_DIR / "repo").rglob("*.yml")):
        relpath = str(path.relative_to(FIXTURES_DIR / "repo"))
        assert check.check_text(relpath, path.read_text(), DATAMODEL.model_for_file(relpath)) == [], relpath


# --- command line ------------------------------------------------------------


GIT = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]


@pytest.fixture
def git_repo(work_repo):
    subprocess.run([*GIT, "init", "-q"], cwd=work_repo, check=True)
    subprocess.run([*GIT, "add", "-A"], cwd=work_repo, check=True)
    subprocess.run([*GIT, "commit", "-q", "-m", "fixtures"], cwd=work_repo, check=True)
    return work_repo


def run_main(capsys, *args):
    code = check.main(list(args), datamodel=DATAMODEL)
    return code, capsys.readouterr().out


def test_main_all_files_ok(git_repo, capsys):
    assert run_main(capsys) == (0, "")


def test_main_reports_problems(git_repo, capsys):
    (git_repo / "global/base_system.yml").write_text("domain_name:  x\ninterfaces: []\n")
    code, out = run_main(capsys, "global/base_system.yml")
    assert code == 1
    assert "global/base_system.yml: format:" in out
    assert "global/base_system.yml: datamodel: interfaces:" in out
    assert "2 problem(s) in 1 file(s)" in out


def test_main_fix(git_repo, capsys):
    path = git_repo / "global/base_system.yml"
    path.write_text("domain_name:  x\n")
    code, out = run_main(capsys, "--fix", "global/base_system.yml")
    assert code == 0
    assert "fixed formatting: global/base_system.yml" in out
    assert path.read_text() == "domain_name: x\n"


def test_main_fix_keeps_datamodel_problems(git_repo, capsys):
    path = git_repo / "global/base_system.yml"
    path.write_text("domain_name:  x\ninterfaces: []\n")
    code, out = run_main(capsys, "--fix", "global/base_system.yml")
    assert code == 1
    assert path.read_text() == "domain_name: x\ninterfaces: []\n"
    assert "datamodel" in out and "format" not in out.split("fixed formatting")[1]


def test_main_staged_checks_index_not_working_tree(git_repo, capsys):
    path = git_repo / "global/base_system.yml"
    path.write_text("domain_name:  bad\n")
    subprocess.run(["git", "add", "global/base_system.yml"], cwd=git_repo, check=True)
    path.write_text("domain_name: good\n")  # fixed but not staged
    code, out = run_main(capsys, "--staged")
    assert code == 1
    assert "global/base_system.yml: format:" in out


def test_main_staged_ignores_unstaged_files(git_repo, capsys):
    (git_repo / "global/base_system.yml").write_text("domain_name:  bad\n")
    assert run_main(capsys, "--staged") == (0, "")


def test_main_staged_fix_asks_to_restage(git_repo, capsys):
    path = git_repo / "global/base_system.yml"
    path.write_text("domain_name:  bad\n")
    subprocess.run(["git", "add", "global/base_system.yml"], cwd=git_repo, check=True)
    code, out = run_main(capsys, "--staged", "--fix")
    assert code == 1
    assert "run git add to stage the fix" in out
    assert path.read_text() == "domain_name: bad\n"


def test_main_skips_hidden_files(git_repo, capsys):
    (git_repo / ".gitlab-ci.yml").write_text("stages: [test]\n")
    subprocess.run(["git", "add", ".gitlab-ci.yml"], cwd=git_repo, check=True)
    assert run_main(capsys) == (0, "")


def test_main_outside_git_repo(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert check.main([], datamodel=DATAMODEL) == check.EXIT_ERROR


def test_main_runs_as_script(git_repo):
    """The git hook and CI run check.py directly with python."""
    result = subprocess.run(
        [sys.executable, str(check.__file__), "--no-datamodel"], cwd=git_repo, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr


# --- --new-only: only problems introduced since the last commit ---------------


def commit_file(repo, relpath, text):
    (repo / relpath).parent.mkdir(parents=True, exist_ok=True)
    (repo / relpath).write_text(text)
    subprocess.run([*GIT, "add", relpath], cwd=repo, check=True)
    subprocess.run([*GIT, "commit", "-q", "-m", f"add {relpath}"], cwd=repo, check=True)


def stage_file(repo, relpath, text):
    (repo / relpath).parent.mkdir(parents=True, exist_ok=True)
    (repo / relpath).write_text(text)
    subprocess.run([*GIT, "add", relpath], cwd=repo, check=True)


F = "global/base_system.yml"


@pytest.mark.parametrize(
    ("committed", "staged", "expected_code", "expected_out"),
    [
        pytest.param(
            "domain_name:   x\n",
            "domain_name:   y\n",
            0,
            ["1 problem(s) that were already there"],
            id="already misformatted file can be edited",
        ),
        pytest.param("domain_name: x\n", "domain_name:   y\n", 1, [f"{F}: format:"], id="newly misformatted"),
        pytest.param(
            "domain_name: x\ninterfaces: []\n",
            "domain_name: y\ninterfaces: []\n",
            0,
            ["1 problem(s) that were already there"],
            id="old datamodel error not counted",
        ),
        pytest.param(
            "domain_name: x\ninterfaces: []\n",
            "domain_name: y\ninterfaces: []\ndot1x_multi_host: maybe\n",
            1,
            [f"{F}: datamodel: dot1x_multi_host:", "1 problem(s) that were already there"],
            id="only new datamodel error counted",
        ),
        pytest.param("domain_name:   x\n", "domain_name:   x\ninterfaces: []\n", 1, [f"{F}: datamodel: interfaces:"], id="old format, new datamodel"),
        pytest.param("domain_name: x\n", "domain_name: [\n", 1, [f"{F}: parse:"], id="newly broken yaml"),
    ],
)
def test_new_only(git_repo, capsys, committed, staged, expected_code, expected_out):
    commit_file(git_repo, F, committed)
    stage_file(git_repo, F, staged)
    code, out = run_main(capsys, "--staged", "--new-only")
    assert code == expected_code, out
    for text in expected_out:
        assert text in out
    if expected_code == 0:
        assert f"{F}: " not in out


def test_new_only_checks_new_files_fully(git_repo, capsys):
    stage_file(git_repo, "devices/sw9/base_system.yml", "domain_name:   x\n")
    code, out = run_main(capsys, "--staged", "--new-only")
    assert code == 1
    assert "devices/sw9/base_system.yml: format:" in out


def test_new_only_without_commits(work_repo, capsys):
    subprocess.run([*GIT, "init", "-q"], cwd=work_repo, check=True)
    stage_file(work_repo, F, "domain_name:   x\n")
    code, out = run_main(capsys, "--staged", "--new-only")
    assert code == 1
    assert f"{F}: format:" in out


def test_new_only_with_file_arguments(git_repo, capsys):
    commit_file(git_repo, F, "domain_name:   x\n")
    (git_repo / F).write_text("domain_name:   y\n")
    assert run_main(capsys, "--new-only", F)[0] == 0
    assert run_main(capsys, F)[0] == 1


def test_new_problems_unit():
    fmt = check.Problem("f", "format", "diff 1")
    fmt2 = check.Problem("f", "format", "diff 2")
    dm = check.Problem("f", "datamodel", "a: bad")
    dm2 = check.Problem("f", "datamodel", "b: bad")
    assert check.new_problems([fmt, dm], None) == ([fmt, dm], 0)
    assert check.new_problems([fmt2, dm, dm2], [fmt, dm]) == ([dm2], 2)
    assert check.new_problems([fmt2], [dm]) == ([fmt2], 0)


# --- --base: CI on a branch ---------------------------------------------------


@pytest.fixture
def branch_repo(git_repo):
    """git_repo with a "main" branch and a checked out "feature" branch."""
    subprocess.run([*GIT, "branch", "-M", "main"], cwd=git_repo, check=True)
    subprocess.run([*GIT, "checkout", "-qb", "feature"], cwd=git_repo, check=True)
    return git_repo


def test_base_clean_branch(branch_repo, capsys):
    commit_file(branch_repo, F, "domain_name: changed\n")
    assert run_main(capsys, "--base", "main") == (0, "")


def test_base_new_problem(branch_repo, capsys):
    commit_file(branch_repo, F, "domain_name:   changed\n")
    code, out = run_main(capsys, "--base", "main")
    assert code == 1
    assert f"{F}: format:" in out


def test_base_ignores_problems_already_on_main(branch_repo, capsys):
    subprocess.run([*GIT, "checkout", "-q", "main"], cwd=branch_repo, check=True)
    commit_file(branch_repo, F, "domain_name:   old\n")
    subprocess.run([*GIT, "checkout", "-q", "feature"], cwd=branch_repo, check=True)
    subprocess.run([*GIT, "merge", "-q", "main"], cwd=branch_repo, check=True)
    commit_file(branch_repo, F, "domain_name:   new\n")
    code, out = run_main(capsys, "--base", "main")
    assert code == 0, out
    assert "already there" in out


def test_base_only_checks_changed_files(branch_repo, capsys):
    # a bad file committed on main before branching is not checked
    subprocess.run([*GIT, "checkout", "-q", "main"], cwd=branch_repo, check=True)
    commit_file(branch_repo, "devices/sw-empty/base_system.yml", "domain_name:   old\n")
    subprocess.run([*GIT, "checkout", "-qb", "feature2"], cwd=branch_repo, check=True)
    commit_file(branch_repo, F, "domain_name: changed\n")
    assert run_main(capsys, "--base", "main") == (0, "")


def test_base_unknown_ref(branch_repo, capsys):
    assert run_main(capsys, "--base", "nonexistent")[0] == check.EXIT_ERROR


def test_base_with_files_is_usage_error(branch_repo):
    with pytest.raises(SystemExit):
        check.main(["--base", "main", F], datamodel=DATAMODEL)


def test_console_entry_point(git_repo):
    """cnaas-yaml-check, as installed by pip, runs check.main()."""
    code = (
        "import sys; sys.argv = ['cnaas-yaml-check', '--no-datamodel']; "
        "from cnaas_yaml_cli.entry import check; check()"
    )
    src = str(FIXTURES_DIR.parent.parent / "src")
    env = {**os.environ, "PYTHONPATH": src}
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=git_repo, capture_output=True, text=True, env=env, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
