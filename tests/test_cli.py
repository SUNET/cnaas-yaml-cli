"""Tests for CnaasYamlCliApp setup: commands, settings and startup behaviour."""

import contextlib
import io

import cli
import cmd2


def test_app_can_be_created_twice(app):
    with contextlib.redirect_stdout(io.StringIO()):
        cli.CnaasYamlCliApp()


def test_cmd2_library_class_untouched(app):
    # earlier versions deleted these from cmd2.Cmd itself
    for name in ("do_run_pyscript", "do_run_script", "do_shortcuts", "do_set"):
        assert callable(getattr(cmd2.Cmd, name))


def test_hidden_builtin_commands(app):
    commands = app.get_all_commands()
    for hidden in ("run_pyscript", "run_script", "_relative_run_script", "shortcuts"):
        assert hidden not in commands
    for kept in ("set", "cli_set", "help", "history", "quit", "shell"):
        assert kept in commands


def test_script_shortcut_removed(app):
    assert ("@", "run_script") not in app.statement_parser.shortcuts
    assert ("?", "help") in app.statement_parser.shortcuts


def test_set_is_the_yaml_set(app):
    assert app.do_set.__func__ is cli.CnaasYamlCliApp.do_set


def test_cli_set_changes_cli_settings(run, app):
    assert app.debug is False
    run("cli_set debug true")
    assert app.debug is True


def test_commands_are_not_echoed(run):
    # an old debug hook printed every command line before running it
    result = run("cli_set debug")
    assert "cli_set debug" not in result.output
