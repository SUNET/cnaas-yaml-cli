"""Table-driven tests for tab completion.

Each case is (line typed so far, expected sorted completions). Lines ending
in a space mean "tab pressed after a finished word"; otherwise the last word
is the partial text being completed.

Workflow when you find a completion bug: add a row here reproducing it
first, see it fail, then fix the code.

Fixture files live in tests/fixtures/repo. The datamodel is a trimmed copy of
upstream cnaas-nms in tests/fixtures/upstream, loaded the same way as the
real one (see conftest.py).
"""

import pytest

BASE_SYSTEM_FIELDS = [
    "arista_models_32bit",
    "cli_prepend_str",
    "dhcp_relays",
    "domain_name",
    "dot1x_fail_vlan",
    "dot1x_multi_host",
    "ntp_servers",
    "port_template_options",
    "syslog_servers",
    "upgrade_post_waittime",
]
# files not in FILE_MODEL_MAP use f_root, which combines all models except groups
ROOT_FIELDS = sorted(
    [*BASE_SYSTEM_FIELDS, "interfaces", "vrfs", "extroute_static", "extroute_bgp", "vxlans"]
)
INTERFACE_FIELDS = [
    "description",
    "enabled",
    "ifclass",
    "name",
    "redundant_link",
    "tagged_vlan_list",
    "tags",
    "untagged_vlan",
]


def case(line, expected, *, bug=None):
    """bug: reason string -> mark as a known bug (xfail, strict)."""
    marks = [pytest.mark.xfail(reason=bug, strict=True)] if bug else []
    return pytest.param(line, expected, id=line.strip() or "<empty>", marks=marks)


SET_CASES = [
    # file path completion
    case("set devices/sw1/interfaces", ["devices/sw1/interfaces.yml", "devices/sw1/interfaces_veos.yml"]),
    # top level: every field in the file's model (FILE_MODEL_MAP), not only the ones in the file
    case("set global/base_system.yml ", BASE_SYSTEM_FIELDS),
    case("set global/base_system.yml n", ["ntp_servers"]),
    case("set devices/sw1/interfaces.yml ", ["interfaces"]),
    case("set global/routing.yml ", ["extroute_bgp", "extroute_static", "vrfs"]),
    case("set global/vxlans.yml ", ["vxlans"]),
    case("set global/groups.yml ", ["groups"]),
    case("set global/groups.yml groups ALL ", ["description", "name"]),
    # not in FILE_MODEL_MAP -> f_root, like cnaas-nms
    case("set devices/sw1/interfaces_veos.yml ", ROOT_FIELDS),
    # fields belonging to another file are not offered
    case("set global/base_system.yml interfaces ", []),
    # list of dicts with primary key -> complete on the key value
    case("set global/base_system.yml ntp_servers ", ["10.0.0.1", "new-list", "ntp.example.com"]),
    case("set devices/sw1/interfaces.yml interfaces ", ["Ethernet1", "Ethernet2", "Ethernet48", "new-list"]),
    case("set devices/sw1/interfaces.yml interfaces Ethernet4", ["Ethernet48"]),
    case("set devices/sw1/interfaces.yml interfaces Ethernet1 ", INTERFACE_FIELDS),
    # unknown key value: set creates the entry, so complete its fields
    case("set devices/sw1/interfaces.yml interfaces Ethernet99 ", INTERFACE_FIELDS),
    # numbers that are not an existing entry are rejected by set
    case("set global/base_system.yml ntp_servers 7 ", []),
    case("set global/routing.yml vrfs ", ["CORP", "STUDENT", "new-list"]),
    case("set global/routing.yml vrfs CORP ", ["groups", "import_route_targets", "name", "vrf_id"]),
    # nested lists of dicts with primary keys
    case("set global/routing.yml extroute_static vrfs ", ["CORP", "new-list"]),
    case("set global/routing.yml extroute_static vrfs CORP ", ["ipv4", "name"]),
    case("set global/routing.yml extroute_static vrfs CORP ipv4 ", ["0.0.0.0/0", "192.168.0.0/16", "new-list"]),
    case("set global/routing.yml extroute_bgp vrfs CORP neighbor_v4 ", ["10.1.0.1", "new-list"]),
    case(
        "set global/routing.yml extroute_bgp vrfs CORP neighbor_v4 10.1.0.1 ",
        ["bfd", "description", "peer_as", "peer_ipv4"],
    ),
    # dict of models
    case("set global/base_system.yml port_template_options ", ["ap", "printer"]),
    case("set global/base_system.yml port_template_options ap ", ["description", "groups", "vlan_config"]),
    case("set global/vxlans.yml vxlans ", ["student"]),
    case(
        "set global/vxlans.yml vxlans student ",
        ["description", "dhcp_relays", "groups", "vlan_id", "vlan_name", "vni", "vrf"],
    ),
    case("set global/vxlans.yml vxlans student dhcp_relays ", ["10.0.0.5", "new-list"]),
    # empty or missing list: only new-list, never an index that doesn't exist
    case("set devices/sw-empty/interfaces.yml interfaces ", ["new-list"]),
    case("set devices/sw-empty/base_system.yml ntp_servers ", ["new-list"]),
    case("set devices/sw-empty/base_system.yml ntp_servers n", ["new-list"]),
    # nothing follows new-list / new-dict, even after an invalid path
    case("set devices/sw-empty/base_system.yml ntp_servers 0 ", []),
    case("set devices/sw-empty/base_system.yml ntp_servers 0 new-list ", []),
    case("set devices/sw-empty/base_system.yml ntp_servers new-list ", []),
    case("set global/base_system.yml port_template_options cam new-dict ", []),
    # list of scalars without values
    case("set devices/sw1/interfaces.yml interfaces Ethernet1 tags ", ["new-list"]),
    # scalar values: docs are printed, no completions
    case("set global/base_system.yml domain_name ", []),
    case("set global/routing.yml vrfs CORP groups ", []),
    # previously broken
    case(
        "set global/base_system.yml ntp_servers 0 ",
        ["host"],
    ),
    case(
        "set global/base_system.yml syslog_servers 0 ",
        ["host", "port"],
    ),
    case(
        "set global/base_system.yml dot1x_multi_host ",
        ["false", "true"],
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass port",
        ["port_template_ap", "port_template_printer"],
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass ",
        ["custom", "downlink", "fabric", "mirror", "port_template_ap", "port_template_printer"],
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass d",
        ["downlink"],
    ),
    case(
        "set devices/sw-empty/base_system.yml ",
        BASE_SYSTEM_FIELDS,
    ),
    # enum values
    case("set global/base_system.yml port_template_options ap vlan_config ", ["tagged", "untagged"]),
    case("set global/base_system.yml port_template_options ap vlan_config u", ["untagged"]),
    # missing dict key: set creates it, so keep completing from the model
    case(
        "set global/vxlans.yml vxlans newvxlan ",
        ["description", "dhcp_relays", "groups", "vlan_id", "vlan_name", "vni", "vrf"],
    ),
    # nested model not present in the file yet
    case("set devices/sw-empty/routing.yml extroute_bgp ", ["vrfs"]),
    # new-list / new-dict are values, nothing follows them
    case("set devices/sw1/interfaces.yml interfaces new-list ", []),
    # unknown field
    case("set global/base_system.yml nonexistent ", []),
]

