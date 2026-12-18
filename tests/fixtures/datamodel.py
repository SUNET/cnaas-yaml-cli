"""Trimmed-down copy of the CNaaS settings_fields datamodel used by the tests.

The real settings_fields.py is downloaded at runtime (and is gitignored), so
tests use this stable subset instead. It keeps the type *shapes* that the
completion code has to handle: lists of models with a primary key, nested
lists of models, Optional[List[...]], Dict[str, Model], plain scalars,
Optional scalars, bools, Unions and enums.
"""

from enum import StrEnum
from typing import Annotated, Dict, List, Optional, Union

from pydantic import BaseModel, Field


class VlanOptionEnum(StrEnum):
    TAGGED = "tagged"
    UNTAGGED = "untagged"


class f_ntp_server(BaseModel):
    host: str = Field(..., description="Hostname or IP address")


class f_syslog_server(BaseModel):
    host: str = Field(..., description="Hostname or IP address")
    port: Optional[int] = Field(None, description="TCP/UDP port")


class f_interface(BaseModel):
    name: str = Field(..., description="Interface name")
    ifclass: str = Field(..., description="Interface class")
    redundant_link: bool = True
    description: Optional[str] = Field(None, description="Interface description")
    enabled: Optional[bool] = None
    untagged_vlan: Optional[int] = Field(None, description="VLAN ID")
    tagged_vlan_list: Optional[
        List[Union[Annotated[int, Field(ge=1, le=4095)], Annotated[str, Field(description="VLAN range")]]]
    ] = None
    tags: Optional[List[str]] = None


class f_vrf(BaseModel):
    name: Optional[str] = None
    vrf_id: int = Field(..., description="VRF id")
    import_route_targets: List[str] = []
    groups: List[str] = []


class f_ipv4_static_route(BaseModel):
    destination: str = Field(..., description="Destination prefix")
    nexthop: str = Field(..., description="Nexthop address")
    name: str = "undefined"


class f_extroute_static_vrf(BaseModel):
    name: str
    ipv4: Optional[List[f_ipv4_static_route]] = None


class f_extroute_static(BaseModel):
    vrfs: List[f_extroute_static_vrf]


class f_extroute_bgp_neighbor_v4(BaseModel):
    peer_ipv4: str = Field(..., description="Peer IPv4 address")
    peer_as: int = Field(..., description="Peer AS number")
    description: str = "undefined"
    bfd: Optional[bool] = None


class f_extroute_bgp_vrf(BaseModel):
    name: str
    local_as: int = Field(..., description="Local AS number")
    neighbor_v4: List[f_extroute_bgp_neighbor_v4] = []


class f_extroute_bgp(BaseModel):
    vrfs: List[f_extroute_bgp_vrf] = []


class f_dhcp_relay(BaseModel):
    host: str = Field(..., description="Hostname or IP address")


class f_vxlan(BaseModel):
    description: Optional[str] = None
    vni: int = Field(..., description="VXLAN VNI")
    vrf: Optional[str] = None
    vlan_id: int = Field(..., description="VLAN ID")
    vlan_name: str = Field(..., description="VLAN name")
    dhcp_relays: Optional[List[f_dhcp_relay]] = None
    groups: List[str] = []


class f_port_template(BaseModel):
    description: str = ""
    vlan_config: VlanOptionEnum = VlanOptionEnum.TAGGED
    groups: Optional[List[str]] = None


class f_root(BaseModel):
    ntp_servers: List[f_ntp_server] = []
    syslog_servers: List[f_syslog_server] = []
    dhcp_relays: Optional[List[f_dhcp_relay]] = None
    interfaces: List[f_interface] = []
    vrfs: List[f_vrf] = []
    vxlans: Dict[str, f_vxlan] = {}
    extroute_static: Optional[f_extroute_static] = None
    extroute_bgp: Optional[f_extroute_bgp] = None
    dot1x_fail_vlan: Optional[int] = Field(None, description="VLAN ID")
    cli_prepend_str: str = ""
    domain_name: Optional[str] = Field(None, description="DNS domain name")
    dot1x_multi_host: bool = False
    port_template_options: Dict[str, f_port_template] = {}
    upgrade_post_waittime: Dict[str, int] = {"default": 600}
