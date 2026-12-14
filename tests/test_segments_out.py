"""出站段翻译测试。"""

from __future__ import annotations

import base64

import pytest
from conftest import load

segments_out = load("codecs.segments_out")


def test_mixed_segments_preserve_order_and_host_field_mappings(logger):
    built = segments_out.build_outbound_segments(
        [
            {"type": "at", "data": {"target_user_id": "1001"}},
            {"type": "text", "data": "看这个"},
            {"type": "image", "data": "file:///D:/pic/a.png"},
            {"type": "emoji", "data": "file:///D:/pic/e.gif"},
        ],
        logger=logger,
    )
    assert built.segments == [
        {"type": "at", "data": {"qq": 1001}},
        {"type": "text", "data": {"text": "看这个"}},
        {"type": "image", "data": {"file": "file:///D:/pic/a.png"}},
        {"type": "image", "data": {"file": "file:///D:/pic/e.gif"}},
    ]
    assert built.dropped == []


@pytest.mark.parametrize(("kind", "segment"), [("image", "image"), ("voice", "record")])
def test_inline_bytes_override_reference(kind, segment, logger):
    encoded = base64.b64encode(b"payload").decode("ascii")
    built = segments_out.build_outbound_segments(
        [{"type": kind, "data": "file:///D:/other", "binary_data_base64": encoded}],
        logger=logger,
    )
    assert built.segments == [{"type": segment, "data": {"file": f"base64://{encoded}"}}]


def test_file_with_base64_payload_becomes_file_segment(logger):
    encoded = base64.b64encode(b"data").decode("ascii")
    built = segments_out.build_outbound_segments(
        [{"type": "file", "data": {"name": "报表.xlsx", "base64": encoded}}],
        logger=logger,
    )
    assert built.segments == [
        {"type": "file", "data": {"file": f"base64://{encoded}", "name": "报表.xlsx"}}
    ]


def test_file_with_http_url_degrades_to_text(logger):
    built = segments_out.build_outbound_segments(
        [{"type": "file", "data": {"name": "报表.xlsx", "url": "https://example.com/a.xlsx"}}],
        logger=logger,
    )
    assert built.segments == [{"type": "text", "data": {"text": "[文件] 报表.xlsx"}}]
    assert built.dropped == ["file:降级为文本（https://example.com/a.xlsx）"]


def test_forward_component_is_flattened_to_text(logger):
    built = segments_out.build_outbound_segments(
        [
            {
                "type": "forward",
                "data": [
                    {"user_nickname": "甲", "content": [{"type": "text", "data": "第一句"}]},
                    {"user_nickname": "乙", "content": [{"type": "image", "data": "x"}]},
                ],
            }
        ],
        logger=logger,
    )
    assert built.segments == [
        {"type": "text", "data": {"text": "[合并转发]\n甲：第一句\n乙：[图片]"}}
    ]
    assert built.dropped == ["forward:展开为文本"]


def test_unsendable_components_each_report_a_reason(logger):
    built = segments_out.build_outbound_segments(
        [
            {"type": "at", "data": {"target_user_id": "wxid_abc"}},
            {"type": "reply", "data": {"target_message_id": "1"}},
            {"type": "unknown", "data": {}},
        ],
        logger=logger,
    )
    assert built.segments == []
    assert built.dropped == [
        "at:目标不是数字 ID（wxid_abc）",
        "reply:引用段跳过",
        "unknown:未识别的类型",
    ]
