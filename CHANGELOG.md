# Changelog

本项目的更改记录在此文件。

All notable changes to this project are documented in this file.

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.3.1] - 2026-12-24

### 变更

- 支持范围调整为 MaiBot 1.5.0–1.5.99 和插件 SDK 2.24.0–2.24.99。Flandora 最低版本仍为 1.3.0。

### 修复

- 微信消息投递到麦麦时，若宿主明确允许重试且消息有去重键，适配器会沿用原键最多重试 3 次，减少临时故障造成的消息丢失。发往微信的消息不会自动重发。

### Changed

- Updated the supported versions to MaiBot 1.5.0–1.5.99 and plugin SDK 2.24.0–2.24.99. The minimum Flandora version remains 1.3.0.

### Fixed

- To reduce message loss during temporary failures, the adapter retries delivery from WeChat to MaiBot up to 3 times with the original deduplication key, only if the key is present and the host explicitly allows retries. Messages sent to WeChat are not retried automatically.

## [1.3.0] - 2026-12-15

### 变更

- 最低支持版本提升至 Flandora 1.3.0、MaiBot 1.4.11 和插件 SDK 2.24.0。连接时新增发送器状态检查。桥接器版本过低或无法核实时只告警，不阻断收发。
- 发送回执新增 `metadata.partial`，标明消息中有降级、跳过或未获确认的段。发送结果不明时提示先核对微信会话，避免重复发送。

### Changed

- Raised the minimum supported versions to Flandora 1.3.0, MaiBot 1.4.11 and plugin SDK 2.24.0. The adapter now checks sender readiness on connection. An older or unverifiable bridge version triggers a warning without blocking messages.
- Send receipts now include `metadata.partial` to flag degraded, skipped or unconfirmed segments. When the outcome is unclear, the adapter prompts you to check the WeChat conversation before retrying to avoid duplicates.

## [1.2.0] - 2026-11-24

### 新增

- 入站文件：Flandora 把文件落到本机时，适配器读盘后以文件组件交给麦麦；正文里已有
  `[文件] 文件名（大小）` 时不再重复占位。
- 入站视频：视频本体在本机且不超过内联上限时按文件组件传入，纯文本里记作 `[视频]`；
  读不到或超限退化为文本占位。
- 入站卡片：公众号、B 站分享、小程序、聊天记录等的结构化字段写入
  `additional_config.flandora_card`。
- 跨机入站媒体：适配器与 Flandora 分处两台机器时，图片、语音、视频与文件按段里的
  http 地址取到本机临时文件再交给麦麦，单件上限取 `attachment_max_mb`，取不到时该段
  退化为占位文本。

### 变更

- 需要 Flandora 1.2.0 及以上才能收到语音、文件、视频本体与卡片解读。
- 内联的 `base64://` 载荷不再以文本形态进日志或兜底文本：长于 32 字符的串折叠成
  `base64://<N 字符已省略>`，避免整段二进制被当正文计费。

## [1.1.0] - 2026-11-02

### 新增

- 支持出站文件：宿主下发的 http 签名地址会先下载到系统临时目录，再以本地路径交给
  Flandora；单个文件上限 50 MiB，下载失败只丢该文件段，原因写进发送回执
  `metadata.dropped_segments`，其余内容照常送达。
- 插件设置页新增「微信连接器状态」与「重新连接」两个控件；重连会静默断开旧连接再重建。

### 变更

- 最低支持版本提升到 MaiBot 1.3.19、插件 SDK 2.19.0，移除面向旧版本的兼容分支。
- `on_unload` 接受 `for_reload`：热重载时静默断开，不再把重载上报成离线。

### 说明

- 入站文件仍只上报 `[文件] 文件名` 占位文本：微信文件本体在 CDN 上，Flandora 拿不到，
  见 [docs/wip.md](docs/wip.md)。
