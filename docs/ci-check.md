# Checking settings yaml in CI

The git pre-commit hook installed by the CLI is a local, early warning: it can
be skipped with `git commit --no-verify` and only exists where someone ran the
CLI. To make sure every change to the settings repository is checked, run the
same check in CI and require it to pass before merging.

The check (`cnaas-yaml-check`, installed together with the CLI) reports:

- **format**: the file is not formatted the way the CLI writes yaml (fixable
  with `cnaas-yaml-check --fix`)
- **datamodel**: the file does not validate against the cnaas-nms datamodel for
  its filename, or has top level keys that belong in another file
- **parse**: the file is not valid yaml

## Only new problems

Existing repositories often have some problems already. With `--base REF` the
check only looks at files changed since the branch point with `REF`, and only
fails on problems the change introduces. Problems that were already there are
counted in a note but don't fail the job. This lets you enable CI right away
and fix old problems over time.

Run without `--base` to see every problem in the repository.

## Datamodel version

`--datamodel-ref` downloads the datamodel from cnaas-nms if none is installed
yet. Use the cnaas-nms version you run in production, so the check validates
against the same rules as your NMS. Only versions with the split datamodel
(v1.9.0 and later) are supported.

Pin a tag rather than a branch like `heads/develop`, otherwise checks can start
failing when upstream changes, and a cached datamodel would never be updated.

## GitHub Actions

`.github/workflows/check-settings.yml` in the settings repository:

```yaml
name: Check settings yaml

on:
  pull_request:
  push:
    branches: [main]

env:
  DATAMODEL_REF: tags/v1.9.1  # cnaas-nms version you run
  CNAAS_YAML_CLI_DATAMODEL_DIR: ${{ github.workspace }}/.cnaas-datamodel

jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0  # --base needs the history of the target branch

      - uses: actions/setup-python@v5
        with:
          python-version: "3.14"

      - name: Install cnaas-yaml-cli
        run: pip install "cnaas_yaml_cli @ git+https://github.com/SUNET/cnaas-yaml-cli@main"

      - uses: actions/cache@v4
        with:
          path: ${{ env.CNAAS_YAML_CLI_DATAMODEL_DIR }}
          key: cnaas-datamodel-${{ env.DATAMODEL_REF }}

      - name: Check changed files
        if: github.event_name == 'pull_request'
        run: cnaas-yaml-check --datamodel-ref "$DATAMODEL_REF" --base "origin/${{ github.base_ref }}"

      - name: Check all files (report only)
        if: github.event_name == 'push'
        continue-on-error: true
        run: cnaas-yaml-check --datamodel-ref "$DATAMODEL_REF"
```

Then require the `check` job in the branch protection rules for `main`.

## GitLab CI

In `.gitlab-ci.yml` of the settings repository:

```yaml
check-settings-yaml:
  image: python:3.14  # not -slim, git is needed
  variables:
    DATAMODEL_VERSION: v1.9.1  # cnaas-nms version you run
    CNAAS_YAML_CLI_DATAMODEL_DIR: $CI_PROJECT_DIR/.cnaas-datamodel
    GIT_DEPTH: 0  # --base needs the history of the target branch
  cache:
    key: cnaas-datamodel-$DATAMODEL_VERSION
    paths:
      - .cnaas-datamodel/
  before_script:
    - pip install "cnaas_yaml_cli @ git+https://github.com/SUNET/cnaas-yaml-cli@main"
  script:
    - |
      if [ -n "$CI_MERGE_REQUEST_DIFF_BASE_SHA" ]; then
        cnaas-yaml-check --datamodel-ref "tags/$DATAMODEL_VERSION" --base "$CI_MERGE_REQUEST_DIFF_BASE_SHA"
      else
        cnaas-yaml-check --datamodel-ref "tags/$DATAMODEL_VERSION"
      fi
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      allow_failure: true  # report only, old problems may exist
```

Then enable "Pipelines must succeed" in the merge request settings.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | no (new) problems |
| 1 | problems found, listed in the output |
| 2 | the check could not run: not a git repository, unknown `--base` ref, datamodel download or load failed |

## Running it locally

The same command works in a local clone, for example before pushing a branch:

```sh
cnaas-yaml-check --base origin/main     # what CI will say about your branch
cnaas-yaml-check                        # every problem in the repository
cnaas-yaml-check --fix                  # fix all formatting problems
```

Installed with `install.sh`, the command is
`~/.cnaas_yaml_cli/bin/cnaas-yaml-check`.
