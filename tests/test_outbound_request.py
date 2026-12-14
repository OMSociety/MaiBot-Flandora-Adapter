"""出站动作选择测试。"""

from __future__ import annotations

import pytest
from conftest import load

outbound = load("codecs.outbound")


def _message(raw_message, *, group_id="", user_id="", additional=None):
    message_info = {"user_info": {"user_id": user_id or "7"}, "additional_config": additional or {}}
    if group_id:
        message_info["group_info"] = {"group_id": group_id, "group_name": "测试群"}
    return {"message_id": "m1", "message_info": message_info, "raw_message": raw_message}


def test_group_takes_precedence_over_private_target(logger):
    request = outbound.build_outbound_request(
        _message(
            [{"type": "text", "data": "回复"}],
            group_id="88",
            additional={"platform_io_target_user_id": "9"},
        ),
        logger=logger,
    )

    assert request.action == "send_group_msg"
    assert request.params == {
        "group_id": 88,
        "message": [{"type": "text", "data": {"text": "回复"}}],
    }


def test_private_message_prefers_platform_io_target(logger):
    request = outbound.build_outbound_request(
        _message(
            [{"type": "text", "data": "私聊回复"}],
            user_id="9",
            additional={"platform_io_target_user_id": "7"},
        ),
        logger=logger,
        route={"user_id": "8"},
    )

    assert request.action == "send_private_msg"
    assert request.params["user_id"] == 7


def test_private_message_without_target_is_rejected(logger):
    """没有会话归属时报错，不按发送者兜底（那会是机器人自己）。"""

    with pytest.raises(ValueError, match="缺少会话归属"):
        outbound.build_outbound_request(
            _message([{"type": "text", "data": "回复"}], user_id="9"),
            logger=logger,
        )


def test_non_numeric_target_is_rejected_with_reason(logger):
    with pytest.raises(ValueError, match="不是 Flandora 分配的数字 ID"):
        outbound.build_outbound_request(
            _message(
                [{"type": "text", "data": "回复"}],
                additional={"platform_io_target_user_id": "wxid_abc"},
            ),
            logger=logger,
        )


def test_message_without_sendable_segments_is_rejected(logger):
    with pytest.raises(ValueError, match="没有可发送的段.*reply:引用段跳过"):
        outbound.build_outbound_request(
            _message([{"type": "reply", "data": {"target_message_id": "1"}}], group_id="88"),
            logger=logger,
        )


def test_dropped_segments_are_reported(logger):
    request = outbound.build_outbound_request(
        _message(
            [
                {"type": "text", "data": "正文"},
                {"type": "image", "data": "https://example.com/a.png"},
            ],
            group_id="88",
        ),
        logger=logger,
    )

    assert request.params["message"] == [{"type": "text", "data": {"text": "正文"}}]
    assert len(request.dropped) == 1
    assert "网络地址不代下" in request.dropped[0]


@pytest.mark.parametrize(
    ("info", "expected"),
    [({}, 88), ({"additional_config": {"platform_io_target_group_id": "42"}}, 42)],
)
def test_group_route_is_only_a_fallback(info, expected, logger):
    request = outbound.build_outbound_request(
        {"message_info": info, "raw_message": [{"type": "text", "data": "x"}]},
        logger=logger,
        route={"platform": "wechat", "account_id": "1001", "group_id": "88"},
    )

    assert request.action == "send_group_msg"
    assert request.params["group_id"] == expected
