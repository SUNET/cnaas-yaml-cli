"""Download and load the CNaaS-NMS settings datamodel.

Upstream keeps the pydantic models in the package cnaas_nms.db.settings_fields
(one module per settings file) and the filename -> model mapping in
cnaas_nms/db/settings.py. settings.py has heavy dependencies (redis,
sqlalchemy, ...) so it is never imported: FILE_MODEL_MAP and the f_root base
classes are read from its source with ast instead.

Layout on disk, relative to DATAMODEL_DIR (which is put on sys.path):

    settings.py                               only parsed, never imported
    cnaas_nms/db/settings_fields/*.py         downloaded
    cnaas_nms/db/device.py, tools/log.py ...  small stand-ins, see STUBS
"""

from __future__ import annotations

import ast
import importlib
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

DATAMODEL_DIR = Path(os.environ.get("CNAAS_YAML_CLI_DATAMODEL_DIR") or Path(__file__).parent / "datamodel")
PACKAGE = "cnaas_nms.db.settings_fields"
BASE_URL = "https://raw.githubusercontent.com/SUNET/cnaas-nms/refs/{ref}/src/cnaas_nms/db"

# Modules outside settings_fields that the models import, replaced by
# minimal versions so we don't need the whole cnaas-nms application.
STUBS = {
    "cnaas_nms/__init__.py": "",
    "cnaas_nms/db/__init__.py": "",
    "cnaas_nms/tools/__init__.py": "",
    "cnaas_nms/db/device.py": "class Device:\n    pass\n",
    "cnaas_nms/tools/log.py": "import logging\n\n\ndef get_logger():\n    return logging.getLogger('cnaas_nms')\n",
}


class DatamodelError(Exception):
    pass


@dataclass
class Datamodel:
    file_models: dict[str, type[BaseModel]]
    root: type[BaseModel]

    def model_for_file(self, path: str) -> type[BaseModel]:
        """Model for a settings file, falls back to root like cnaas-nms does."""
        return self.file_models.get(os.path.basename(path), self.root)

    def all_models(self) -> list[type[BaseModel]]:
        return list(dict.fromkeys([*self.file_models.values(), self.root]))


def fetch_url(url: str) -> str:
    with urllib.request.urlopen(url) as response:
        return response.read().decode()


def _snippet(source: str, start_pattern: str) -> str | None:
    """Cut out one top-level statement, so the rest of the file never has to parse."""
    match = re.search(start_pattern, source, re.MULTILINE)
    if not match:
        return None
    lines = source[match.start() :].splitlines()
    end = 1
    # the statement continues on indented lines and closing brackets like "}" or "):"
    while end < len(lines) and (not lines[end] or lines[end][0].isspace() or lines[end][0] in ")]}"):
        end += 1
    return "\n".join(lines[:end])


def parse_settings_py(source: str) -> tuple[dict[str, str], list[str]]:
    """Return (FILE_MODEL_MAP as filename -> model name, f_root base class names)."""
    file_models: dict[str, str] = {}
    root_bases: list[str] = []
    snippets = [
        _snippet(source, r"^FILE_MODEL_MAP\b"),
        _snippet(source, r"^class f_root\b"),
    ]
    for snippet in filter(None, snippets):
        try:
            tree = ast.parse(snippet)
        except SyntaxError as e:
            raise DatamodelError(f"Could not parse settings.py: {e}") from e
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                if not isinstance(node.value, ast.Dict):
                    raise DatamodelError("FILE_MODEL_MAP in settings.py is not a dict literal")
                for key, value in zip(node.value.keys, node.value.values):
                    if isinstance(key, ast.Constant) and isinstance(value, ast.Name):
                        file_models[key.value] = value.id
            elif isinstance(node, ast.ClassDef):
                root_bases = [b.id for b in node.bases if isinstance(b, ast.Name)]
    if not file_models:
        raise DatamodelError("FILE_MODEL_MAP not found in settings.py")
    return file_models, root_bases


def download(ref: str, directory: Path | None = None, fetch: Callable[[str], str] = fetch_url) -> Path:
    """Download the datamodel for a git ref (ex heads/develop, tags/v1.7.0) into directory.

    The old directory is only replaced once everything has been downloaded.
    """
    directory = directory or DATAMODEL_DIR
    base = BASE_URL.format(ref=ref)
    try:
        init_source = fetch(f"{base}/settings_fields/__init__.py")
    except urllib.error.HTTPError as e:
        raise DatamodelError(f"settings_fields package not found for {ref} ({e}), only the split datamodel is supported") from e
    modules = re.findall(rf"^from {re.escape(PACKAGE)}\.(\w+) import", init_source, re.MULTILINE)
    if not modules:
        raise DatamodelError(f"No settings_fields modules found for {ref}, is it an older single-file version?")
    files = {"settings.py": fetch(f"{base}/settings.py")}
    files["cnaas_nms/db/settings_fields/__init__.py"] = init_source
    for module in modules:
        files[f"cnaas_nms/db/settings_fields/{module}.py"] = fetch(f"{base}/settings_fields/{module}.py")
    parse_settings_py(files["settings.py"])  # fail early, before replacing a working datamodel

    directory.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".datamodel-", dir=directory.parent))
    for relpath, content in {**STUBS, **files}.items():
        target = staging / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    if directory.exists():
        shutil.rmtree(directory)
    staging.rename(directory)
    return directory


def load(directory: Path | None = None) -> Datamodel | None:
    """Import a downloaded datamodel, None if nothing has been downloaded."""
    directory = directory or DATAMODEL_DIR
    settings_py = directory / "settings.py"
    if not settings_py.is_file():
        return None
    file_model_names, root_bases = parse_settings_py(settings_py.read_text())

    # drop any previously loaded version so a fresh download takes effect
    for name in [m for m in sys.modules if m == "cnaas_nms" or m.startswith("cnaas_nms.")]:
        del sys.modules[name]
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))
    module = importlib.import_module(PACKAGE)

    try:
        file_models = {filename: getattr(module, name) for filename, name in file_model_names.items()}
        bases = [getattr(module, name) for name in root_bases] or list(file_models.values())
    except AttributeError as e:
        raise DatamodelError(f"settings.py refers to a model that is missing in settings_fields: {e}") from e
    root = type("f_root", tuple(dict.fromkeys(bases)), {"__module__": __name__})
    return Datamodel(file_models=file_models, root=root)
