#!/bin/bash
# Install (if needed) and start cnaas-yaml-cli in a venv in $CYCPATH.
#
#   install.sh            start, installing first if needed
#   install.sh --upgrade  upgrade cnaas-yaml-cli to the latest version, then start

CYCPATH="$HOME/.cnaas_yaml_cli"
VENV_PYTHON="$CYCPATH/bin/python3"
RECOMMENDED_PYTHON="3.14"

UPGRADE=0
if [ "$1" = "--upgrade" ]; then
  UPGRADE=1
fi

# Warn (but continue) if python is older than RECOMMENDED_PYTHON, the version
# required by the cnaas-nms datamodel that get-datamodel downloads.
check_python_version() {
  local python="$1"
  local version
  if ! version=$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null); then
    echo "Warning: could not determine version of $python"
    return
  fi
  if ! "$python" -c "import sys; sys.exit(sys.version_info[:2] < tuple(map(int, '$RECOMMENDED_PYTHON'.split('.'))))"; then
    echo "Warning: $python is Python $version, Python $RECOMMENDED_PYTHON or newer is recommended."
    echo "         The cnaas-nms datamodel may fail to load on older versions. Continuing anyway."
  fi
}

python_version() {
  "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null
}

# The venv is usable if its python runs, is the same version as python3 (the
# packages are installed per python version, a system python upgrade leaves
# them behind) and can import the CLI.
venv_ok() {
  [ -x "$VENV_PYTHON" ] || return 1
  [ "$(python_version "$VENV_PYTHON")" = "$(python_version python3)" ] || return 1
  "$VENV_PYTHON" -c 'import cnaas_yaml_cli, cmd2' 2>/dev/null
}

install_venv() {
  check_python_version python3
  # --clear: start from scratch, old site-packages for another python version are useless
  python3 -m venv --clear "$CYCPATH" || exit 1
  "$CYCPATH/bin/pip3" -q install cnaas_yaml_cli || exit 1
}

if [ -d "$CYCPATH" ]; then
  if ! venv_ok; then
    echo "The venv in $CYCPATH is broken or was made for another python version"
    echo "(venv: $(python_version "$VENV_PYTHON" || echo unknown), python3: $(python_version python3)), reinstalling..."
    install_venv
  elif [ "$UPGRADE" = 1 ]; then
    check_python_version "$VENV_PYTHON"
    "$CYCPATH/bin/pip3" -q install --upgrade cnaas_yaml_cli || exit 1
  fi
else
  read -p "venv $CYCPATH does not exist, create? [y/N] " -n 1 -r
  echo
  if [[ $REPLY =~ ^[Yy]$ ]]; then
    install_venv
  else
    exit 0
  fi
fi

# Find cli.py through python instead of a lib/python*/ glob, which can match
# leftovers from an older python version
CLI_PY=$("$VENV_PYTHON" -c 'import os, cnaas_yaml_cli; print(os.path.join(os.path.dirname(cnaas_yaml_cli.__file__), "cli.py"))') || exit 1
exec "$VENV_PYTHON" "$CLI_PY"