SHOW_CASES = [
    # show/unset only offer what exists in the file
    case("show devices/sw1/interfaces.yml ", ["interfaces"]),
    case("show devices/sw1/interfaces.yml interfaces ", ["Ethernet1", "Ethernet2", "Ethernet48"]),
    case(
        "show devices/sw1/interfaces.yml interfaces Ethernet2 ",
        ["description", "ifclass", "name", "tagged_vlan_list"],
    ),
    case("show global/vxlans.yml vxlans ", ["student"]),
    case("show global/routing.yml extroute_bgp vrfs CORP neighbor_v4 ", ["10.1.0.1"]),
    case("show global/base_system.yml ntp_servers 1 ", ["host"]),
    case("show global/base_system.yml missing ", []),
    case("show global/nofile.yml ", []),
    case(
        "unset global/base_system.yml ",
        ["domain_name", "dot1x_multi_host", "ntp_servers", "port_template_options", "syslog_servers"],
    ),
]


@pytest.mark.parametrize(("line", "expected"), SET_CASES)
def test_set_completion(complete, line, expected):
    assert complete(line).matches == expected


@pytest.mark.parametrize(("line", "expected"), SHOW_CASES)
def test_show_unset_completion(complete, line, expected):
    assert complete(line).matches == expected


def test_list_of_scalars_shows_current_values(complete):
    result = complete("set devices/sw1/interfaces.yml interfaces Ethernet2 tagged_vlan_list ")
    assert result.matches == []
    assert "0: " in result.error
    assert "100" in result.error
    assert "'200-210'" in result.error
    assert "new-list" in result.error


def test_scalar_value_prints_docs_and_type(complete):
    result = complete("set global/base_system.yml domain_name ")
    assert "Docs: domain_name: DNS domain name used by devices." in result.output
    assert "domain_name: DNS domain name" in result.output


def test_ifclass_lists_port_template_options(complete):
    result = complete("set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass ")
    assert "port_template_ap: Access point" in result.output
    assert "port_template_printer: Printer port" in result.output


def test_port_template_options_only_for_ifclass(complete):
    result = complete("set global/base_system.yml domain_name ")
    assert "port_template" not in result.output


def test_find_completes_root_fields(complete):
    assert complete("find dot1x").matches == ["dot1x_fail_vlan:", "dot1x_multi_host:"]


def test_port_template_full_option_ends_word(complete):
    result = complete("set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass port_template_a")
    assert result.matches == ["port_template_ap"]
    assert result.appends_space


def test_normal_completion_ends_word(complete):
    assert complete("set global/base_system.yml ntp").appends_space


def test_description_from_type_alias(complete):
    # cnaas-nms puts descriptions in `type` aliases, not on the field
    result = complete("set devices/sw1/interfaces.yml interfaces Ethernet1 untagged_vlan ")
    assert "untagged_vlan: VLAN ID (int)" in result.output
