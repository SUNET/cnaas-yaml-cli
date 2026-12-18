#!/usr/bin/env python
"""A simple cmd2 application."""
import functools
import glob
import os
import pathlib
import re
import subprocess
import urllib.request
import importlib
import importlib.metadata
from typing import Any, Optional

import cmd2
import ruamel.yaml
from cmd2 import CompletionError
from git.exc import InvalidGitRepositoryError, GitCommandError
from pydantic import ValidationError, BaseModel
from rich.console import Console
from rich.style import Style
from rich.tree import Tree
from rich.text import Text
from rich.filesize import decimal
from rich.markup import escape

import completion
import settings_edit
import datamodel_loader
import check
import githook
from settingsrepo import Settingsrepo
from yamlio import dump_str, write_file, yaml

console = Console()

try:
    DATAMODEL = datamodel_loader.load()
except Exception as e:
    console.log(f"Could not load datamodel, run get-datamodel to download it again ({e})")
    DATAMODEL = None


def model_for_file(path: str) -> Optional[type[BaseModel]]:
    """Return the root pydantic model describing the yaml file at path."""
    return DATAMODEL.model_for_file(path) if DATAMODEL else None


def all_root_models() -> list[type[BaseModel]]:
    """Return every root model, for commands that are not tied to a single file."""
    return DATAMODEL.all_models() if DATAMODEL else []


def walk_directory(directory: pathlib.Path, tree: Tree) -> None:
    """Recursively build a Tree with directory contents."""
    # Sort dirs first then by filename
    paths = sorted(
        pathlib.Path(directory).iterdir(),
        key=lambda path: (path.is_file(), path.name.lower()),
    )
    for path in paths:
        # Remove hidden files
        if path.name.startswith("."):
            continue
        if path.is_dir():
            branch = tree.add(
                f"[bold magenta]:open_file_folder: [link file://{path}]{escape(path.name)}"
            )
            walk_directory(path, branch)
        else:
            file_size = path.stat().st_size
            if file_size == 0:
                text_filename = Text(path.name, "grey50")
            else:
                text_filename = Text(path.name, "green")
            text_filename.highlight_regex(r"\..*$", "grey50")
            text_filename.stylize(f"link file://{path}")
            text_filename.append(f" ({decimal(file_size)})", "grey50")
            tree.add(text_filename)


