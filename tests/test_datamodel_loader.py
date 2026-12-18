from pathlib import Path

import pytest
from conftest import DATAMODEL, fetch_fixture

import datamodel_loader
from datamodel_loader import DatamodelError, parse_settings_py

SETTINGS_PY = Path(__file__).parent / "fixtures" / "upstream" / "src" / "cnaas_nms" / "db" / "settings.py"


def test_parse_settings_py_reads_only_needed_parts():
    # the fixture uses py3.14-only syntax and unimportable imports elsewhere in the file
    file_models, root_bases = parse_settings_py(SETTINGS_PY.read_text())
    assert file_models == {
        "base_system.yml": "f_base_system",
        "groups.yml": "f_groups",
        "interfaces.yml": "f_interfaces",
        "routing.yml": "f_routing",
        "vxlans.yml": "f_vxlans",
    }
    assert root_bases == ["f_base_system", "f_interfaces", "f_routing", "f_vxlans"]


def test_parse_settings_py_without_map():
    with pytest.raises(DatamodelError):
        parse_settings_py("class f_root(f_a):\n    pass\n")


def test_model_for_file():
    assert DATAMODEL.model_for_file("devices/sw1/interfaces.yml").__name__ == "f_interfaces"
    assert DATAMODEL.model_for_file("global/routing.yml").__name__ == "f_routing"
    root = DATAMODEL.model_for_file("devices/sw1/interfaces_veos.yml")
    assert root is DATAMODEL.root
    assert {"interfaces", "vrfs", "vxlans", "ntp_servers"} <= set(root.model_fields)
    assert "groups" not in root.model_fields


def test_all_models_includes_groups():
    fields = {name for model in DATAMODEL.all_models() for name in model.model_fields}
    assert "groups" in fields


def test_load_missing_returns_none(tmp_path):
    assert datamodel_loader.load(tmp_path / "nothing") is None


def test_failed_download_keeps_existing(tmp_path):
    target = tmp_path / "datamodel"
    datamodel_loader.download("heads/test", target, fetch=fetch_fixture)

    def broken_fetch(url):
        if url.endswith("routing.py"):
            raise DatamodelError("404")
        return fetch_fixture(url)

    with pytest.raises(DatamodelError):
        datamodel_loader.download("heads/test", target, fetch=broken_fetch)
    assert (target / "cnaas_nms" / "db" / "settings_fields" / "routing.py").is_file()


def test_old_single_file_version_is_rejected(tmp_path):
    def old_fetch(url):
        if url.endswith("settings_fields/__init__.py"):
            raise DatamodelError("404")
        return fetch_fixture(url)

    with pytest.raises(DatamodelError):
        datamodel_loader.download("tags/v1.6.0", tmp_path / "dm", fetch=old_fetch)


def test_tests_use_temporary_datamodel():
    import cnaas_nms
    from conftest import REAL_DATAMODEL_DIR

    assert datamodel_loader.DATAMODEL_DIR != REAL_DATAMODEL_DIR
    assert Path(cnaas_nms.__file__).is_relative_to(datamodel_loader.DATAMODEL_DIR)


def test_defaults_follow_datamodel_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(datamodel_loader, "DATAMODEL_DIR", tmp_path / "dm")
    datamodel_loader.download("heads/test", fetch=fetch_fixture)
    assert (tmp_path / "dm" / "settings.py").is_file()
    assert datamodel_loader.load() is not None
