from enum import StrEnum

from pydantic import Field


class VlanOptionEnum(StrEnum):
    TAGGED = "tagged"
    UNTAGGED = "untagged"


host_schema = Field(..., description="Hostname or IP address")
vlan_id_schema_optional = Field(None, description="VLAN ID")
