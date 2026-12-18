from enum import StrEnum

from typing import Annotated, Literal

from pydantic import Field, StringConstraints


class VlanOptionEnum(StrEnum):
    TAGGED = "tagged"
    UNTAGGED = "untagged"


host_schema = Field(..., description="Hostname or IP address")
vlan_id_schema_optional = Field(None, description="VLAN ID")


# `type` aliases like upstream (cnaas-nms v1.9+)
type BuiltInInterfaceClass = Literal["custom", "downlink", "fabric", "mirror"]

type PortTemplateInterfaceClass = Annotated[str, StringConstraints(pattern=r"^port_template_[A-Za-z0-9_]+$")]

type InterfaceClass = Annotated[
    BuiltInInterfaceClass | PortTemplateInterfaceClass,
    Field(description="Interface class: custom, downlink, fabric, mirror, or a port template"),
]

type VlanId = Annotated[int, Field(ge=1, le=4095, description="VLAN ID")]
