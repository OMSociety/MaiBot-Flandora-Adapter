"""网关登记与注销必须使用同一账号和作用域。"""

import asyncio
from unittest.mock import AsyncMock, call

import pytest
from conftest import load


@pytest.fixture
def state(logger):
    return load("runtime_state").FlandoraRuntimeState(
        gateway_name="flandora_gateway", platform="wechat", logger=logger
    )


def test_disconnect_preserves_route_identity(state):
    gateway = AsyncMock()
    assert asyncio.run(state.report_connected(gateway, account_id=" 42 ", scope="flandora"))
    assert asyncio.run(state.report_disconnected(gateway))
    route = dict(
        gateway_name="flandora_gateway", platform="wechat", account_id="42", scope="flandora"
    )
    assert gateway.update_state.await_args_list == [
        call(**route, ready=True, metadata={}),
        call(**route, ready=False),
    ]


def test_no_route_without_account(state):
    gateway = AsyncMock()
    assert not asyncio.run(state.report_connected(gateway, account_id="   "))
    assert not asyncio.run(state.report_disconnected(gateway))
    gateway.update_state.assert_not_awaited()


@pytest.mark.parametrize("reply", [False, RuntimeError("宿主不在线")])
def test_host_rejection_or_failure_is_not_success(state, reply):
    gateway = AsyncMock()
    gateway.update_state.side_effect = [reply]
    assert not asyncio.run(state.report_connected(gateway, account_id="42"))
    gateway.update_state.assert_awaited_once()
