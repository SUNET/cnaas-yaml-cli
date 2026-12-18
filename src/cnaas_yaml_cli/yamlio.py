"""The single YAML configuration used for reading and writing settings files.

Everything that writes yaml (set/unset) and everything that checks formatting
(check.py) must use this, so a file written by the CLI always passes the check.

Formatting rules beyond the ruamel settings:
  - inline (flow) lists and dicts like [a, b] are kept as written, unless
    FORCE_BLOCK_STYLE is set. Exception: inline lists containing single-key
    dicts ([{host: a}]) always become block style, ruamel can't write those
    back unchanged (it produces [host: a])
  - a leading "---" document start line is kept if the file had one
"""

from io import StringIO
from pathlib import Path
from typing import Any

import ruamel.yaml
from ruamel.yaml.comments import CommentedMap, CommentedSeq

DOCUMENT_START = "---\n"
# Not enforced yet: existing settings repos use inline lists in many places
FORCE_BLOCK_STYLE = False


def make_yaml() -> ruamel.yaml.YAML:
    yaml = ruamel.yaml.YAML()
    yaml.indent(sequence=4, offset=2)
    yaml.default_flow_style = False
    yaml.preserve_quotes = True
    yaml.width = 1000
    return yaml


yaml = make_yaml()


def _set_block_style(data: Any) -> None:
    if isinstance(data, (CommentedMap, CommentedSeq)):
        data.fa.set_block_style()
    for value in data.values() if isinstance(data, dict) else data if isinstance(data, list) else ():
        _set_block_style(value)


def _breaks_when_inline(data: Any) -> bool:
    return isinstance(data, CommentedSeq) and any(isinstance(item, dict) and len(item) == 1 for item in data)


def normalize_style(data: Any, force_block: bool | None = None) -> Any:
    """Switch inline (flow) lists/dicts to block style where required, see module docs."""
    if force_block if force_block is not None else FORCE_BLOCK_STYLE:
        _set_block_style(data)
        return data
    if isinstance(data, CommentedSeq) and data.fa.flow_style() and _breaks_when_inline(data):
        _set_block_style(data)
        return data
    for value in data.values() if isinstance(data, dict) else data if isinstance(data, list) else ():
        normalize_style(value, force_block=False)
    return data


def has_document_start(text: str) -> bool:
    return text.startswith(DOCUMENT_START)


def dump_str(data: Any, document_start: bool = False) -> str:
    stream = StringIO()
    yaml.dump(normalize_style(data), stream)
    return (DOCUMENT_START if document_start else "") + stream.getvalue()


def write_file(path: str | Path, data: Any, original_text: str = "") -> None:
    """Write data, keeping a "---" start line if the original file had one."""
    Path(path).write_text(dump_str(data, document_start=has_document_start(original_text)))
