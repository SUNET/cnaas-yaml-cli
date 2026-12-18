"""Changing values in yaml settings data, independent of cmd2.

Uses the same type normalization and primary-key table as completion, so a
path that completes is also a path that can be set.

Data is modified in place; the caller decides whether to write it back.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from completion import NEW_DICT, NEW_LIST, Node, find_list_index, model_fields, normalize, primary_key_for
from pydantic import BaseModel, ValidationError
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString

Ask = Callable[[str], str]


class SettingsError(Exception):
    pass


@dataclass
class Change:
    path: tuple[str, ...]
    old: Any
    new: Any


@dataclass
class _Target:
    parent: dict | list
    key: str | int
    node: Node
    path: tuple[str, ...]


def _get(container: Any, key: str | int) -> Any:
    if isinstance(container, dict):
        return container.get(key)
    if isinstance(container, list) and isinstance(key, int) and key < len(container):
        return container[key]
    return None


def _empty(node: Node) -> CommentedMap | CommentedSeq | None:
    if node.kind in ("model", "union", "dict"):
        return CommentedMap()
    if node.kind == "list":
        return CommentedSeq()
    return None


def _describe(path: tuple[str, ...]) -> str:
    return " ".join(path) or "top level"


def lookup(data: Any, tokens: list[str]) -> tuple[Any, str | int]:
    """Find (parent, key) for tokens using only the data, no datamodel needed."""
    if not tokens:
        raise SettingsError("No setting specified")
    path: tuple[str, ...] = ()
    container = data
    for i, token in enumerate(tokens):
        if isinstance(container, dict) and token in container:
            key: str | int = token
        elif isinstance(container, list):
            index = find_list_index(container, token, primary_key_for(path))
            if index is None:
                raise SettingsError(f"No list item {token!r} in {_describe(path)}")
            key = index
        else:
            raise SettingsError(f"{token!r} not found in {_describe(path)}")
        if i == len(tokens) - 1:
            return container, key
        container = container[key]
        path = (*path, token)
    raise AssertionError("unreachable")


def get_value(data: Any, tokens: list[str]) -> Any:
    if not tokens:
        return data
    parent, key = lookup(data, tokens)
    return parent[key]


def _locate(root: type[BaseModel], data: dict, tokens: list[str]) -> _Target:
    """Walk datamodel and data together, creating missing parents along the way."""
    node = normalize(root)
    container: Any = data
    path: tuple[str, ...] = ()
    for i, token in enumerate(tokens):
        last = i == len(tokens) - 1
        if node.kind in ("model", "union"):
            fields = model_fields(node)
            if token not in fields:
                raise SettingsError(f"Unknown setting {token!r} in {_describe(path)}")
            key: str | int = token
            child_node = normalize(fields[token].annotation)
        elif node.kind == "dict":
            key, child_node = token, node.item
        elif node.kind == "list":
            child_node = node.item
            primary_key = primary_key_for(path)
            index = find_list_index(container, token, primary_key)
            if index is None:
                # digits are taken as an index that doesn't exist, not as a new key value
                if not (primary_key and child_node.kind in ("model", "union") and not last) or token.isdigit():
                    raise SettingsError(f"No list item {token!r} in {_describe(path)}")
                container.append(CommentedMap({primary_key: token}))
                index = len(container) - 1
            key = index
        else:
            raise SettingsError(f"{_describe(path)} has no settings below it")

        target = (*path, token)
        if last:
            return _Target(container, key, child_node, target)
        child = _get(container, key)
        if child is None:
            child = _empty(child_node)
            if child is None:
                raise SettingsError(f"{_describe(target)} has no settings below it")
            container[key] = child
        container, node, path = child, child_node, target
    raise SettingsError("No setting specified")


def parse_value(raw: str, node: Node) -> Any:
    """Convert command line text to the type the datamodel expects."""
    types = node.type if node.kind == "scalar" else ()
    lower = raw.lower()
    if bool in types and lower in ("true", "false"):
        return lower == "true"
    if int in types:
        try:
            return int(raw)
        except ValueError:
            pass
    if float in types:
        try:
            return float(raw)
        except ValueError:
            pass
    if any(isinstance(t, type) and issubclass(t, str) for t in types):
        return LiteralScalarString(raw) if "\n" in raw else raw
    # unknown type, guess
    if raw.removeprefix("-").isdigit():
        return int(raw)
    if lower in ("true", "false"):
        return lower == "true"
    return LiteralScalarString(raw) if "\n" in raw else raw


def _ask_field(name: str, field: Any, node: Node, ask: Ask) -> Any:
    if node.kind in ("model", "union"):
        return new_value(node, ask)
    if node.kind in ("list", "dict"):
        return _empty(node)
    description = f" - {field.description}" if field.description else ""
    return parse_value(ask(f"Enter value for {name}{description} ({node.label()}): "), node)


def new_value(node: Node, ask: Ask) -> Any:
    """Interactively build a new value for node, asking for required fields."""
    if node.kind not in ("model", "union"):
        if node.kind in ("list", "dict"):
            return _empty(node)
        return parse_value(ask(f"Enter value ({node.label()}): "), node)

    model = node.type if node.kind == "model" else node.type[0]
    values = CommentedMap()
    for name, field in model.model_fields.items():
        if field.is_required():
            values[name] = _ask_field(name, field, normalize(field.annotation), ask)
    while True:
        try:
            model.model_validate(dict(values))
            return values
        except ValidationError as e:
            retry = [
                (err["loc"][0], err["msg"])
                for err in e.errors()
                if err["loc"] and err["loc"][0] in model.model_fields
                and normalize(model.model_fields[err["loc"][0]].annotation).kind == "scalar"
            ]
            if not retry:
                return values  # not fixable field by field, let the caller's validation report it
            for name, message in retry:
                field_node = normalize(model.model_fields[name].annotation)
                values[name] = parse_value(ask(f"Invalid value for {name} ({message}), enter new value: "), field_node)


def set_value(root: type[BaseModel], data: dict, tokens: list[str], raw: str, ask: Ask) -> Change:
    """`set <tokens...> <raw>`: modify data in place and describe the change."""
    if not tokens:
        raise SettingsError("You must specify a setting to change")
    target = _locate(root, data, tokens)
    node, parent, key = target.node, target.parent, target.key
    old = copy.deepcopy(_get(parent, key))

    if raw == NEW_LIST:
        if node.kind != "list":
            raise SettingsError(f"{_describe(target.path)} is not a list")
        items = _get(parent, key)
        if not isinstance(items, list):
            items = CommentedSeq()
        items.append(new_value(node.item, ask))
        parent[key] = items
    elif raw == NEW_DICT:
        if node.kind not in ("model", "union", "dict"):
            raise SettingsError(f"{_describe(target.path)} is not a dict")
        parent[key] = new_value(node, ask)
    elif raw == "[]":
        parent[key] = CommentedSeq()
    elif node.kind == "list":
        # a single value for a list adds it, unless it is already there
        items = _get(parent, key)
        if not isinstance(items, list):
            items = CommentedSeq()
            parent[key] = items
        primary_key = primary_key_for(target.path)
        if primary_key and node.item.kind in ("model", "union"):
            if find_list_index(items, raw, primary_key) is None:
                items.append(CommentedMap({primary_key: raw}))
        elif node.item.kind in ("scalar", "any"):
            value = parse_value(raw, node.item)
            if value not in items:
                items.append(value)
        else:
            raise SettingsError(f"{_describe(target.path)} is a list, use {NEW_LIST} to add an entry")
    elif node.kind in ("model", "union", "dict"):
        raise SettingsError(f"{_describe(target.path)} has settings below it, use {NEW_DICT} to create it")
    else:
        parent[key] = parse_value(raw, node)

    return Change(target.path, old, copy.deepcopy(_get(parent, key)))


def unset_value(data: Any, tokens: list[str]) -> Change:
    """`unset <tokens...>`: remove a key or list item. Works on data only, so
    settings that are not in the datamodel can be removed too."""
    parent, key = lookup(data, tokens)
    old = copy.deepcopy(parent[key])
    del parent[key]
    return Change(tuple(tokens), old, None)
