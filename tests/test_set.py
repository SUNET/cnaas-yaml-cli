"""Table-driven tests for the set/unset commands.

Each case runs a command against a fresh copy of tests/fixtures/repo and
compares the *whole* file afterwards with the original plus the listed
changes, so unintended edits elsewhere in the file are caught too.

Changes:
    put(path, value)     set a value (creates missing dicts)
    append(path, value)  append to a list (creates it if missing)
    delete(path)         remove a key / list item
Paths use real yaml keys and list indexes, e.g. ("interfaces", 0, "ifclass").

inputs are the answers to input() prompts, in order.
"""

import copy
import json

import check
import cli
import pytest
from conftest import FIXTURES_DIR


def put(path, value):
    return ("put", tuple(path), value)


def append(path, value):
    return ("append", tuple(path), value)


def delete(path):
    return ("delete", tuple(path), None)


def apply(data, changes):
    data = copy.deepcopy(data) if data is not None else {}
    for op, path, value in changes:
        parent = data
        for key in path[:-1]:
            if isinstance(parent, dict):
                parent = parent.setdefault(key, {})
            else:
                parent = parent[key]
        last = path[-1]
        if op == "put":
            parent[last] = value
        elif op == "append":
            parent.setdefault(last, []) if isinstance(parent, dict) else None
            parent[last].append(value)
        elif op == "delete":
            del parent[last]
    return data


def plain(data):
    """ruamel CommentedMap/Seq -> plain dict/list for comparison."""
    return json.loads(json.dumps(data))


def case(line, *changes, inputs=(), bug=None):
    marks = [pytest.mark.xfail(reason=bug, strict=True)] if bug else []
    return pytest.param(line, list(changes), list(inputs), id=line, marks=marks)


