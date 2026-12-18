from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from cnaas_nms.db.settings_fields.base_system import f_dhcp_relay
from cnaas_nms.tools.log import get_logger


class f_vxlan(BaseModel):
    description: Optional[str] = None
    vni: int = Field(..., description="VXLAN VNI")
    vrf: Optional[str] = None
    vlan_id: int = Field(..., description="VLAN ID")
    vlan_name: str = Field(..., description="VLAN name")
    dhcp_relays: Optional[List[f_dhcp_relay]] = None
    groups: List[str] = []

    def log(self):
        get_logger().info(self.vlan_name)


class f_vxlans(BaseModel):
    vxlans: Dict[str, f_vxlan] = {}
