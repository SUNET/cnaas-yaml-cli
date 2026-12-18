"""Console script entry points (see [project.scripts] in pyproject.toml).

The modules in this package import each other as top level modules (cli.py is
also run directly as a script), so the package directory has to be on sys.path.
"""

import os
import sys


def _add_package_dir() -> None:
    package_dir = os.path.dirname(os.path.abspath(__file__))
    if package_dir not in sys.path:
        sys.path.insert(0, package_dir)


def check() -> None:
    _add_package_dir()
    import check as check_module  # noqa: PLC0415 - needs the sys.path change above

    sys.exit(check_module.main())


def cli() -> None:
    _add_package_dir()
    import cli as cli_module  # noqa: PLC0415 - needs the sys.path change above

    sys.exit(cli_module.main())
