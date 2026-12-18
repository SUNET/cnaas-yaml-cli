"""Tab completion for yaml settings files.

Nothing in here knows about cmd2 or the terminal: functions take parsed yaml
data plus the tokens typed so far, and return a Completion describing what to
offer. The cmd2 wrapper in cli.py decides how to print it.

Overview:
  normalize()   pydantic annotation -> Node (one of a few fixed kinds)
  resolve()     walk Node + data along the typed tokens -> Cursor
  PROVIDERS     list of functions, first one returning a Completion wins
"""

from __future__ import annotations

import collections.abc
import enum
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Union

from pydantic import BaseModel
from pydantic.fields import FieldInfo

NEW_LIST = "new-list"
NEW_DICT = "new-dict"
PORT_TEMPLATE_DEFAULTS = ["custom", "downlink", "fabric", "mirror"]

# Lists of dicts where items are addressed by a key value instead of an index.
# "*" matches any single token (a list item or dict key).
PRIMARY_KEYS: dict[tuple[str, ...], str] = {
    ("interfaces",): "name",
    ("extroute_bgp", "vrfs"): "name",
    ("extroute_static", "vrfs"): "name",
    ("extroute_static", "vrfs", "*", "ipv4"): "destination",
    ("extroute_static", "vrfs", "*", "ipv6"): "destination",
    ("extroute_bgp", "vrfs", "*", "neighbor_v4"): "peer_ipv4",
    ("extroute_bgp", "vrfs", "*", "neighbor_v6"): "peer_ipv6",
    ("ntp_servers",): "host",
    ("syslog_servers",): "host",
    ("radius_servers",): "host",
    ("vrfs",): "name",
    ("vxlans", "*", "dhcp_relays"): "host",
    ("groups",): "name",
}


def primary_key_for(path: tuple[str, ...]) -> str | None:
    for pattern, key in PRIMARY_KEYS.items():
        if len(pattern) == len(path) and all(p in ("*", t) for p, t in zip(pattern, path)):
            return key
    return None


# --- Types -----------------------------------------------------------------


@dataclass(frozen=True)
class Node:
    """A normalized pydantic type.

    model:  type is a BaseModel subclass
    union:  type is a tuple of BaseModel subclasses (fields are merged)
    list:   item is the element Node
    dict:   item is the value Node
    scalar: type is a tuple of python types, choices are completable values
    any:    unknown, nothing to complete
    """

    kind: Literal["model", "union", "list", "dict", "scalar", "any"]
    type: Any = None
    item: Node | None = None
    choices: tuple[str, ...] = ()

    def label(self) -> str:
        if self.kind in ("list", "dict"):
            return f"{self.kind} of {self.item.label()}"
        if self.kind == "scalar":
            return " or ".join(getattr(t, "__name__", str(t)) for t in self.type)
        if self.kind == "model":
            return self.type.__name__
        if self.kind == "union":
            return " or ".join(t.__name__ for t in self.type)
        return "unknown"


ANY = Node("any")


def normalize(annotation: Any) -> Node:
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)

    # `type X = ...` aliases (used throughout the cnaas-nms datamodel), also when subscripted
    if isinstance(annotation, typing.TypeAliasType):
        return normalize(annotation.__value__)
    if isinstance(origin, typing.TypeAliasType):
        return normalize(origin.__value__)
    if origin is typing.Annotated:
        return normalize(args[0])
    if origin in (Union, types.UnionType):
        members = [normalize(a) for a in args if a is not type(None)]
        if len(members) == 1:
            return members[0]
        models = [m.type for m in members if m.kind == "model"]
        if models:
            return Node("union", type=tuple(models))
        containers = [m for m in members if m.kind in ("list", "dict")]
        if containers:
            return containers[0]
        scalars = [m for m in members if m.kind == "scalar"]
        return Node(
            "scalar",
            type=tuple(t for m in scalars for t in m.type),
            choices=tuple(c for m in scalars for c in m.choices),
        )
    if origin in (list, set, tuple, collections.abc.Sequence, collections.abc.MutableSequence):
        return Node("list", item=normalize(args[0]) if args else ANY)
    if origin in (dict, collections.abc.Mapping, collections.abc.MutableMapping):
        return Node("dict", item=normalize(args[1]) if len(args) == 2 else ANY)
    if origin is Literal:
        return Node("scalar", type=tuple({type(a) for a in args}), choices=tuple(str(a) for a in args))
    if isinstance(annotation, type):
        if issubclass(annotation, BaseModel):
            return Node("model", type=annotation)
        if issubclass(annotation, bool):
            return Node("scalar", type=(bool,), choices=("true", "false"))
        if issubclass(annotation, enum.Enum):
            return Node("scalar", type=(annotation,), choices=tuple(str(e.value) for e in annotation))
        return Node("scalar", type=(annotation,))
    return ANY


