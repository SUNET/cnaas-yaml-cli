from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from cnaas_nms.db.settings_fields.shared import VlanOptionEnum, host_schema, vlan_id_schema_optional


class f_ntp_server(BaseModel):
    host: str = host_schema


class f_syslog_server(BaseModel):
    host: str = host_schema
    port: Optional[int] = Field(None, description="TCP/UDP port")


class f_dhcp_relay(BaseModel):
    host: str = host_schema


class f_port_template(BaseModel):
    description: str = ""
    vlan_config: VlanOptionEnum = VlanOptionEnum.TAGGED
    groups: Optional[List[str]] = None


class f_base_system(BaseModel):
    ntp_servers: List[f_ntp_server] = []
    syslog_servers: List[f_syslog_server] = []
    dhcp_relays: Optional[List[f_dhcp_relay]] = None
    dot1x_fail_vlan: Optional[int] = vlan_id_schema_optional
    cli_prepend_str: str = ""
    domain_name: Optional[str] = Field(None, description="DNS domain name")
    dot1x_multi_host: bool = False
    port_template_options: Dict[str, f_port_template] = {}
    upgrade_post_waittime: Dict[str, int] = {"default": 600}
    arista_models_32bit: Optional[List[str]] = None
