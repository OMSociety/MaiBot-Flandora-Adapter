"""通知里的人名解析：查得到就用昵称，查不到回退数字 ID。"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List
from unittest.mock import AsyncMock, call

import pytest
from conftest import load

pytest.importorskip("maibot_sdk")
config_mod = load("config")
router_mod = load("runtime.router")
transport_mod = load("transport")


class _Gateway:
    """记录上抛到宿主的 message_dict。"""

    def __init__(self) -> None:
        self.pushed: List[Dict[str, Any]] = []

    async def route_message(
        self,
        *,
        gateway_name: str,
        message: Dict[str, Any],
        external_message_id: str = "",
        dedupe_key: str = "",
    ) -> bool:
        self.pushed.append(message)
        return True


class _Debug:
    def raw_event(self, payload: Any) -> None:
        return


def _router(query: Any, logger: Any) -> Any:
    return router_mod.FlandoraEventRouter(
        gateway=_Gateway(),
        gateway_name="flandora_gateway",
        platform="wechat",
        logger=logger,
        debug_logger=_Debug(),
        settings=config_mod.FlandoraPluginSettings(),
        query_service=query,
    )


@pytest.mark.parametrize(
    ("lookup", "expected"), [("nickname", "张三"), ("not-found", "7"), ("disabled", "7")]
)
def test_self_recall_looks_up_member_once_or_falls_back_to_id(lookup, expected, logger):
    query = None if lookup == "disabled" else AsyncMock()
    if lookup == "nickname":
        query.get_group_member_info.return_value = {"nickname": "张三"}
    elif lookup == "not-found":
        query.get_group_member_info.side_effect = transport_mod.FlandoraActionError(
            "get_group_member_info", "找不到该成员", 1406
        )
    router = _router(query, logger)
    payload = {
        "time": 1730000010,
        "self_id": "1001",
        "post_type": "notice",
        "notice_type": "group_recall",
        "group_id": 88,
        "user_id": 7,
        "operator_id": 7,
        "message_id": 0,
        "message_id_known": False,
    }
    asyncio.run(router.handle_notice(payload))

    (message,) = router._gateway.pushed
    assert message["processed_plain_text"] == f"[事件-群撤回] {expected} 撤回了一条消息"
    if query is not None:
        query.get_group_member_info.assert_awaited_once_with("88", "7")
        query.get_stranger_info.assert_not_awaited()


def test_poke_resolves_both_sides(logger):
    query = AsyncMock()
    query.get_stranger_info.side_effect = [{"nickname": "张三"}, {"nickname": "李四"}]
    router = _router(query, logger)

    asyncio.run(
        router.handle_notice(
            {
                "time": 1730000011,
                "self_id": "1001",
                "post_type": "notice",
                "notice_type": "notify",
                "sub_type": "poke",
                "user_id": 7,
                "target_id": 8,
                "suffix": "的小肚子",
            }
        )
    )

    (message,) = router._gateway.pushed
    assert message["processed_plain_text"] == "张三 拍了拍 李四的小肚子"
    assert query.get_stranger_info.await_args_list == [call("7"), call("8")]
    query.get_group_member_info.assert_not_awaited()
