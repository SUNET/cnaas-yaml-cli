from typing import List, Optional

from pydantic import BaseModel, Field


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


class f_routing(BaseModel):
    vrfs: List[f_vrf] = []
    extroute_static: Optional[f_extroute_static] = None
    extroute_bgp: Optional[f_extroute_bgp] = None
