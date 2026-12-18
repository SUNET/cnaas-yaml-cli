#!/bin/bash

CYCPATH="$HOME/.cnaas_yaml_cli"
RECOMMENDED_PYTHON="3.14"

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

# if directory .cnaas_yaml_cli exists
if [ -d "$CYCPATH" ]; then
  check_python_version "$CYCPATH/bin/python3"
  "$CYCPATH/bin/python3" -m venv --upgrade "$CYCPATH"
else
  # ask to continue y/n, save in variable REPLY
  read -p "venv $CYCPATH does not exist, create? [y/N] " -n 1 -r
  echo
  if [[ $REPLY =~ ^[Yy]$ ]]; then
    check_python_version python3
    python3 -m venv "$CYCPATH"
    "$CYCPATH/bin/pip3" -q install cnaas_yaml_cli
  fi
fi

"$CYCPATH/bin/python3" "$CYCPATH"/lib/python*/site-packages/cnaas_yaml_cli/cli.py