class CnaasYamlCliApp(cmd2.Cmd):
    """A simple cmd2 application."""
    complete_cd = functools.partialmethod(cmd2.Cmd.path_complete, path_filter=os.path.isdir)

    # Hide cmd2 built-in commands that are not useful here. cmd2 only treats
    # callable do_* attributes as commands, so None removes them for this app.
    do_run_pyscript = None
    do_run_script = None
    do__relative_run_script = None
    do_shortcuts = None

    def __init__(self):
        # no @/@@ shortcuts, they run scripts
        super().__init__(multiline_commands=["multilineset"], shortcuts={"?": "help", "!": "shell"})
        self.validate_repo()
        self._set_prompt()
        if DATAMODEL is None and self.valid_repo:
            self.get_datamodel(None)

    def do_cli_set(self, statement: cmd2.Statement) -> None:
        """Change settings of the CLI itself, ex: cli_set debug true (cmd2's built-in set command, renamed since set edits yaml)"""
        return cmd2.Cmd.do_set(self, statement)

    def _set_prompt(self) -> None:
        """Set prompt so it displays the current working directory."""
        self.cwd = os.getcwd()
        color = cmd2.Color.RED
        if self.valid_repo:
            if self.repo.repo.is_dirty():
                color = cmd2.Color.BRIGHT_CYAN
            else:
                color = cmd2.Color.GREEN
            path = os.path.split(self.cwd)[-1]
        else:
            path = self.cwd
        self.prompt = cmd2.stylize(f"{path} > ", style=Style(color=color, bold=True))

    def postcmd(self, stop: bool, _line: str) -> bool:
        """Hook method executed just after a command dispatch is finished.

        :param stop: if True, the command has indicated the application should exit
        :param line: the command line text for this command
        :return: if this is True, the application will exit after this command and the postloop() will run
        """
        """Override this so prompt always displays cwd."""
        self._set_prompt()
        return stop

    def get_reporef_snippet(self, token):
        reporef_file = os.path.join(os.path.split(__file__)[0], "reporef.rst")
        if not os.path.isfile(reporef_file):
            return None
        with open(reporef_file, "r") as f:
            reporef_text = f.read()

        try:
            snippet = re.match(f".*(\n- |\\s[*] )({token}: [^-*]*)", reporef_text, re.MULTILINE | re.DOTALL).groups()[1].strip()
        except AttributeError:
            return None
        except Exception as e:
            raise e

        return snippet


    def get_port_template_options(self) -> dict[str, str]:
        global_base_system_file = os.path.join(os.getcwd(), "global", "base_system.yml")
        try:
            with open(global_base_system_file) as f:
                options = (yaml.load(f.read()) or {}).get("port_template_options") or {}
        except (OSError, ruamel.yaml.YAMLError):
            return {}
        return {name: (option or {}).get("description", "No description") for name, option in options.items()}

    def settings_complete(
            self,
            text: str,
            line: str,
            begidx: int,
            endidx: int,
            suggest_set: bool = False
    ) -> cmd2.Completions:
        """Complete yaml files: first argument is a file path, the rest a path into the yaml"""
        tokens, _ = self.tokens_for_completion(line, begidx, endidx)
        if not tokens:  # pragma: no cover
            return cmd2.Completions()
        if len(tokens) == 2:
            return self.path_complete(text, line, begidx, endidx)

        filenames = glob.glob(os.path.join(os.getcwd(), tokens[1]))
        if not filenames or not os.path.isfile(filenames[0]):
            return cmd2.Completions()
        try:
            with open(filenames[0]) as f:
                data = yaml.load(f.read())
        except ruamel.yaml.YAMLError as e:
            raise CompletionError(f"Could not parse {tokens[1]}: {e}")

        path, prefix = tokens[2:-1], tokens[-1]
        if suggest_set:
            root_model = model_for_file(filenames[0])
            if root_model is None:
                return cmd2.Completions()
            ctx = completion.Context(docs=self.get_reporef_snippet, port_template_options=self.get_port_template_options)
            result = completion.complete_settings(root_model, data, path, prefix, ctx)
        else:
            result = completion.complete_data(data, path, prefix)

        # docs are plain text, result.error is rich markup
        message = escape(result.message.strip()) if result.message else ""
        if result.error:
            raise CompletionError("\n\n".join(filter(None, [message, result.error])), apply_style=False)
        if not result.matches:
            # cmd2 drops the hint of empty results, an error is how it shows text without suggestions
            if message:
                raise CompletionError(message, apply_style=False)
            return cmd2.Completions()
        return cmd2.Completions(
            items=[cmd2.CompletionItem(match) for match in result.matches],
            hint=message,
            # partial: a common prefix like port_template_, don't end the word with a space
            allow_finalization=not result.partial,
        )

    def do_pull(self, args):
        """Perform git pull on setting repository"""
        self.repo.pull()

    def validate_repo(self, quiet=True):
        try:
            self.repo = Settingsrepo(os.getcwd())
            self.valid_repo = True
        except InvalidGitRepositoryError:
            if not quiet:
                console.log("Not a git repository")
            self.valid_repo = False
            return
        self.ensure_hook()

    def ensure_hook(self) -> None:
        """Offer/update the pre-commit hook; never stops the CLI from starting."""
        def ask(question: str) -> bool:
            return input(question).strip().lower() in ("", "y", "yes")

        try:
            message = githook.ensure_hook(pathlib.Path(self.repo.repo.working_tree_dir), ask)
        except (githook.HookError, OSError, subprocess.SubprocessError) as e:
            console.log(f"Could not install git pre-commit hook: {e}")
            return
        if message:
            console.log(message)

    def do_install_hook(self, statement: cmd2.Statement) -> None:
        """Install the git pre-commit hook that checks yaml files, also if it was declined before"""
        if not self.valid_repo:
            console.log("Not a valid git repository")
            return
        try:
            console.log(githook.install_hook(pathlib.Path(self.repo.repo.working_tree_dir)))
        except (githook.HookError, OSError, subprocess.SubprocessError) as e:
            console.log(f"Could not install git pre-commit hook: {e}")


    def do_cd(self, args):
        """Change directory"""
        if not args:
            newdir = os.path.expanduser("~")
        else:
            newdir = args
        if not os.path.isdir(newdir):
            console.log(f"{newdir} is not a directory")
        else:
            os.chdir(newdir)
            console.log(f"Changed directory to {os.getcwd()}")
        self.validate_repo(quiet=False)

    def do_initdevice(self, statement: cmd2.Statement):
        """Initialize a device by creating a directory with empty yaml files in the devices/ directory"""
        if not self.valid_repo:
            console.log("Not a valid git repository")
            return
        if not statement.argv or len(statement.argv) != 2:
            console.log("Usage: initdevice <device_hostname>")
            return
        device_hostname = statement.argv[1]
        newpath = os.path.join(self.cwd, "devices", device_hostname)
        os.mkdir(newpath)
        os.mknod(os.path.join(newpath, "interfaces.yml"))
        os.mknod(os.path.join(newpath, "routing.yml"))
        os.mknod(os.path.join(newpath, "base_system.yml"))
        empty_int = {'interfaces': []}
        write_file(os.path.join(newpath, "interfaces.yml"), empty_int)
        self.repo.repo.index.add([os.path.join(newpath, "interfaces.yml")])
        self.repo.repo.index.add([os.path.join(newpath, "routing.yml")])
        self.repo.repo.index.add([os.path.join(newpath, "base_system.yml")])

    def check_before_commit(self) -> bool | None:
        """Check yaml files that `commit -a` would commit, offer to fix formatting.

        Returns True if OK, False to abort, None to commit anyway past the hook."""
        repo_root = pathlib.Path(self.repo.repo.working_tree_dir)
        try:
            files = check.changed_files(repo_root)
            result = check.check_files(repo_root, files, DATAMODEL, new_only=True)
        except (OSError, subprocess.SubprocessError) as e:
            console.log(f"Could not check yaml files, skipping check: {e}")
            return True
        if not result.problems:
            return True

        for problem in result.problems:
            console.print(str(problem), markup=False, highlight=False)
        if any(p.kind == "format" for p in result.problems):
            fix = input("Fix formatting automatically? [Y/n] ").strip().lower()
            if fix in ("", "y", "yes"):
                result = check.check_files(repo_root, files, DATAMODEL, new_only=True, fix=True)
                for file in result.fixed:
                    console.log(f"Fixed formatting: {file}")
                if not result.problems:
                    return True
                for problem in result.problems:
                    console.print(str(problem), markup=False, highlight=False)

        console.log(f"{len(result.problems)} problem(s) in yaml files, see above")
        if input("Commit anyway? [y/N] ").strip().lower() in ("y", "yes"):
            return None
        return False

    def do_commit(self, statement: cmd2.Statement) -> None:
        """Perform git commit -am, ask for commit message. Yaml files are checked first."""
        self.commit(statement)

    def commit(self, statement: cmd2.Statement) -> bool:
        """Returns True if a commit was made. (do_* commands must not return True, cmd2 would exit.)"""
        if not self.valid_repo:
            console.log("Not a valid git repository")
            return False
        if not self.repo.repo.is_dirty():
            console.log("Working tree is clean, nothing to commit")
            return False
        checked = self.check_before_commit()
        if checked is False:
            console.log("Commit aborted")
            return False
        self.do_diff(statement)
        message = input("Enter commit message: ")
        if not message.strip():
            console.log("Empty commit message, commit aborted")
            return False
        # the pre-commit hook runs the same check; skip it if the user chose to commit anyway
        extra_args = ["--no-verify"] if checked is None else []
        try:
            with console.status("Committing changes"):
                ret = self.repo.repo.git.commit("-a", "-m", message, *extra_args)
        except GitCommandError as e:
            console.log("Commit failed:")
            console.print(f"{e.stdout}\n{e.stderr}".strip(), markup=False, highlight=False)
            return False
        print(ret)
        return True

    def do_commit_and_push(self, statement: cmd2.Statement):
        """Perform git commit and then git push"""
        if not self.commit(statement):
            return
        with console.status("Pushing changes"):
            self.repo.repo.git.push()

    def complete_find(self, text, line, begidx, endidx) -> cmd2.Completions:
        tokens, _ = self.tokens_for_completion(line, begidx, endidx)

        fields = {name for model in all_root_models() for name in model.model_fields}
        return cmd2.Completions.from_values(f"{field}:" for field in fields if field.startswith(tokens[1]))

    def do_find(self, statement: cmd2.Statement):
        """Perform a git grep on the repository"""
        if not self.valid_repo:
            console.log("Not a valid git repository")
            return
        if len(statement.argv) < 2:
            console.log("Usage: find <expression>")
            return
        expression = statement.argv[1]
        try:
            ret = self.repo.repo.git.grep(expression)
        except GitCommandError:
            console.log("No matches found")
            return
        viewed_files = []
        for line in ret.split("\n"):
            matches = re.match(f"^(?P<file>[^:]+):\\s*(?P<match>{expression}):$", line)
            if not matches:
                continue
            groups = matches.groups()
            if not groups:
                continue
            file = groups[0]
            if file in viewed_files:
                continue
            print("Exact match found in: " + " -> ".join(groups))
            self.do_show(cmd2.Statement("show" ,command="show", arg_list=[file]))
            viewed_files.append(file)
        console.log("All matches:")
        console.print(ret)

    def complete_show(self, text, line, begidx, endidx):
        return self.settings_complete(text, line, begidx, endidx)

    def complete_set(self, text, line, begidx, endidx):
        return self.settings_complete(text, line, begidx, endidx, suggest_set=True)

    def complete_multilineset(self, text, line, begidx, endidx):
        return self.settings_complete(text, line, begidx, endidx, suggest_set=True)

    def _settings_files(self, pattern: str):
        """Yield (filename, short_filename) for files matching a glob pattern."""
        for filename in sorted(glob.glob(os.path.join(os.getcwd(), pattern))):
            short_filename = filename.removeprefix(os.getcwd() + os.path.sep)
            if not os.path.isfile(filename):
                console.log(f"{short_filename} is not a file")
                continue
            yield filename, short_filename

    def _print_paged(self, text: str) -> None:
        if text.count('\n') > console.height:
            with console.pager():
                console.print(text)
        else:
            console.print(text)

    def do_show(self, statement: cmd2.Statement) -> None:
        """Usage: show [filepath] [yaml_key1] [yaml_key2] ...

        Shows yaml setting specified by filepath and yaml keys. Filepath can use globbing.
        """
        if len(statement.argv) < 2:
            console.log("Usage: show <filepath> [yaml_key1] [yaml_key2] ...")
            return
        for filename, short_filename in self._settings_files(statement.argv[1]):
            with open(filename) as f:
                text = f.read()
            console.log(f"{short_filename}:")
            if len(statement.argv) == 2:
                self._print_paged(text)
                continue
            try:
                value = settings_edit.get_value(yaml.load(text), statement.argv[2:])
            except settings_edit.SettingsError as e:
                console.log(f"{e} ({' -> '.join(statement.argv[2:])})")
                continue
            self._print_paged(dump_str(value))

    def do_unset(self, statement: cmd2.Statement) -> None:
        """Usage: unset [filepath] [yaml_key1] [yaml_key2] ...

        Removes yaml setting specified by filepath and yaml keys. Filepath can use globbing.
        """
        if len(statement.argv) < 3:
            console.log("Usage: unset <filepath> <yaml_key1> [yaml_key2] ...")
            return
        for filename, short_filename in self._settings_files(statement.argv[1]):
            with open(filename) as f:
                text = f.read()
            yaml_item = yaml.load(text)
            try:
                change = settings_edit.unset_value(yaml_item, statement.argv[2:])
            except settings_edit.SettingsError as e:
                console.log(f"{short_filename}: {e}")
                continue
            console.log(f"{short_filename}: {' -> '.join(change.path)} was removed (was: {change.old})")
            write_file(filename, yaml_item, text)

    def complete_unset(self, text, line, begidx, endidx):
        return self.settings_complete(text, line, begidx, endidx)

    @staticmethod
    def _count_errors(root_model: type[BaseModel], data: Any) -> int:
        try:
            root_model.model_validate(data)
        except ValidationError as e:
            return len(e.errors())
        return 0

    def do_set(self, statement: cmd2.Statement) -> None:
        """Usage: set [filepath] [yaml_key1] [yaml_key2] ... [value]

        Sets yaml setting specified by filepath and yaml keys to value. Filepath can use globbing.
        Use new-list as value to add a list entry, or new-dict to create a new dict entry.
        """
        if len(statement.argv) < 4:
            console.log("You must specify a setting to change")
            console.log("Usage: set <filepath> <yaml_key1> [yaml_key2] ... <value>")
            return
        tokens, raw_value = statement.argv[2:-1], statement.argv[-1]
        previous_answers: dict[str, str] = {}

        def ask(prompt: str) -> str:
            # when setting in several files (glob), offer the answer from the previous file
            previous = previous_answers.get(prompt)
            if previous is not None:
                answer = input(f"{prompt.rstrip().rstrip(':')} (Press enter to use previous input: {previous}): ")
                answer = answer or previous
            else:
                answer = input(prompt)
            previous_answers[prompt] = answer
            return answer

        for filename, short_filename in self._settings_files(statement.argv[1]):
            root_model = model_for_file(filename)
            if root_model is None:
                console.log("No datamodel loaded, run get-datamodel first")
                return
            with open(filename) as f:
                text = f.read()
            yaml_item = yaml.load(text)
            if yaml_item is None:
                yaml_item = ruamel.yaml.comments.CommentedMap()
            if not isinstance(yaml_item, dict):
                console.log(f"{short_filename}: top level is not a dict, skipping")
                continue

            pre_num_errors = self._count_errors(root_model, yaml_item)
            try:
                change = settings_edit.set_value(root_model, yaml_item, tokens, raw_value, ask)
            except settings_edit.SettingsError as e:
                console.log(f"{short_filename}: {e}")
                continue
            if change.old == change.new:
                console.log(f"{short_filename}: Value unchanged")
                continue
            post_num_errors = self._count_errors(root_model, yaml_item)
            if post_num_errors > pre_num_errors:
                try:
                    root_model.model_validate(yaml_item)
                except ValidationError as e:
                    console.log(f"Error: {e}")
                console.print("Repository syntax reference:")
                console.print("https://cnaas-nms.readthedocs.io/en/latest/reporef/index.html")
                continue_anyway = input("Syntax did not validate. Set value anyway? [y/N] ")
                if continue_anyway.lower() != "y":
                    continue
            console.log(
                f"{short_filename}: {' -> '.join(change.path)} was updated: "
                f"{change.old} -> [bold red]{change.new}[/bold red]"
            )
            write_file(filename, yaml_item, text)

    def do_multilineset(self, statement: cmd2.Statement) -> None:
        """Usage: multilineset [filepath] [yaml_key1] [yaml_key2] ... "value line 1\nvalue line 2";

        Sets yaml setting specified by filepath and yaml keys to a multi-line value, value should be enclosed in " and terminated with ;"""
        self.do_set(statement)

    def do_diff(self, statement: cmd2.Statement) -> None:
        """Perform a git diff on the repository"""
        print(self.repo.repo.git.diff("--color"))

    def do_reset(self, statement: cmd2.Statement) -> None:
        """Perform git reset --hard, removing all local changes that has not been comitted"""
        self.do_diff(statement)
        confirm_reset = input("Are you sure you want to reset and permanently destroy all local changes? [y/N] ")
        if confirm_reset.lower() != "y":
            return
        self.repo.repo.git.reset("--hard")

    def do_get_datamodel(self, statement: Optional[cmd2.Statement]) -> None:
        """Download a datamodel file from github so tab completion has something to work with"""
        self.get_datamodel(statement)

    def get_datamodel(self, statement: Optional[cmd2.Statement]) -> None:
        global DATAMODEL
        reporef_file = os.path.join(os.path.split(__file__)[0], "reporef.rst")
        if datamodel_loader.DATAMODEL_DIR.exists():
            confirm_replace = input("Datamodel exists, download again? [y/N] ")
            if confirm_replace.lower() != "y":
                return
        while True:
            get_version = input("Which version of the datamodel to get? (press enter for default: heads/develop, or type tags/v1.6.0 ex) ")
            if get_version == "":
                get_version = "heads/develop"
            try:
                with console.status("Downloading datamodel"):
                    datamodel_loader.download(get_version)
                DATAMODEL = datamodel_loader.load()
            except (urllib.error.URLError, datamodel_loader.DatamodelError) as e:
                print(f"Error downloading datamodel: {e}")
                continue
            except ImportError as e:
                print(f"Error loading datamodel, missing python package? ({e})")
                return
            print(f"Datamodel saved to {datamodel_loader.DATAMODEL_DIR}")
            try:
                url = f"https://raw.githubusercontent.com/SUNET/cnaas-nms/refs/{get_version}/docs/reporef/index.rst"
                with console.status("Downloading reporef docs"):
                    urllib.request.urlretrieve(url, reporef_file)
            except Exception:
                pass

            break

    def do_tree(self, statement: cmd2.Statement) -> None:
        """Show directory tree of current directory"""
        tree = Tree(
            f":open_file_folder: [link file://{self.cwd}]{self.cwd}",
            guide_style="grey50"
        )
        walk_directory(pathlib.Path(self.cwd), tree)
        console.print(tree)

    def do_version(self, statement: cmd2.Statement) -> None:
        """Show version"""
        try:
            print(f"cnaas-yaml-cli version {importlib.metadata.version('cnaas_yaml_cli')}")
        except Exception:
            print("cnaas-yaml-cli version unknown, package not installed via pip")




if __name__ == '__main__':
    import sys

    setattr(CnaasYamlCliApp, "do_commit-and-push", CnaasYamlCliApp.do_commit_and_push)
    del CnaasYamlCliApp.do_commit_and_push
    setattr(CnaasYamlCliApp, "do_get-datamodel", CnaasYamlCliApp.do_get_datamodel)
    del CnaasYamlCliApp.do_get_datamodel
    setattr(CnaasYamlCliApp, "do_install-hook", CnaasYamlCliApp.do_install_hook)
    del CnaasYamlCliApp.do_install_hook
    c = CnaasYamlCliApp()
    sys.exit(c.cmdloop())
