"""跨机入站媒体取件与兜底文本的载荷折叠。"""

from __future__ import annotations

import asyncio
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import NullLogger, load

media = load("services.media_fetch")
redact = load("redact")
inbound = load("codecs.inbound")

_PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 64
_WAV = b"RIFF" + b"\x00" * 128


class _Handler(BaseHTTPRequestHandler):
    """按路径返回图片、音频与 404。"""

    def log_message(self, *args) -> None:  # noqa: ANN002 - 基类签名
        pass

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - 基类约定
        path = self.path.split("?", 1)[0]
        if path == "/pic.jpg":
            self._send(200, _PNG)
        elif path == "/voice.wav":
            self._send(200, _WAV)
        else:
            self._send(404, b"")


@pytest.fixture(scope="module")
def http_base():
    """起一个本地 HTTP 服务，返回它的根地址。"""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def staging_root(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return tmp_path


def _prefetch(segments, max_bytes=1024 * 1024):
    return asyncio.run(media.prefetch_inbound(segments, logger=NullLogger(), max_bytes=max_bytes))


def test_http_image_is_fetched_and_points_at_local_copy(http_base, staging_root):
    """只有 http 地址的图片段应落成本机文件，临时副本用完即删。"""

    segments = [
        {
            "type": "image",
            "data": {"url": f"{http_base}/pic.jpg", "file": (staging_root / "abc.jpg").as_uri()},
        }
    ]

    rewritten, staged = _prefetch(segments)

    (path,) = staged
    assert path.resolve().is_relative_to(staging_root.resolve())
    assert Path(rewritten[0]["data"]["file"]) == path
    assert path.read_bytes() == _PNG
    media.release(path)
    assert not list(staging_root.iterdir())


def test_local_file_and_segment_without_url_skip_download(http_base, staging_root, monkeypatch):
    """同机已有文件或缺少下载链接时，不应请求取件。"""

    def unexpected_download(*args, **kwargs):
        pytest.fail("不应触发下载")

    monkeypatch.setattr(media, "fetch_segment_media", unexpected_download)
    local = staging_root / "here.jpg"
    local.write_bytes(_PNG)
    segments = [
        {"type": "image", "data": {"file": str(local), "url": f"{http_base}/pic.jpg"}},
        {"type": "record", "data": {"file_id": "voice"}},
    ]

    assert _prefetch(segments) == (segments, [])


@pytest.mark.parametrize("kind, path", [("image", "nope.jpg"), ("record", "voice.wav")])
def test_failed_download_keeps_segment_for_placeholder(http_base, staging_root, kind, path):
    """取件失败的段原样返回，由编解码层降级为占位文本。"""

    segments = [{"type": kind, "data": {"url": f"{http_base}/{path}"}}]
    assert _prefetch(segments, max_bytes=64) == (segments, [])
    assert not list(staging_root.iterdir())


def test_fold_inline_base64_collapses_long_payloads():
    """长 base64 折叠成字数说明，短串原样保留。"""

    short = "base64://" + "A" * 31
    assert redact.fold_inline_base64(f"{short} {short}A") == f"{short} base64://<32 字符已省略>"


def test_raw_message_fallback_never_carries_binary():
    """段缺失时回落 ``raw_message``，内联载荷必须已折叠。"""

    payload = {
        "message_id": "1",
        "message_type": "group",
        "group_id": "9",
        "user_id": "7",
        "message": None,
        "raw_message": "[CQ:image,file=base64://" + "B" * 4096 + "]",
    }

    built = inbound.build_inbound_segments(
        payload, self_id="7", attachment_max_bytes=1024 * 1024, logger=NullLogger()
    )

    assert built.components[0]["data"] == "[CQ:image,file=base64://<4096 字符已省略>]"
