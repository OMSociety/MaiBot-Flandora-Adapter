"""配置模型测试。"""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from conftest import load

pytest.importorskip("maibot_sdk")

config_mod = load("config")


def test_user_and_group_filters_keep_scopes_separate():
    filters = config_mod.FlandoraFilterConfig(ban_user_id=["flandora:7"], ban_group_id=["88"])
    assert filters.is_user_banned("7") and not filters.is_group_banned("7")
    assert filters.is_group_banned("88") and not filters.is_user_banned("88")


@pytest.mark.parametrize("server", ["ws://10.0.0.5/onebot", "ws://10.0.0.5:7999"])
def test_server_normalizes_to_one_ws_endpoint(server):
    client = config_mod.FlandoraClientConfig(server=server)
    assert client.build_ws_uri() == "ws://10.0.0.5:7999/"


def test_server_with_conflicting_port_is_rejected():
    with pytest.raises(ValueError, match="不一致"):
        config_mod.FlandoraClientConfig(server="127.0.0.1:7999", port=8000)


def test_token_goes_into_query_string():
    client = config_mod.FlandoraClientConfig(token="a/b c")

    assert client.build_ws_uri() == "ws://127.0.0.1:7999/?access_token=a%2Fb%20c"


def test_delay_fields_fall_back_to_their_own_defaults():
    client = config_mod.FlandoraClientConfig(
        reconnect_delay_sec="bad",
        max_reconnect_delay_sec="abc",
        heartbeat_interval_sec=0,
        action_timeout_sec=-1,
    )

    assert client.reconnect_delay_sec == 5.0
    assert client.max_reconnect_delay_sec == 60.0
    assert client.heartbeat_interval_sec == 30.0
    assert client.action_timeout_sec == 15.0


def test_attachment_limit_falls_back_and_converts():
    fallback = config_mod.FlandoraClientConfig(attachment_max_mb=0)
    assert fallback.attachment_max_mb == 20

    explicit = config_mod.FlandoraClientConfig(attachment_max_mb=5)
    assert explicit.attachment_max_bytes == 5 * 1024 * 1024


def test_empty_config_version_is_rejected():
    with pytest.raises(ValueError, match="config_version"):
        config_mod.FlandoraPluginOptions(config_version="   ")


def test_validate_runtime_config_rejects_version_mismatch():
    settings = config_mod.FlandoraPluginSettings()
    recorder = Mock()
    assert settings.validate_runtime_config(recorder) is True
    settings.plugin.config_version = "0.9.0"

    assert settings.validate_runtime_config(recorder) is False
    recorder.error.assert_called_once()
    assert "配置版本不兼容" in recorder.error.call_args.args[0]
