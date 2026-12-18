"""Table-driven tests for tab completion.

Each case is (line typed so far, expected sorted completions). Lines ending
in a space mean "tab pressed after a finished word"; otherwise the last word
is the partial text being completed.

Workflow when you find a completion bug: add a row here reproducing it
first, see it fail, then fix the code.

Fixture files live in tests/fixtures/repo, the datamodel in
tests/fixtures/datamodel.py.
"""

import pytest

ROOT_FIELDS = [
    "cli_prepend_str",
    "dhcp_relays",
    "domain_name",
    "dot1x_fail_vlan",
    "dot1x_multi_host",
    "extroute_bgp",
    "extroute_static",
    "interfaces",
    "ntp_servers",
    "port_template_options",
    "syslog_servers",
    "upgrade_post_waittime",
    "vrfs",
    "vxlans",
]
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
    case("set devices/sw1/", ["devices/sw1/interfaces.yml"]),
    # top level: offers every field in the model, not only the ones in the file
    case("set global/base_system.yml ", ROOT_FIELDS),
    case("set global/base_system.yml n", ["ntp_servers"]),
    case("set devices/sw1/interfaces.yml ", ROOT_FIELDS),
    # list of dicts with primary key -> complete on the key value
    case("set global/base_system.yml ntp_servers ", ["10.0.0.1", "ntp.example.com"]),
    case("set devices/sw1/interfaces.yml interfaces ", ["Ethernet1", "Ethernet2", "Ethernet48"]),
    case("set devices/sw1/interfaces.yml interfaces Ethernet4", ["Ethernet48"]),
    case("set devices/sw1/interfaces.yml interfaces Ethernet1 ", INTERFACE_FIELDS),
    case("set devices/sw1/interfaces.yml interfaces Ethernet99 ", ["new-list"]),
    case("set global/vrfs.yml vrfs ", ["CORP", "STUDENT"]),
    case("set global/vrfs.yml vrfs CORP ", ["groups", "import_route_targets", "name", "vrf_id"]),
    # nested lists of dicts with primary keys
    case("set global/routing.yml extroute_static vrfs ", ["CORP"]),
    case("set global/routing.yml extroute_static vrfs CORP ", ["ipv4", "name"]),
    case("set global/routing.yml extroute_static vrfs CORP ipv4 ", ["0.0.0.0/0", "192.168.0.0/16"]),
    case("set global/routing.yml extroute_bgp vrfs CORP neighbor_v4 ", ["10.1.0.1"]),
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
    case("set global/vxlans.yml vxlans student dhcp_relays ", ["10.0.0.5"]),
    # empty list in file
    case("set devices/sw-empty/interfaces.yml interfaces ", ["0"]),
    # scalar values: docs are printed, no completions
    case("set global/base_system.yml domain_name ", []),
    case("set global/vrfs.yml vrfs CORP groups ", []),
    # --- known bugs: expected values are the desired behaviour ---
    case(
        "set global/base_system.yml ntp_servers 0 ",
        ["host"],
        bug="numeric index into a primary-key list returns new-list instead of fields",
    ),
    case(
        "set global/base_system.yml syslog_servers 0 ",
        ["host", "port"],
        bug="numeric index into a primary-key list returns new-list instead of fields",
    ),
    case(
        "set global/base_system.yml dot1x_multi_host ",
        ["false", "true"],
        bug="bool fields should complete true/false",
    ),
    case(
        "set devices/sw1/interfaces.yml interfaces Ethernet1 ifclass port",
        ["port_template_"],
        bug="partial 'port' does not match port_template_* options",
    ),
    case(
        "set devices/sw-empty/base_system.yml ",
        ROOT_FIELDS,
        bug="empty yaml file loads as None and crashes f_root(**None)",
    ),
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


@pytest.mark.xfail(reason="port_template options are printed for every scalar field, not just ifclass", strict=True)
def test_port_template_options_only_for_ifclass(complete):
    result = complete("set global/base_system.yml domain_name ")
    assert "port_template" not in result.output