SET_CASES = [
    # scalars
    case("set global/base_system.yml domain_name example.org", put(["domain_name"], "example.org")),
    case("set global/base_system.yml domain_name 'two words'", put(["domain_name"], "two words")),
    case("set global/base_system.yml dot1x_multi_host false", put(["dot1x_multi_host"], False)),
    case("set global/base_system.yml dot1x_fail_vlan 13", put(["dot1x_fail_vlan"], 13)),
    case("set global/base_system.yml cli_prepend_str hello", put(["cli_prepend_str"], "hello")),
    # dicts
    case(
        "set global/base_system.yml port_template_options ap description AccessPoint",
        put(["port_template_options", "ap", "description"], "AccessPoint"),
    ),
    case(
        "set global/base_system.yml port_template_options cam description Camera",
        put(["port_template_options", "cam"], {"description": "Camera"}),
    ),
    case("set global/base_system.yml port_template_options cam new-dict", put(["port_template_options", "cam"], {})),
    case("set global/base_system.yml upgrade_post_waittime default 300", put(["upgrade_post_waittime"], {"default": 300})),
    case("set global/vxlans.yml vxlans student vlan_id 101", put(["vxlans", "student", "vlan_id"], 101)),
    # lists addressed by primary key
    case(
        "set global/base_system.yml ntp_servers 10.0.0.1 host 10.9.9.9",
        put(["ntp_servers", 0, "host"], "10.9.9.9"),
    ),
    case("set global/base_system.yml ntp_servers 10.0.0.9", append(["ntp_servers"], {"host": "10.0.0.9"})),
    case("set global/base_system.yml syslog_servers 10.0.0.2 port 1514", put(["syslog_servers", 0, "port"], 1514)),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 description Uplink",
        put(["interfaces", 0, "description"], "Uplink"),
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass port_template_ap",
        put(["interfaces", 0, "ifclass"], "port_template_ap"),
    ),
    case("set devices/sw1/interfaces.yml interfaces Ethernet1 untagged_vlan 100", put(["interfaces", 0, "untagged_vlan"], 100)),
    case("set devices/sw1/interfaces.yml interfaces Ethernet1 enabled false", put(["interfaces", 0, "enabled"], False)),
    case("set global/routing.yml vrfs CORP vrf_id 5", put(["vrfs", 0, "vrf_id"], 5)),
    case(
        "set global/routing.yml extroute_bgp vrfs CORP local_as 64999",
        put(["extroute_bgp", "vrfs", 0, "local_as"], 64999),
    ),
    case(
        "set global/routing.yml extroute_bgp vrfs CORP neighbor_v4 10.1.0.1 peer_as 65000",
        put(["extroute_bgp", "vrfs", 0, "neighbor_v4", 0, "peer_as"], 65000),
    ),
    case(
        "set global/routing.yml extroute_static vrfs CORP ipv4 0.0.0.0/0 nexthop 10.0.0.9",
        put(["extroute_static", "vrfs", 0, "ipv4", 0, "nexthop"], "10.0.0.9"),
    ),
    case(
        "set global/vxlans.yml vxlans student dhcp_relays 10.0.0.5 host 10.0.0.6",
        put(["vxlans", "student", "dhcp_relays", 0, "host"], "10.0.0.6"),
    ),
    # lists of scalars
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 tagged_vlan_list 300",
        put(["interfaces", 0, "tagged_vlan_list"], [300]),
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 tags new-list",
        put(["interfaces", 0, "tags"], ["foo"]),
        inputs=["foo"],
    ),
    # validation: prompt before writing something that adds errors
    case("set global/base_system.yml dot1x_fail_vlan notanumber", inputs=["n"]),
    case(
        "set global/base_system.yml dot1x_fail_vlan notanumber",
        put(["dot1x_fail_vlan"], "notanumber"),
        inputs=["y"],
    ),
    case("set global/vxlans.yml vxlans guest vni 100200", inputs=["n"]),
    case("set global/vxlans.yml vxlans guest vni 100200", put(["vxlans", "guest"], {"vni": 100200}), inputs=["y"]),
    # previously broken
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet2 tagged_vlan_list 300",
        append(["interfaces", 1, "tagged_vlan_list"], 300),
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet2 tagged_vlan_list 100",
    ),
    case(
        "set global/base_system.yml ntp_servers 0 host 10.9.9.9",
        put(["ntp_servers", 0, "host"], "10.9.9.9"),
    ),
    case(
        "set global/base_system.yml syslog_servers 10.0.0.3 port 1514",
        append(["syslog_servers"], {"host": "10.0.0.3", "port": 1514}),
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet99 ifclass downlink",
        append(["interfaces"], {"name": "Ethernet99", "ifclass": "downlink"}),
    ),
    case(
        "set global/base_system.yml ntp_servers new-list",
        append(["ntp_servers"], {"host": "10.0.0.9"}),
        inputs=["10.0.0.9"],
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces new-list",
        append(["interfaces"], {"name": "Ethernet3", "ifclass": "downlink"}),
        inputs=["Ethernet3", "downlink"],
    ),
    case(
        "set devices/sw-empty/interfaces.yml interfaces new-list",
        put(["interfaces"], [{"name": "Ethernet1", "ifclass": "downlink"}]),
        inputs=["Ethernet1", "downlink"],
    ),
    case(
        "set global/routing.yml vrfs CORP groups new-list",
        append(["vrfs", 0, "groups"], "CORE"),
        inputs=["CORE"],
    ),
    case(
        "set devices/sw-empty/base_system.yml domain_name x.org",
        put(["domain_name"], "x.org"),
    ),
    case(
        "set global/groups.yml groups ALL description Everything",
        put(["groups", 0, "description"], "Everything"),
    ),
]

UNSET_CASES = [
    case("unset global/base_system.yml domain_name", delete(["domain_name"])),
    case("unset global/base_system.yml ntp_servers 1", delete(["ntp_servers", 1])),
    case("unset devices/sw1/interfaces.yml interfaces Ethernet2 description", delete(["interfaces", 1, "description"])),
]


@pytest.mark.parametrize(("line", "changes", "inputs"), SET_CASES + UNSET_CASES)
def test_set_unset(run, work_repo, line, changes, inputs):
    filename = line.split()[1]
    before = plain(cli.yaml.load((work_repo / filename).read_text()))
    result = run(line, inputs)
    assert plain(result.read(filename)) == plain(apply(before, changes))
    # whatever the CLI writes must pass the formatting check
    assert not [p for p in check.check_text(filename, result.text(filename), None) if p.kind == "format"]


def test_set_keeps_inline_lists(run, work_repo):
    path = work_repo / "global/base_system.yml"
    path.write_text("---\nupgrade_post_waittime: {default: 300}\nntp_servers: [{host: a}]\n")
    result = run("set global/base_system.yml domain_name x")
    # inline kept, except single-key dicts in an inline list which ruamel can't write back
    assert result.text("global/base_system.yml") == (
        "---\nupgrade_post_waittime: {default: 300}\nntp_servers:\n  - host: a\ndomain_name: x\n"
    )


def test_set_keeps_comments_and_formatting(run):
    path = "global/base_system.yml"
    result = run(f"set {path} domain_name example.org")
    original = (FIXTURES_DIR / "repo" / path).read_text()
    assert "# NTP servers" in original
    assert result.text(path) == original.replace("domain_name: example.com", "domain_name: example.org")


