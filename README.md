## CNaaS YAML CLI

A CLI for editing the yaml files in a CNaaS settings repository, with tab
completion and validation against the cnaas-nms datamodel.

<!-- Upload docs/demo/demo.webm by dragging it into this file in the GitHub editor
     and replace the line below with the user-attachments URL it produces. -->
https://github.com/user-attachments/assets/REPLACE-ME

- Tab completion of files, fields, list items and allowed values, with the
  documentation and type of each field
- `set`, `unset` and `show` values, `diff`, `commit` and `commit-and-push`
- Values are validated against the datamodel, and yaml files are checked for
  formatting and datamodel errors before every commit
- `cnaas-yaml-check` for checking a settings repository in CI, see
  [docs/ci-check.md](docs/ci-check.md)

Requires the cnaas-nms datamodel from v1.9.0 or later, the CLI downloads it
with `get-datamodel`.

### Install and run

Download [install.sh](install.sh) and run it in your settings repository. The
first time it creates a venv in `~/.cnaas_yaml_cli` and installs the CLI from
PyPI. Use `install.sh --upgrade` to upgrade.

Python 3.12 or newer is required, 3.14 is recommended (the version cnaas-nms
uses).

### Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest
```

The demo video is recorded with [VHS](https://github.com/charmbracelet/vhs):
`docs/demo/setup.sh` then `vhs docs/demo/demo.tape`.
