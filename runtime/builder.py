"""运行时装配：把配置、连接层、服务与路由器拼成一个可启停的运行单元。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional

from ..config import FlandoraPluginSettings
from ..constants import (
    FLANDORA_GATEWAY_NAME,
    FLANDORA_PLATFORM,
    FLANDORA_SCOPE,
    MIN_FLANDORA_VERSION,
)
from ..debug import FlandoraDebugLogger
from ..runtime_state import FlandoraRuntimeState
from ..services import FlandoraActionService, FlandoraQueryService
from ..transport import FlandoraActionError, FlandoraTransport
from .router import FlandoraEventRouter


@dataclass
class FlandoraRuntime:
    """一次配置快照下的完整运行时。"""

    settings: FlandoraPluginSettings
    gateway: Any
    logger: Any
    debug_logger: FlandoraDebugLogger
    router: FlandoraEventRouter
    transport: FlandoraTransport
    action_service: FlandoraActionService
    query_service: FlandoraQueryService
    runtime_state: FlandoraRuntimeState

    def start(self) -> None:
        """启动后台连接。"""

        self.transport.start()

    async def stop(self, *, silent: bool = False) -> None:
        """停止后台连接；``silent`` 为真时不上报离线（供热重载使用）。"""

        await self.transport.stop(silent=silent)

    @property
    def connected(self) -> bool:
        """当前是否已连接 Flandora。"""

        return self.transport.connected

    async def handle_connected(self) -> None:
        """连接建立后取机器人账号并上报就绪。"""

        try:
            info = await self.query_service.get_login_info()
        except FlandoraActionError as exc:
            self.logger.warning(f"连接已建立但取机器人账号失败：{exc}")
            info = {}

        account_id = str(info.get("user_id") or "").strip()
        if account_id:
            nickname = str(info.get("nickname") or "").strip()
            self.logger.info(f"已连上 Flandora：account_id={account_id} nickname={nickname}")

        await self.runtime_state.report_connected(
            self.gateway,
            account_id=account_id,
            scope=FLANDORA_SCOPE,
            metadata={
                "scope": FLANDORA_SCOPE,
                "server": self.settings.client.server,
                "port": self.settings.client.port,
            },
        )

        await self._warn_if_flandora_degraded()

    async def _warn_if_flandora_degraded(self) -> None:
        """连接时只读一次桥接状态；版本和收发通道不决定宿主路由是否可用。"""

        minimum = ".".join(map(str, MIN_FLANDORA_VERSION))
        try:
            status = await self.query_service.get_status()
        except FlandoraActionError as exc:
            self.logger.warning(
                f"无法核实 Flandora 版本和收发状态：{exc}。"
                f"请确认使用 {minimum} 或更高版本，保持连接。"
            )
            return

        version = status.get("app_version")
        if (
            status.get("app_name") != "flandora"
            or not isinstance(version, str)
            or not re.fullmatch(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", version)
        ):
            self.logger.warning(
                f"无法核实 Flandora 版本，请确认使用 {minimum} 或更高版本，连接保持。"
            )
        elif tuple(map(int, version.split("."))) < MIN_FLANDORA_VERSION:
            self.logger.warning(
                f"Flandora {version} 低于最低支持版本 {minimum}，请升级桥接器，连接保持。"
            )
        else:
            self.logger.info(f"桥接器版本：Flandora {version}")

        for key, label in (
            ("online", "桥接在线状态"),
            ("receiver_ready", "收件源"),
            ("sender_ready", "发送器"),
        ):
            if status.get(key) is False:
                self.logger.warning(f"Flandora {label}未就绪（{key}=false），请检查桥接器面板。")
            elif status.get(key) is not True:
                self.logger.warning(f"无法核实 Flandora {label}（{key}），请检查桥接器面板。")

    async def handle_disconnected(self, reason: str = "") -> None:
        """连接断开后上报离线。"""

        await self.runtime_state.report_disconnected(self.gateway, reason=reason)


def build_runtime(
    *,
    settings: FlandoraPluginSettings,
    gateway: Any,
    logger: Any,
) -> FlandoraRuntime:
    """按一份配置快照装配运行时。

    Args:
        settings: 已通过校验的配置。
        gateway: SDK 网关能力对象（``ctx.gateway``）。
        logger: 插件日志对象。

    Returns:
        FlandoraRuntime: 可直接 ``start()`` 的运行时。
    """

    debug_logger = FlandoraDebugLogger(logger, enabled=settings.debug.log_raw_events)
    runtime_state = FlandoraRuntimeState(
        gateway_name=FLANDORA_GATEWAY_NAME,
        platform=FLANDORA_PLATFORM,
        logger=logger,
    )

    # 回调要用的对象都晚一步才构造出来，统一用可变槽位晚绑定。
    slot: List[Optional[FlandoraRuntime]] = [None]
    event_slot: List[Optional[FlandoraEventRouter]] = [None]

    async def _on_event(payload: Any) -> None:
        current = event_slot[0]
        if current is not None:
            await current.handle_event(payload)

    async def _on_connected() -> None:
        current = slot[0]
        if current is not None:
            await current.handle_connected()

    async def _on_disconnected(reason: str = "") -> None:
        current = slot[0]
        if current is not None:
            await current.handle_disconnected(reason)

    transport = FlandoraTransport(
        settings=settings.client,
        logger=logger,
        on_event=_on_event,
        on_connected=_on_connected,
        on_disconnected=_on_disconnected,
    )
    action_service = FlandoraActionService(transport, logger)
    query_service = FlandoraQueryService(action_service, logger)
    router = FlandoraEventRouter(
        gateway=gateway,
        gateway_name=FLANDORA_GATEWAY_NAME,
        platform=FLANDORA_PLATFORM,
        logger=logger,
        debug_logger=debug_logger,
        settings=settings,
        query_service=query_service,
    )
    event_slot[0] = router

    runtime = FlandoraRuntime(
        settings=settings,
        gateway=gateway,
        logger=logger,
        debug_logger=debug_logger,
        router=router,
        transport=transport,
        action_service=action_service,
        query_service=query_service,
        runtime_state=runtime_state,
    )
    slot[0] = runtime
    return runtime
