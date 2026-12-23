"""使用真实 SDK、配置和运行时，只隔离网络和宿主 RPC。"""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from conftest import load

sdk = pytest.importorskip("maibot_sdk")
plugin_mod = load("plugin")
services = load("services")


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    transport = load("transport").FlandoraTransport
    monkeypatch.setattr(transport, "start", Mock())
    monkeypatch.setattr(transport, "stop", AsyncMock())
    monkeypatch.setattr(transport, "connected", True)
    instance = plugin_mod.create_plugin()
    instance._set_context(
        sdk.PluginContext(
            plugin_id="omsociety.flandora-adapter",
            rpc_call=None,
            paths=sdk.PluginPaths(data_dir=tmp_path / "data", runtime_dir=tmp_path / "runtime"),
        )
    )
    return instance


@pytest.fixture
def message():
    return {
        "message_id": "1",
        "platform": "wechat",
        "message_info": {"group_info": {"group_id": "88"}},
        "raw_message": [{"type": "text", "data": "你好"}],
    }


@pytest.mark.parametrize("reload", [False, True])
def test_load_once_and_only_suppress_offline_on_reload(plugin, reload):
    asyncio.run(plugin.on_load())
    runtime = plugin._runtime
    asyncio.run(plugin.on_load())
    runtime.transport.start.assert_called_once()
    assert runtime.gateway is plugin.ctx.gateway and runtime.logger is plugin.ctx.logger
    asyncio.run(plugin.on_unload(for_reload=reload))
    runtime.transport.stop.assert_awaited_once_with(silent=reload)
    assert plugin._runtime is None


def test_hot_update_only_applies_own_scope_without_reconnecting(plugin):
    asyncio.run(plugin.on_load())
    runtime = plugin._runtime
    config = plugin.build_default_config()
    config["debug"]["log_raw_events"] = True
    config["client"]["action_timeout_sec"] = 42
    asyncio.run(plugin.on_config_update("bot", config, "1"))
    assert not runtime.debug_logger._enabled
    asyncio.run(plugin.on_config_update("self", config, "1"))
    assert plugin._runtime is runtime and runtime.debug_logger._enabled
    assert runtime.router._settings.client.action_timeout_sec == 42
    assert runtime.transport._settings.action_timeout_sec == 42


def test_disabled_plugin_cannot_reconnect(plugin):
    config = plugin.build_default_config()
    config["plugin"]["enabled"] = False
    plugin.set_plugin_config(config)
    asyncio.run(plugin.on_load())
    assert asyncio.run(plugin.get_config_widget_state())["reconnect"].disabled
    asyncio.run(plugin.on_config_widget_action("reconnect"))
    assert plugin._runtime is None


def test_connection_widget_and_silent_reconnect(plugin):
    states = asyncio.run(plugin.get_config_widget_state())
    assert "未连接" in states["connection"].text and not states["reconnect"].disabled
    asyncio.run(plugin.on_load())
    runtime = plugin._runtime
    asyncio.run(runtime.runtime_state.report_connected(AsyncMock(), account_id="4242"))
    states = asyncio.run(plugin.get_config_widget_state())
    assert set(states) == {widget.id for widget in plugin.config_widgets}
    assert "4242" in states["connection"].text and not states["reconnect"].disabled
    with pytest.raises(ValueError):
        asyncio.run(plugin.on_config_widget_action("remove"))
    asyncio.run(plugin.on_config_widget_action("reconnect"))
    runtime.transport.stop.assert_awaited_once_with(silent=True)
    assert plugin._runtime is not None and plugin._runtime is not runtime


@pytest.mark.parametrize(
    "status, warnings",
    [
        ({"app_version": "1.10.0"}, []),
        ({"app_version": "1.2.99"}, ["低于最低支持版本"]),
        ({"app_version": None}, ["无法核实"]),
        ({"receiver_ready": False, "sender_ready": False}, ["receiver_ready", "sender_ready"]),
        (None, ["无法核实"]),
    ],
)
def test_bridge_diagnostics_do_not_block_routing(status, warnings):
    logger, gateway = Mock(), AsyncMock()
    runtime = plugin_mod.build_runtime(
        settings=plugin_mod.FlandoraPluginSettings(), gateway=gateway, logger=logger
    )
    healthy = dict(
        app_name="flandora",
        app_version="1.3.0",
        online=True,
        receiver_ready=True,
        sender_ready=True,
    )
    runtime.query_service.get_login_info = AsyncMock(return_value={"user_id": 4242})
    runtime.query_service.get_status = (
        AsyncMock(return_value=healthy | status)
        if status is not None
        else AsyncMock(side_effect=plugin_mod.FlandoraActionError("get_status", "超时"))
    )
    asyncio.run(runtime.handle_connected())
    assert gateway.update_state.await_args.kwargs["ready"] is True
    actual = [call.args[0] for call in logger.warning.call_args_list]
    assert len(actual) == len(warnings) and all(
        any(key in msg for msg in actual) for key in warnings
    )


