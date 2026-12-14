"""调试日志器测试。"""

from __future__ import annotations

from conftest import load

debug_mod = load("debug")


class _Recorder:
    """记录 info 输出的日志替身。"""

    def __init__(self) -> None:
        self.infos: list[str] = []

    def info(self, message: str) -> None:
        self.infos.append(message)


def test_raw_event_respects_debug_switch():
    recorder = _Recorder()
    logger = debug_mod.FlandoraDebugLogger(recorder)
    logger.raw_event({"text": "默认不记录"})
    logger.set_enabled(True)
    logger.raw_event({"text": "你好"})
    logger.set_enabled(False)
    logger.raw_event({"text": "关闭后不记录"})

    assert recorder.infos == ['[Flandora] 原始事件 {"text": "你好"}']


def test_long_payload_is_truncated():
    recorder = _Recorder()

    debug_mod.FlandoraDebugLogger(recorder, enabled=True).raw_event({"text": "x" * 5000})

    message = recorder.infos[0]
    assert "已截断" in message
    assert len(message) < 2100


def test_non_serializable_payload_falls_back_to_repr():
    recorder = _Recorder()

    payload = {"bad": {1, 2}}
    debug_mod.FlandoraDebugLogger(recorder, enabled=True).raw_event(payload)
    assert repr(payload) in recorder.infos[0]


def test_inline_payload_is_folded_before_truncation():
    recorder = _Recorder()
    logger = debug_mod.FlandoraDebugLogger(recorder, enabled=True)
    logger.raw_event({"message": [{"type": "image", "data": {"file": "base64://" + "C" * 4096}}]})
    (message,) = recorder.infos
    assert "C" * 100 not in message
    assert "base64://<4096 字符已省略>" in message
