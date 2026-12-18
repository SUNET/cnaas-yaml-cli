from typing import Annotated, List, Optional, Union

from pydantic import BaseModel, Field

from cnaas_nms.db.settings_fields.shared import vlan_id_schema_optional


class f_interface(BaseModel):
    name: str = Field(..., description="Interface name")
    ifclass: str = Field(..., description="Interface class")
    redundant_link: bool = True
    description: Optional[str] = Field(None, description="Interface description")
    enabled: Optional[bool] = None
    untagged_vlan: Optional[int] = vlan_id_schema_optional
    tagged_vlan_list: Optional[
        List[Union[Annotated[int, Field(ge=1, le=4095)], Annotated[str, Field(description="VLAN range")]]]
    ] = None
    tags: Optional[List[str]] = None


class f_interfaces(BaseModel):
    interfaces: List[f_interface] = []