def test_disconnected_gateway_rejects_send(plugin, message):
    result = asyncio.run(plugin.handle_flandora_gateway(message))
    assert not result["success"] and "尚未连接" in result["error"]


class InboundBusy(Exception):
    retryable_inbound = True


@pytest.mark.parametrize(
    "results, attempts",
    [
        ([InboundBusy(), True], 2),
        ([InboundBusy(), False], 2),
        ([False], 1),
        ([ValueError()], 1),
        ([InboundBusy()] * 4, 4),
    ],
)
def test_inbound_retries_only_unconfirmed_events(monkeypatch, results, attempts):
    pause = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", pause)
    gateway = AsyncMock()
    gateway.route_message.side_effect = results
    runtime = plugin_mod.build_runtime(
        settings=plugin_mod.FlandoraPluginSettings(), gateway=gateway, logger=Mock()
    )
    event = {
        "post_type": "message",
        "message_type": "private",
        "self_id": 1001,
        "user_id": 7,
        "message_id": 555,
        "message": [{"type": "text", "data": {"text": "你好"}}],
    }
    asyncio.run(runtime.router.handle_event(event))
    calls = gateway.route_message.await_args_list
    assert len(calls) == attempts
    assert calls[0].kwargs["dedupe_key"] == "msg:555"
    assert calls == [calls[0]] * attempts
    assert [entry.args[0] for entry in pause.await_args_list] == [0.5, 1, 2][: attempts - 1]


@pytest.mark.parametrize("failures", [[], ["图片未获确认", "reply"]])
def test_confirmed_send_echoes_real_id_even_on_partial_success(plugin, message, failures):
    asyncio.run(plugin.on_load())
    data = {"message_id": 72}
    if failures:
        data.update(failed_segments=len(failures), failed_details=failures)
    send = AsyncMock(return_value={"status": "ok", "retcode": 0, "data": data})
    plugin._runtime.action_service.call = send
    result = asyncio.run(plugin.handle_flandora_gateway(message))
    send.assert_awaited_once_with(
        "send_group_msg", {"group_id": 88, "message": [{"type": "text", "data": {"text": "你好"}}]}
    )
    assert result["success"] and result["external_message_id"] == "72"
    meta = result["metadata"]
    assert meta["partial"] is bool(failures)
    assert meta["failed_segments"] == len(failures) and meta["failed_details"] == failures
    (callback,) = meta["adapter_callbacks"]
    assert callback["name"] == "message_id_echo"
    assert callback["payload"]["content"] == {"type": "echo", "echo": "1", "actual_id": "72"}


@pytest.mark.parametrize(
    "response, code, reason, uncertain",
    [
        ({"status": "failed", "retcode": 1406, "message": "未知群号"}, 1406, "未知群号", False),
        (
            {"status": "failed", "retcode": 1500, "message": "文字未获确认"},
            1500,
            "文字未获确认",
            True,
        ),
        ({"status": "ok", "retcode": 0, "data": {}}, -1, "消息号", True),
    ],
)
def test_no_echo_or_replay_without_confirmation(plugin, message, response, code, reason, uncertain):
    asyncio.run(plugin.on_load())
    send = AsyncMock(return_value=response)
    plugin._runtime.action_service.call = send
    result = asyncio.run(plugin.handle_flandora_gateway(message))
    send.assert_awaited_once()
    assert not result["success"] and reason in result["error"]
    assert ("核对微信会话" in result["error"]) is uncertain
    assert result["metadata"]["retcode"] == code and "adapter_callbacks" not in result["metadata"]


@pytest.mark.parametrize("timeout", [False, True])
def test_staged_attachment_survives_timeout_until_unload(
    plugin, message, monkeypatch, tmp_path, timeout
):
    path = tmp_path / "payload.bin"
    path.write_bytes(b"payload")
    staged = services.StagedFiles(
        files=[services.StagedFile(path=path, directory=tmp_path)], failures=["下载失败"]
    )
    monkeypatch.setattr(plugin_mod, "stage_outbound_files", AsyncMock(return_value=staged))

    async def scenario():
        await plugin.on_load()
        send = AsyncMock(return_value={"status": "ok", "retcode": 0, "data": {"message_id": 72}})
        if timeout:
            send.side_effect = plugin_mod.FlandoraActionError("send_group_msg", "超时")
        plugin._runtime.action_service.call = send
        result = await plugin.handle_flandora_gateway(message)
        send.assert_awaited_once()
        if timeout:
            assert not result["success"] and "核对微信会话" in result["error"]
            assert path.exists()
        else:
            assert result["success"] and result["metadata"]["partial"]
            assert result["metadata"]["dropped_segments"] == staged.failures and not path.exists()
        await plugin.on_unload()
        assert not path.exists()

    asyncio.run(scenario())
