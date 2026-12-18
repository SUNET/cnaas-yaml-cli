"""Unit tests for the cmd2-independent completion module."""

import copy
from collections.abc import Mapping, Sequence
from typing import Annotated, Dict, List, Literal, Optional, Union

import completion
import pytest
from cnaas_nms.db.settings_fields import VlanOptionEnum, f_interface, f_ntp_server, f_vrf
from completion import Completion, Context, Cursor, normalize, primary_key_for, resolve
from conftest import DATAMODEL
from pydantic import Field


@pytest.mark.parametrize(
    ("annotation", "kind"),
    [
        (str, "scalar"),
        (Optional[int], "scalar"),
        (Annotated[int, Field(ge=1)], "scalar"),
        (Union[int, str], "scalar"),
        (f_vrf, "model"),
        (Optional[f_vrf], "model"),
        (Union[f_vrf, f_ntp_server], "union"),
        (List[str], "list"),
        (Optional[List[f_vrf]], "list"),
        (Dict[str, f_vrf], "dict"),
        (Sequence[str], "list"),
        (Mapping[str, int], "dict"),
        (object, "scalar"),
    ],
)
def test_normalize_kind(annotation, kind):
    assert normalize(annotation).kind == kind


def test_normalize_choices():
    assert normalize(bool).choices == ("true", "false")
    assert normalize(Optional[bool]).choices == ("true", "false")
    assert normalize(VlanOptionEnum).choices == ("tagged", "untagged")
    assert normalize(Literal["a", "b"]).choices == ("a", "b")


def test_normalize_nested():
    node = normalize(Optional[List[Union[Annotated[int, Field(ge=1)], Annotated[str, Field()]]]])
    assert node.kind == "list"
    assert node.item.kind == "scalar"
    assert node.item.type == (int, str)


def test_union_merges_fields():
    node = normalize(Union[f_vrf, f_ntp_server])
    assert {"vrf_id", "host"} <= set(completion.model_fields(node))


@pytest.mark.parametrize(
    ("path", "key"),
    [
        (("interfaces",), "name"),
        (("extroute_bgp", "vrfs", "CORP", "neighbor_v4"), "peer_ipv4"),
        (("vxlans", "student", "dhcp_relays"), "host"),
        (("vxlans",), None),
        (("interfaces", "Ethernet1"), None),
    ],
)
def test_primary_key_for(path, key):
    assert primary_key_for(path) == key


f_root = DATAMODEL.root
DATA = {"interfaces": [{"name": "Ethernet1", "ifclass": "downlink"}]}


def test_resolve_by_primary_key():
    cur = resolve(f_root, DATA, ["interfaces", "Ethernet1"])
    assert isinstance(cur, Cursor)
    assert cur.node.type is f_interface
    assert cur.data == DATA["interfaces"][0]
    assert cur.path == ("interfaces", "Ethernet1")


def test_resolve_by_index_in_primary_key_list():
    cur = resolve(f_root, DATA, ["interfaces", "0", "ifclass"])
    assert cur.data == "downlink"
    assert cur.name == "ifclass"


def test_resolve_new_primary_key_value_continues_into_item():
    cur = resolve(f_root, DATA, ["interfaces", "Ethernet9"])
    assert cur.node.type is f_interface
    assert cur.data is None


def test_resolve_missing_index_stops():
    assert resolve(f_root, DATA, ["interfaces", "5"]) == Completion([])


def test_resolve_nothing_after_new_list():
    assert resolve(f_root, {}, ["ntp_servers", "0", "new-list"]) == Completion([])


def test_resolve_none_data():
    cur = resolve(f_root, None, ["vrfs"])
    assert cur.node.kind == "list"
    assert cur.data is None


def test_complete_settings_without_context():
    assert completion.complete_settings(f_root, DATA, ["interfaces", "Ethernet1"], "if").matches == ["ifclass"]


def test_port_template_provider_single_match():
    ctx = Context(port_template_options=lambda: {"ap": "Access point"})
    result = completion.complete_settings(f_root, DATA, ["interfaces", "Ethernet1", "ifclass"], "port", ctx)
    assert result.matches == ["port_template_ap"]
    assert "port_template_ap: Access point" in result.message


def test_docs_from_context():
    ctx = Context(docs=lambda name: f"{name}: the docs")
    result = completion.complete_settings(f_root, {}, ["domain_name"], "", ctx)
    assert "Docs: domain_name: the docs" in result.message


def test_complete_data_ignores_model():
    assert completion.complete_data({"a": {"b": 1}}, ["a"], "").matches == ["b"]
    assert completion.complete_data({"a": [1, 2]}, ["a"], "").matches == ["0", "1"]
    assert completion.complete_data(None, [], "").matches == []


def _answer(prompt: str) -> str:
    """Valid answers for the questions asked when set adds a new list entry."""
    return "downlink" if "ifclass" in prompt else "1"


def _walk_completions(root, data, path, depth):
    """Yield (path, candidate) for every completion reachable from path."""
    result = completion.complete_settings(root, data, path, "")
    for candidate in result.matches:
        yield path, candidate
        if depth > 0 and candidate not in (completion.NEW_LIST, completion.NEW_DICT):
            yield from _walk_completions(root, data, [*path, candidate], depth - 1)


@pytest.mark.parametrize(
    "filename",
    [
        "global/base_system.yml",
        "global/routing.yml",
        "global/vxlans.yml",
        "global/groups.yml",
        "devices/sw1/interfaces.yml",
        "devices/sw-empty/interfaces.yml",
        "devices/sw-empty/base_system.yml",
    ],
)
def test_every_completion_is_accepted_by_set(filename):
    """Completion must only suggest things `set` accepts."""
    import cli
    import settings_edit
    from conftest import FIXTURES_DIR

    root = DATAMODEL.model_for_file(filename)
    data = cli.yaml.load((FIXTURES_DIR / "repo" / filename).read_text()) or {}
    checked = 0
    for path, candidate in _walk_completions(root, data, [], depth=5):
        scratch = copy.deepcopy(data)
        try:
            cursor = completion.resolve(root, data, path)
            is_value = isinstance(cursor, completion.Cursor) and cursor.node.kind in ("scalar", "any")
            if is_value or candidate in (completion.NEW_LIST, completion.NEW_DICT):
                settings_edit.set_value(root, scratch, path, candidate, ask=_answer)
            else:
                settings_edit._locate(root, scratch, [*path, candidate])
        except settings_edit.SettingsError as e:
            pytest.fail(f"completion offered {' '.join([*path, candidate])!r} but set says: {e}")
        checked += 1
    assert checked > 0
