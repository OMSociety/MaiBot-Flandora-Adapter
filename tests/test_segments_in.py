"""入站段翻译测试。"""

from __future__ import annotations

import base64
import hashlib

import pytest
from conftest import load

segments_in = load("codecs.segments_in")


def _build(segments, *, logger, limit=1024 * 1024):
    return segments_in.build_components(
        segments,
        self_id="1001",
        attachment_max_bytes=limit,
        logger=logger,
    )


@pytest.mark.parametrize(("target", "at_bot"), [(1001, True), (2002, False)])
def test_at_segment_only_marks_own_id(target, at_bot, logger):
    built = _build([{"type": "at", "data": {"qq": target}}], logger=logger)

    assert built.at_bot is at_bot
    assert built.components[0] == {
        "type": "at",
        "data": {
            "target_user_id": str(target),
            "target_user_nickname": None,
            "target_user_cardname": None,
        },
    }


@pytest.mark.parametrize(
    ("data", "label"), [({"qq": "all"}, "@全体成员"), ({"qq": "", "name": "小明"}, "@小明")]
)
def test_at_without_member_id_is_text(data, label, logger):
    built = _build([{"type": "at", "data": data}], logger=logger)
    assert built.components == [{"type": "text", "data": label}]
    assert built.at_bot is False


def test_image_base64_segment_carries_hash_and_payload(logger):
    payload = b"\x89PNG-demo"
    encoded = base64.b64encode(payload).decode("ascii")

    built = _build(
        [{"type": "image", "data": {"file": f"base64://{encoded}"}}],
        limit=len(payload),
        logger=logger,
    )

    component = built.components[0]
    assert built.has_picture is True
    assert component["type"] == "image"
    assert component["data"] == ""
    assert base64.b64decode(component["binary_data_base64"]) == payload
    assert component["hash"] == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize(("kind", "label"), [("image", "[图片]"), ("video", "[视频] clip.mp4")])
def test_over_limit_media_keeps_label_without_payload(kind, label, logger):
    built = _build(
        [{"type": kind, "data": {"file": _b64(b"x" * 9), "name": "clip.mp4"}}],
        limit=8,
        logger=logger,
    )

    assert built.components == [{"type": "text", "data": f"{label}（9 字节，超过内联上限）"}]


@pytest.mark.parametrize(
    ("kind", "label"), [("image", "[图片]"), ("record", "[语音]"), ("video", "[视频]")]
)
def test_missing_media_keeps_placeholder(kind, label, tmp_path, logger):
    reference = (tmp_path / "missing").as_uri()
    built = _build([{"type": kind, "data": {"file": reference}}], logger=logger)
    assert built.components == [{"type": "text", "data": label}]
    assert built.has_picture is (kind == "image")


def test_face_degrades_to_text_placeholder(logger):
    built = _build([{"type": "face", "data": {"id": 178}}], logger=logger)

    assert built.components == [{"type": "text", "data": "[表情 178]"}]
    assert built.has_emoji is True


def test_unsupported_segments_preserve_surrounding_text(logger):
    built = _build(
        [
            {"type": "node", "data": {}},
            {"type": "music", "data": {}},
            {"type": "text", "data": {"text": "你好"}},
        ],
        logger=logger,
    )
    assert built.components == [
        {"type": "text", "data": "[合并转发]"},
        {"type": "text", "data": "[未识别的段 music]"},
        {"type": "text", "data": "你好"},
    ]
    assert segments_in.build_plain_text(built.components) == "[合并转发][未识别的段 music]你好"


def test_http_reference_is_never_downloaded(logger):
    built = _build(
        [{"type": "image", "data": {"file": "https://example.com/a.png"}}], logger=logger
    )

    assert built.components == [{"type": "text", "data": "[图片]"}]


def _b64(payload: bytes) -> str:
    return "base64://" + base64.b64encode(payload).decode("ascii")


@pytest.mark.parametrize(
    ("kind", "name", "label"),
    [("file", "报表.xlsx", "[文件] 报表.xlsx"), ("video", "clip.mp4", "[视频]")],
)
def test_file_and_video_keep_payload_but_render_different_labels(kind, name, label, logger):
    payload = b"file-data"
    built = _build(
        [{"type": kind, "data": {"file": _b64(payload), "name": name}}],
        limit=len(payload),
        logger=logger,
    )

    component = built.components[0]
    assert component["type"] == "file"
    assert component["data"]["name"] == name
    assert component["data"]["size"] == "9"
    assert base64.b64decode(component["data"]["base64"]) == payload
    assert segments_in.build_plain_text(built.components) == label


def test_file_label_is_not_repeated_when_text_already_names_it(logger):
    built = _build(
        [
            {"type": "text", "data": {"text": "[文件] 论文.docx（3 B）"}},
            {"type": "file", "data": {"file": _b64(b"doc"), "name": "论文.docx"}},
        ],
        logger=logger,
    )

    assert [c["type"] for c in built.components] == ["text", "file"]
    assert segments_in.build_plain_text(built.components) == "[文件] 论文.docx（3 B）"
