"""出站文件暂存的测试：真实 HTTP 服务 + 本地临时目录。

覆盖宿主 1.3.16+ 下发的签名地址这一条链路：下载、限额、拒绝重定向、超时与清理。
"""

from __future__ import annotations

import asyncio
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import NullLogger, load

transfer = load("services.file_transfer")

_PAYLOAD = b"flandora outbound payload\n"


class _Handler(BaseHTTPRequestHandler):
    """按路径返回不同测试场景。"""

    def log_message(self, *args) -> None:  # noqa: ANN002 - 基类签名
        pass

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - 基类约定
        path = self.path.split("?", 1)[0]
        if path == "/report.pdf":
            self._send(200, _PAYLOAD)
        elif path == "/empty":
            self._send(200, b"")
        elif path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/report.pdf")
            self.end_headers()
        elif path == "/slow":
            time.sleep(0.5)
            self.close_connection = True
        elif path == "/large-header":
            self.send_response(200)
            self.send_header("Content-Length", str(10 * 1024 * 1024))
            self.end_headers()
        elif path == "/large-body":
            self.send_response(200)
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for _ in range(64):
                    self.wfile.write(b"x" * 4096)
            except OSError:
                pass
        else:
            self.send_error(404)


@pytest.fixture(scope="module")
def http_base():
    """起一个本地 HTTP 服务，返回基地址。"""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _message(url: str, *, size: int | None = None) -> dict:
    data: dict[str, object] = {"url": url, "name": "报告.pdf"}
    if size is not None:
        data["size"] = str(size)
    return {"raw_message": [{"type": "file", "data": data}]}


def _stage(message: dict, **kwargs):
    return asyncio.run(transfer.stage_outbound_files(message, logger=NullLogger(), **kwargs))


@pytest.fixture(autouse=True)
def staging_root(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    yield
    assert not list(tmp_path.iterdir())


def test_downloads_http_file_and_rewrites_component(http_base: str, tmp_path):
    """未声明大小时按下载结果判断，保留文件名并把 url 换成本地路径。"""

    message = _message(f"{http_base}/report.pdf")

    staged = _stage(message)

    assert staged.failures == []
    assert len(staged.files) == 1
    local = staged.files[0].path
    assert local.resolve().is_relative_to(tmp_path.resolve())
    assert local.read_bytes() == _PAYLOAD
    assert local.name == "报告.pdf"

    component = message["raw_message"][0]
    assert component["data"]["url"] == str(local)
    assert component["data"]["name"] == "报告.pdf"

    transfer.remove_staged(staged.files)


def test_declared_size_over_limit_is_dropped_before_download(http_base: str):
    """宿主给出的 size 已超限时直接丢弃，不发起下载。"""

    message = _message(f"{http_base}/report.pdf", size=51 * 1024 * 1024)

    staged = _stage(message)

    assert staged.files == []
    assert any("超过 50 MiB 上限" in failure for failure in staged.failures)
    assert message["raw_message"] == []


@pytest.mark.parametrize(
    "path, options, reason",
    [
        ("large-header", {"max_bytes": 1024}, "超过"),
        ("large-body", {"max_bytes": 1024}, "下载已中止"),
        ("missing", {}, "HTTP 404"),
        ("redirect", {}, "重定向"),
        ("slow", {"timeout": 0.1}, "下载超时"),
        ("empty", {}, "为空"),
    ],
)
def test_download_failure_drops_only_the_file(http_base, path, options, reason):
    message = _message(f"{http_base}/{path}")
    text = {"type": "text", "data": "保留正文"}
    message["raw_message"].append(text)

    staged = _stage(message, **options)

    assert staged.files == []
    assert len(staged.failures) == 1 and reason in staged.failures[0]
    assert message["raw_message"] == [text]


def test_inline_and_local_file_segments_are_left_alone():
    """base64 与本机路径不是这条链路的职责，保持原样。"""

    message = {
        "raw_message": [
            {"type": "file", "data": {"name": "a.txt", "base64": "aGk="}},
            {"type": "file", "data": {"name": "b.txt", "url": "D:/tmp/b.txt"}},
        ]
    }

    staged = _stage(message)

    assert staged.files == []
    assert staged.failures == []
    assert message["raw_message"][0]["data"]["base64"] == "aGk="
    assert message["raw_message"][1]["data"]["url"] == "D:/tmp/b.txt"