def test_set_reports_change(run):
    result = run("set global/base_system.yml domain_name example.org")
    assert "example.com" in result.output
    assert "example.org" in result.output


def test_set_unchanged_value(run):
    result = run("set global/base_system.yml domain_name example.com")
    assert "Value unchanged" in result.output


def test_set_without_setting(run):
    result = run("set global/base_system.yml")
    assert "You must specify a setting to change" in result.output


def test_set_glob_applies_to_all_matches(run):
    # sw-empty has no Ethernet1: creating it fails validation (no ifclass), answer no
    result = run("set devices/*/interfaces.yml interfaces Ethernet1 description Uplink", inputs=["n"])
    assert result.read("devices/sw1/interfaces.yml")["interfaces"][0]["description"] == "Uplink"
    assert result.read("devices/sw-empty/interfaces.yml") == {"interfaces": []}


def test_set_string_field_keeps_digits_as_string(run):
    result = run("set devices/sw1/interfaces.yml interfaces Ethernet1 description 123")
    assert result.read("devices/sw1/interfaces.yml")["interfaces"][0]["description"] == "123"


def test_set_multiline_value_uses_block_style(run):
    result = run("set devices/sw1/interfaces.yml interfaces Ethernet1 description 'line1\nline2'")
    assert "description: |-\n      line1\n      line2" in result.text("devices/sw1/interfaces.yml")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("set global/base_system.yml nonexistent 1", "Unknown setting 'nonexistent'"),
        ("set global/base_system.yml interfaces Ethernet1 ifclass downlink", "Unknown setting 'interfaces'"),
        ("set global/base_system.yml ntp_servers 5 host x", "No list item '5'"),
        ("set global/base_system.yml domain_name x y", "has no settings below it"),
        ("set global/base_system.yml port_template_options ap x", "use new-dict"),
        ("set global/base_system.yml domain_name new-list", "is not a list"),
    ],
)
def test_set_errors_leave_file_untouched(run, work_repo, line, message):
    filename = line.split()[1]
    before = (work_repo / filename).read_text()
    result = run(line)
    assert message in result.output
    assert (work_repo / filename).read_text() == before


def test_new_list_prompts_for_required_fields(run):
    result = run("set devices/sw1/interfaces.yml interfaces new-list", inputs=["Ethernet3", "downlink"])
    assert len(result.prompts) == 2
    assert result.prompts[0].startswith("Enter value for name - Interface name")
    assert result.prompts[1].startswith("Enter value for ifclass")


def test_new_list_reasks_invalid_value(run):
    result = run("set global/routing.yml vrfs new-list", inputs=["notanumber", "7"])
    assert result.prompts[1].startswith("Invalid value for vrf_id")
    assert result.read("global/routing.yml")["vrfs"][-1] == {"vrf_id": 7}


def test_glob_offers_previous_answer(run):
    result = run("set devices/*/interfaces.yml interfaces new-list", inputs=["Ethernet7", "downlink", "", ""])
    assert "previous input: Ethernet7" in result.prompts[2]
    for path in ["devices/sw1/interfaces.yml", "devices/sw-empty/interfaces.yml"]:
        assert result.read(path)["interfaces"][-1] == {"name": "Ethernet7", "ifclass": "downlink"}


def test_unset_works_for_keys_outside_the_datamodel(run, work_repo):
    path = work_repo / "global/base_system.yml"
    path.write_text(path.read_text() + "old_setting: 1\n")
    result = run("unset global/base_system.yml old_setting")
    assert "old_setting" not in result.read("global/base_system.yml")


def test_unset_missing_key(run, work_repo):
    before = (work_repo / "global/base_system.yml").read_text()
    result = run("unset global/base_system.yml nonexistent")
    assert "'nonexistent' not found" in result.output
    assert (work_repo / "global/base_system.yml").read_text() == before


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("show global/base_system.yml domain_name", "example.com"),
        ("show devices/sw1/interfaces.yml interfaces Ethernet2 tagged_vlan_list", "  - 100\n  - 200-210"),
        ("show global/routing.yml extroute_bgp vrfs CORP neighbor_v4 10.1.0.1 peer_as", "64513"),
        ("show global/base_system.yml ntp_servers 1", "host: ntp.example.com"),
        ("show global/base_system.yml nonexistent", "'nonexistent' not found"),
        ("show global/base_system.yml", "# NTP servers"),
    ],
)
def test_show(run, line, expected):
    assert expected in run(line).output
