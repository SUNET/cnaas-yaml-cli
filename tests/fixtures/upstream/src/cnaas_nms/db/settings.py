# Trimmed copy of cnaas_nms/db/settings.py. Only FILE_MODEL_MAP and f_root are
# read (with ast); the imports below must never be executed by the CLI.
import redis  # noqa: F401
from sqlalchemy import inspect  # noqa: F401

from cnaas_nms.app_settings import api_settings, app_settings  # noqa: F401


def uses_newer_syntax():
    try:
        pass
    except KeyError, TypeError:
        pass


f_base_system = get_settings_model("f_base_system")
f_interfaces = get_settings_model("f_interfaces")
f_routing = get_settings_model("f_routing")
f_vxlans = get_settings_model("f_vxlans")


class f_root(
    f_base_system,  # type: ignore
    f_interfaces,  # type: ignore
    f_routing,  # type: ignore
    f_vxlans,  # type: ignore
):
    pass


FILE_MODEL_MAP: dict[str, type[BaseModel]] = {
    "base_system.yml": f_base_system,
    "groups.yml": f_groups,
    "interfaces.yml": f_interfaces,
    "routing.yml": f_routing,
    "vxlans.yml": f_vxlans,
}

MODEL_IF_REGEX = re.compile(r"^interfaces_(.*)\.yml$")
