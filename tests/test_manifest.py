"""检查离线清单校验器无法验证的跨文件约束。"""

import json
import tomllib

import pytest
from conftest import load


def test_release_metadata_agrees(repo_root):
    manifest = json.loads((repo_root / "_manifest.json").read_text(encoding="utf-8"))
    project = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert manifest["version"] == project["version"]
    assert manifest["license"] == project["license"]
    assert manifest["id"] == "omsociety.flandora-adapter"


def test_sdk_registers_duplex_gateway():
    pytest.importorskip("maibot_sdk")
    plugin = load("plugin").create_plugin()
    (gateway,) = (item for item in plugin.get_components() if item["type"] == "MESSAGE_GATEWAY")
    metadata = gateway["metadata"]
    constants = load("constants")
    assert gateway["name"] == constants.FLANDORA_GATEWAY_NAME
    assert metadata["platform"] == constants.FLANDORA_PLATFORM
    assert metadata["route_type"] == "duplex"
    assert getattr(plugin, metadata["handler_name"]) == plugin.handle_flandora_gateway
