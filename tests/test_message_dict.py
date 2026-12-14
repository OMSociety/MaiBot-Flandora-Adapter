"""入站 message_dict 与通知事件测试。"""

from __future__ import annotations

import pytest
from conftest import load

inbound = load("codecs.inbound")
notice = load("codecs.notice")


def _group_event(**overrides):
    return {
        "time": 1730000000,
        "self_id": 1001,
        "post_type": "message",
        "message_id": 555,
        "message_type": "group",
        "group_id": 88,
        "group_wxid": "123456@chatroom",
        "group_name": "测试群",
        "user_id": 7,
        "sender": {"user_id": 7, "nickname": "小明", "wxid": "wxid_sender"},
        "message": [{"type": "text", "data": {"text": "你好"}}],
        "raw_message": "你好",
        **overrides,
    }


def test_group_message_dict_matches_host_contract(logger):
    card = {"type": "聊天记录", "app_type": 19, "title": "聊天记录", "lines": ["甲: 第一条消息"]}
    built = inbound.build_message_dict(
        _group_event(card=card), self_id="1001", attachment_max_bytes=1024, logger=logger
    )

    assert built["message_id"] == "555"
    assert built["platform"] == "wechat"
    assert built["account_id"] == "1001"
    assert built["is_notify"] is False
    info = built["message_info"]
    assert info["group_info"] == {"group_id": "88", "group_name": "测试群"}
    assert info["user_info"]["user_id"] == "7"
    assert info["user_info"]["user_nickname"] == "小明"
    assert info["additional_config"] == {
        "at_bot": False,
        "reply_to_self": False,
        "flandora_wxid": "wxid_sender",
        "flandora_group_wxid": "123456@chatroom",
        "flandora_card": card,
    }


def test_private_message_has_no_group_info(logger):
    event = _group_event(message_type="private", group_id=0, group_wxid="", group_name="")
    built = inbound.build_message_dict(
        event, self_id="1001", attachment_max_bytes=1024, logger=logger
    )

    assert "group_info" not in built["message_info"]
    assert built["is_at"] is False
    assert built["message_info"]["additional_config"]["at_bot"] is False


@pytest.mark.parametrize(
    ("fields", "missing"),
    [({"message_id": 0}, "message_id"), ({"user_id": 0, "sender": {}}, "user_id")],
)
def test_missing_identity_is_rejected(fields, missing, logger):
    with pytest.raises(ValueError, match=missing):
        inbound.build_message_dict(
            _group_event(**fields), self_id="1001", attachment_max_bytes=1024, logger=logger
        )


def test_raw_message_is_used_when_segment_list_is_empty(logger):
    built = inbound.build_message_dict(
        _group_event(message=[], raw_message="裸文本"),
        self_id="1001",
        attachment_max_bytes=1024,
        logger=logger,
    )

    assert built["processed_plain_text"] == "裸文本"
    assert "flandora_card" not in built["message_info"]["additional_config"]


@pytest.mark.parametrize(
    ("at_self", "flags", "settings", "wakes"),
    [
        pytest.param(True, {}, {}, True, id="at-segment"),
        pytest.param(False, {"is_mentioned": True}, {}, True, id="event-flag"),
        pytest.param(False, {"reply_to_self": True}, {}, True, id="quote-self"),
        pytest.param(False, {"reply_to_self": False}, {}, False, id="quote-other"),
        pytest.param(False, {"reply_to_self": True}, {"quote_wakes": False}, False, id="quote-off"),
    ],
)
def test_mention_sources_preserve_quote_and_body(at_self, flags, settings, wakes, logger):
    message = [
        {"type": "reply", "data": {"id": 471}},
        {"type": "text", "data": {"text": "测试引用"}},
    ]
    if at_self:
        message.insert(0, {"type": "at", "data": {"qq": 1001}})
    built = inbound.build_message_dict(
        _group_event(message=message, **flags),
        self_id="1001",
        attachment_max_bytes=1024,
        logger=logger,
        **settings,
    )

    additional = built["message_info"]["additional_config"]
    assert built["is_at"] is wakes
    assert built["is_mentioned"] is wakes
    assert additional["at_bot"] is wakes
    assert additional["reply_to_self"] is flags.get("reply_to_self", False)
    assert built["raw_message"][-2] == {"type": "reply", "data": {"target_message_id": "471"}}
    assert built["processed_plain_text"] == ("@1001" if at_self else "") + "[回复]测试引用"


@pytest.fixture
def group_recall():
    return {
        "time": 1730000001,
        "notice_type": "group_recall",
        "group_id": 88,
        "user_id": 7,
        "operator_id": 8,
        "message_id": 444,
        "message_id_known": True,
    }


@pytest.mark.parametrize(
    ("names", "operator", "author"),
    [(None, "8", "7"), ({"operator": "张三", "user": "李四"}, "张三", "李四")],
)
def test_group_recall_distinguishes_operator_and_author(group_recall, names, operator, author):
    built = notice.build_notice_message_dict(group_recall, self_id="1001", names=names)

    assert built["is_notify"] is True
    assert (
        built["processed_plain_text"]
        == f"[事件-群撤回] {operator} 撤回了 {author} 的消息（message_id=444）"
    )
    info = built["message_info"]
    assert info["group_info"]["group_id"] == "88"
    assert info["additional_config"]["flandora_notice_type"] == "group_recall"
    assert info["user_info"]["user_nickname"] == operator
    assert info["user_info"]["user_id"] == "8"


def test_group_recall_notice_omits_unknown_message_id(group_recall):
    group_recall["message_id_known"] = False
    built = notice.build_notice_message_dict(group_recall, self_id="1001")
    assert built["processed_plain_text"] == "[事件-群撤回] 8 撤回了 7 的消息"


def test_friend_recall_notice_text():
    built = notice.build_notice_message_dict(
        {"notice_type": "friend_recall", "user_id": 7, "message_id": 12, "message_id_known": True},
        self_id="1001",
    )

    assert built["processed_plain_text"] == "[事件-私聊撤回] 7 撤回了一条消息（message_id=12）"
    assert "group_info" not in built["message_info"]


@pytest.mark.parametrize("suffix", [{}, {"suffix": "的小肚子"}], ids=["bare", "with-suffix"])
def test_poke_of_bot_uses_second_person(suffix):
    built = notice.build_notice_message_dict(
        {
            "notice_type": "notify",
            "sub_type": "poke",
            "user_id": 7,
            "target_id": 1001,
            **suffix,
        },
        self_id="1001",
    )
    assert built["processed_plain_text"] == "7 拍了拍 你" + suffix.get("suffix", "")


def test_notice_respects_disable_switch(group_recall):
    assert (
        notice.build_notice_message_dict(group_recall, self_id="1001", enable_group_recall=False)
        is None
    )


def test_unknown_notice_is_ignored():
    payload = {"notice_type": "group_admin", "user_id": 7}
    assert notice.build_notice_message_dict(payload, self_id="1001") is None


def test_notice_dedupe_key_is_stable_and_distinct(group_recall):
    key = notice.build_notice_dedupe_key(group_recall)
    assert key.startswith("notice:")
    assert key == notice.build_notice_dedupe_key(dict(group_recall))
    assert key != notice.build_notice_dedupe_key(dict(group_recall, message_id=445))
