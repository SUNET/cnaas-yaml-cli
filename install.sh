#!/bin/bash
# Install cnaas-yaml-cli for the current user:
#
#   curl -fsSL https://raw.githubusercontent.com/SUNET/cnaas-yaml-cli/main/install.sh | bash
#
# Creates a venv in ~/.cnaas_yaml_cli, installs cnaas_yaml_cli from PyPI into it
# and links the commands cnaas-yaml-cli and cnaas-yaml-check into ~/.local/bin.
# Run it again to upgrade, or to repair the venv after a python upgrade.
#
# Options (with curl: ... | bash -s -- OPTIONS):
#   --from SPEC    install SPEC instead of cnaas_yaml_cli from PyPI, ex: a local
#                  checkout or git+https://github.com/SUNET/cnaas-yaml-cli@main
#   --uninstall    remove the venv, the links and the PATH line added to the shell rc file
#
# Environment: PYTHON (default python3), CNAAS_YAML_CLI_HOME (default ~/.cnaas_yaml_cli),
# CNAAS_YAML_CLI_BIN (default ~/.local/bin)

# Everything is in functions called on the last line, so a partly downloaded
# script does nothing.

set -u

RECOMMENDED_PYTHON="3.14"
COMMANDS="cnaas-yaml-cli cnaas-yaml-check"
RC_MARKER="# added by cnaas-yaml-cli install.sh"

die() {
  echo "Error: $*" >&2
  exit 1
}

python_version() {
  "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null
}

# Warn (but continue) if python is older than the version cnaas-nms uses
check_python_version() {
  if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
    die "$PYTHON is Python $(python_version "$PYTHON"), Python 3.12 or newer is required"
  fi
  if ! "$PYTHON" -c "import sys; sys.exit(sys.version_info[:2] < tuple(map(int, '$RECOMMENDED_PYTHON'.split('.'))))"; then
    echo "Warning: $PYTHON is Python $(python_version "$PYTHON"), Python $RECOMMENDED_PYTHON or newer is recommended."
    echo "         The cnaas-nms datamodel may fail to load on older versions. Continuing anyway."
  fi
}

# The venv can be reused if its python runs and is the same version as $PYTHON
# (packages are installed per python version, a python upgrade leaves them behind)
venv_ok() {
  [ -x "$VENV/bin/python3" ] || return 1
  [ "$(python_version "$VENV/bin/python3")" = "$(python_version "$PYTHON")" ]
}

shell_rc() {
  case "$(basename "${SHELL:-bash}")" in
    zsh) echo "${ZDOTDIR:-$HOME}/.zshrc" ;;
    *) echo "$HOME/.bashrc" ;;
  esac
}

on_path() {
  case ":$PATH:" in
    *":$1:"*) return 0 ;;
    *) return 1 ;;
  esac
}

install() {
  [ "$(id -u)" != 0 ] || die "don't run this as root, it installs for the current user"
  command -v "$PYTHON" >/dev/null || die "$PYTHON not found, install Python 3.12 or newer"
  command -v git >/dev/null || echo "Warning: git not found, the CLI needs git to work with settings repositories"
  check_python_version

  if [ -d "$VENV" ] && ! venv_ok; then
    echo "Recreating $VENV (made for another python version)"
    "$PYTHON" -m venv --clear "$VENV" || die "could not create venv in $VENV"
  elif [ ! -d "$VENV" ]; then
    echo "Creating venv in $VENV"
    "$PYTHON" -m venv "$VENV" || die "could not create venv in $VENV"
  fi

  echo "Installing $SPEC"
  "$VENV/bin/python3" -m pip install -q --disable-pip-version-check --upgrade "$SPEC" || die "pip install failed"

  mkdir -p "$BIN"
  for cmd in $COMMANDS; do
    [ -x "$VENV/bin/$cmd" ] || die "$cmd missing in $VENV/bin, is $SPEC a recent enough version?"
    ln -sf "$VENV/bin/$cmd" "$BIN/$cmd"
  done
  echo "Linked $COMMANDS into $BIN"

  if ! on_path "$BIN"; then
    local rc
    rc=$(shell_rc)
    if ! grep -qF "$RC_MARKER" "$rc" 2>/dev/null; then
      printf '\nexport PATH="%s:$PATH"  %s\n' "$BIN" "$RC_MARKER" >>"$rc"
      echo "Added $BIN to PATH in $rc"
    fi
    echo "Open a new terminal (or run: export PATH=\"$BIN:\$PATH\") before using the commands."
  fi

  local version
  version=$("$VENV/bin/python3" -c 'import importlib.metadata as m; print(m.version("cnaas_yaml_cli"))')
  echo
  echo "cnaas-yaml-cli $version installed. Run cnaas-yaml-cli in your settings repository."
}

uninstall() {
  for cmd in $COMMANDS; do
    # only remove links that point into our venv
    if [ -L "$BIN/$cmd" ] && [ "$(readlink "$BIN/$cmd")" = "$VENV/bin/$cmd" ]; then
      rm "$BIN/$cmd"
    fi
  done
  for rc in "$HOME/.bashrc" "${ZDOTDIR:-$HOME}/.zshrc"; do
    if grep -qF "$RC_MARKER" "$rc" 2>/dev/null; then
      grep -vF "$RC_MARKER" "$rc" >"$rc.tmp" && cat "$rc.tmp" >"$rc" && rm "$rc.tmp"
      echo "Removed PATH line from $rc"
    fi
  done
  rm -rf "$VENV"
  echo "cnaas-yaml-cli uninstalled"
}

main() {
  PYTHON="${PYTHON:-python3}"
  VENV="${CNAAS_YAML_CLI_HOME:-$HOME/.cnaas_yaml_cli}"
  BIN="${CNAAS_YAML_CLI_BIN:-$HOME/.local/bin}"
  SPEC="cnaas_yaml_cli"
  local action=install

  while [ $# -gt 0 ]; do
    case "$1" in
      --from)
        [ $# -ge 2 ] || die "--from needs an argument"
        SPEC="$2"
        shift 2
        ;;
      --uninstall)
        action=uninstall
        shift
        ;;
      -h | --help)
        sed -n '2,/^$/p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'
        exit 0
        ;;
      *) die "unknown option $1 (try --help)" ;;
    esac
  done

  # a local directory: pip needs an absolute path or ./, and the venv is created elsewhere
  if [ -d "$SPEC" ]; then
    SPEC=$(cd "$SPEC" && pwd)
  fi

  "$action"
}

main "$@"