def model_fields(node: Node) -> dict[str, FieldInfo]:
    if node.kind == "model":
        return dict(node.type.model_fields)
    if node.kind == "union":
        merged: dict[str, FieldInfo] = {}
        for model in node.type:
            merged.update(model.model_fields)
        return merged
    return {}


# --- Walking ---------------------------------------------------------------


@dataclass
class Completion:
    matches: list[str]
    message: str | None = None  # printed above the prompt
    error: str | None = None  # rich markup, shown instead of matches


@dataclass
class Cursor:
    node: Node
    data: Any  # yaml data at this position, None if not present in the file
    path: tuple[str, ...] = ()
    name: str | None = None  # closest model field name on the path
    field: FieldInfo | None = None


def find_list_index(items: list, token: str, primary_key: str | None) -> int | None:
    if primary_key:
        for i, item in enumerate(items):
            if isinstance(item, dict) and str(item.get(primary_key)) == token:
                return i
    if token.isdigit() and int(token) < len(items):
        return int(token)
    return None


def step(cur: Cursor, token: str) -> Cursor | Completion:
    path = (*cur.path, token)
    if cur.node.kind in ("model", "union"):
        fields = model_fields(cur.node)
        if token not in fields:
            return Completion([])
        data = cur.data.get(token) if isinstance(cur.data, dict) else None
        return Cursor(normalize(fields[token].annotation), data, path, token, fields[token])
    if cur.node.kind == "dict":
        # missing keys are fine: `set` creates the parent dict
        data = cur.data.get(token) if isinstance(cur.data, dict) else None
        return Cursor(cur.node.item, data, path, cur.name, cur.field)
    if cur.node.kind == "list":
        items = cur.data if isinstance(cur.data, list) else []
        primary_key = primary_key_for(cur.path)
        index = find_list_index(items, token, primary_key)
        if index is not None:
            return Cursor(cur.node.item, items[index], path, cur.name, cur.field)
        if primary_key and not token.isdigit() and cur.node.item.kind in ("model", "union"):
            # `set` creates a new entry for an unknown key value
            return Cursor(cur.node.item, None, path, cur.name, cur.field)
        return Completion([])
    return Completion([])


def resolve(root: type[BaseModel], data: Any, tokens: list[str]) -> Cursor | Completion:
    if NEW_LIST in tokens or NEW_DICT in tokens:
        return Completion([])  # these are values, nothing can follow them
    cur = Cursor(normalize(root), data if data is not None else {})
    for token in tokens:
        nxt = step(cur, token)
        if isinstance(nxt, Completion):
            return nxt
        cur = nxt
    return cur


# --- Providers -------------------------------------------------------------


@dataclass
class Context:
    """Things completion needs from the outside world."""

    docs: Callable[[str], str | None] = lambda name: None
    port_template_options: Callable[[], dict[str, str]] = dict


Provider = Callable[[Cursor, str, Context], Completion | None]


def _filter(candidates: list[str], prefix: str) -> list[str]:
    return [c for c in candidates if c.startswith(prefix)]


def _annotation_description(annotation: Any) -> str | None:
    """Description from Field(description=...) inside a (possibly aliased) Annotated type."""
    if isinstance(annotation, typing.TypeAliasType):
        return _annotation_description(annotation.__value__)
    origin = typing.get_origin(annotation)
    if isinstance(origin, typing.TypeAliasType):
        return _annotation_description(origin.__value__)
    args = typing.get_args(annotation)
    if origin is typing.Annotated:
        for meta in args[1:]:
            if isinstance(meta, FieldInfo) and meta.description:
                return meta.description
        return _annotation_description(args[0])
    if origin in (Union, types.UnionType):
        for arg in args:
            description = _annotation_description(arg)
            if description:
                return description
    return None


def field_description(field: FieldInfo | None) -> str | None:
    if field is None:
        return None
    return field.description or _annotation_description(field.annotation)


