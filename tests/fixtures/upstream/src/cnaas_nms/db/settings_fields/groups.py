from typing import List, Optional

from pydantic import BaseModel

from cnaas_nms.db.device import Device


class f_group(BaseModel):
    name: str
    description: Optional[str] = None

    def matches(self, device: Device) -> bool:
        return False


class f_groups(BaseModel):
    groups: List[f_group] = []
