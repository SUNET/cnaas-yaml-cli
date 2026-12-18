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

### Install

```sh
curl -fsSL https://raw.githubusercontent.com/SUNET/cnaas-yaml-cli/main/install.sh | bash
```

Then run `cnaas-yaml-cli` in your settings repository. Run the same line again
to upgrade.

The installer creates a venv in `~/.cnaas_yaml_cli` and links the commands
`cnaas-yaml-cli` and `cnaas-yaml-check` into `~/.local/bin`. Only if that
directory is not on your `PATH`, it adds it in `~/.bashrc` or `~/.zshrc`. Read
[install.sh](install.sh) first if you prefer, or run it with `--uninstall` to
remove everything again. `pipx install cnaas_yaml_cli` or
`uv tool install cnaas_yaml_cli` work as well.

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