def describe(cur: Cursor, ctx: Context) -> str:
    lines = []
    if cur.name:
        snippet = ctx.docs(cur.name)
        if snippet:
            lines.append(f"Docs: {snippet}")
        description = field_description(cur.field) or "No description"
        lines.append(f"{cur.name}: {description} ({cur.node.label()})")
    return "\n" + "\n\n".join(lines) if lines else ""


def port_template_provider(cur: Cursor, prefix: str, ctx: Context) -> Completion | None:
    if cur.name != "ifclass" or cur.node.kind != "scalar":
        return None
    options = ctx.port_template_options()
    message = describe(cur, ctx)
    if options:
        message += "\n\nport_template options:\n" + "\n".join(
            f"    port_template_{name}: {description}" for name, description in options.items()
        )
    candidates = _filter(PORT_TEMPLATE_DEFAULTS + [f"port_template_{name}" for name in options], prefix)
    return Completion(candidates, message=message)


def scalar_provider(cur: Cursor, prefix: str, ctx: Context) -> Completion | None:
    if cur.node.kind not in ("scalar", "any"):
        return None
    return Completion(_filter(list(cur.node.choices), prefix), message=describe(cur, ctx))


def model_provider(cur: Cursor, prefix: str, ctx: Context) -> Completion | None:
    if cur.node.kind not in ("model", "union"):
        return None
    return Completion(_filter(list(model_fields(cur.node)), prefix))


def dict_provider(cur: Cursor, prefix: str, ctx: Context) -> Completion | None:
    if cur.node.kind != "dict":
        return None
    keys = [str(k) for k in cur.data] if isinstance(cur.data, dict) else []
    return Completion(_filter(keys, prefix))


def list_provider(cur: Cursor, prefix: str, ctx: Context) -> Completion | None:
    if cur.node.kind != "list":
        return None
    # only offer what `set` accepts: existing entries, or new-list to add one
    items = cur.data if isinstance(cur.data, list) else []
    primary_key = primary_key_for(cur.path)
    if primary_key:
        existing = [str(item[primary_key]) for item in items if isinstance(item, dict) and primary_key in item]
    else:
        existing = [str(i) for i in range(len(items))]
    if cur.node.item.kind in ("scalar", "any"):
        message = describe(cur, ctx)
        if prefix == "" and items:
            lines = ["Current values:"]
            lines += [f"{i}: [bold]{item!r}[/bold]" for i, item in enumerate(items)]
            lines.append(f"[bold]{NEW_LIST}[/bold] or a value: add a list entry")
            return Completion([], message=message, error="\n".join(lines))
        return Completion(_filter([*existing, NEW_LIST], prefix), message=message)
    return Completion(_filter([*existing, NEW_LIST], prefix))


PROVIDERS: list[Provider] = [
    port_template_provider,
    scalar_provider,
    model_provider,
    dict_provider,
    list_provider,
]


def complete_settings(
    root: type[BaseModel], data: Any, tokens: list[str], prefix: str, ctx: Context | None = None
) -> Completion:
    """Completions for `set`: walks the datamodel, using data for existing keys."""
    ctx = ctx or Context()
    cur = resolve(root, data, tokens)
    if isinstance(cur, Completion):
        return Completion(_filter(cur.matches, prefix))
    for provider in PROVIDERS:
        result = provider(cur, prefix, ctx)
        if result is not None:
            return result
    return Completion([])


def complete_data(data: Any, tokens: list[str], prefix: str) -> Completion:
    """Completions for `show`/`unset`: only what exists in the file."""
    path: tuple[str, ...] = ()
    for token in tokens:
        if isinstance(data, dict) and token in data:
            data = data[token]
        elif isinstance(data, list):
            index = find_list_index(data, token, primary_key_for(path))
            if index is None:
                return Completion([])
            data = data[index]
        else:
            return Completion([])
        path = (*path, token)

    if isinstance(data, dict):
        return Completion(_filter([str(k) for k in data], prefix))
    if isinstance(data, list):
        primary_key = primary_key_for(path)
        if primary_key:
            keys = [str(item[primary_key]) for item in data if isinstance(item, dict) and primary_key in item]
            return Completion(_filter(keys, prefix))
        return Completion(_filter([str(i) for i in range(len(data))], prefix) or ["0"])
    return Completion([])
