<p align="center">
  <img src="https://raw.githubusercontent.com/OMSociety/MaiBot-Flandora-Adapter/main/assets/icon.svg" width="96" alt="Flandora 微信适配器" />
</p>

<h1 align="center">Flandora 微信适配器</h1>

<p align="center">MaiBot 微信个人号适配器插件，配合 Flandora 客户端使用</p>

<p align="center">
  <a href="https://github.com/OMSociety/MaiBot-Flandora-Adapter/releases"><img src="https://img.shields.io/github/v/tag/OMSociety/MaiBot-Flandora-Adapter?label=version&color=07C160" alt="Version"></a>
  <a href="https://github.com/Mai-with-u/MaiBot"><img src="https://img.shields.io/badge/MaiBot-1.5.0%E2%80%931.5.99-4B8BBE" alt="MaiBot"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT--NA-07C160" alt="License: MIT-NA"></a>
  <a href="https://github.com/OMSociety/MaiBot-Flandora-Adapter/stargazers"><img src="https://img.shields.io/github/stars/OMSociety/MaiBot-Flandora-Adapter?color=07C160" alt="Stars"></a>
  <a href="https://github.com/OMSociety/MaiBot-Flandora-Adapter/issues"><img src="https://img.shields.io/github/issues/OMSociety/MaiBot-Flandora-Adapter?color=07C160" alt="Issues"></a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#flandora-侧配置">Flandora 侧配置</a> ·
  <a href="#文档">文档</a> ·
  <a href="#许可证与致谢">许可证与致谢</a>
</p>

通过 Flandora 收取微信私聊和群聊消息，让麦麦在原会话回复。

## 快速开始

| 前置 | 要求 |
| --- | --- |
| MaiBot | 1.5.0 – 1.5.99 |
| 插件 SDK | 2.24.0 – 2.24.99 |
| Python | 3.12 及以上（随麦麦运行环境，无需另装） |
| 依赖 | `websockets >= 12.0`（宿主按 `_manifest.json` 自动安装） |
| [Flandora](https://github.com/OMSociety/Flandora) | 1.3.0 及以上，`ob_message_format` 保持默认的 `array` |

1. 将[发布包](https://github.com/OMSociety/MaiBot-Flandora-Adapter/releases)解压到麦麦的 `plugins/flandora-adapter/`，确保 `plugin.py` 直接位于该目录下。
2. 在插件配置中填写与 Flandora 一致的地址、端口和令牌，见下表。
3. 启动 Flandora 并登录微信，在插件设置页确认连接状态。用另一个微信号发送测试消息，确认可以双向收发。

## Flandora 侧配置

在 Flandora 控制台启用 OneBot v11 正向 WebSocket 服务（`ws_server`），核对以下三项：

| Flandora | 麦麦插件 | 填写说明 |
| --- | --- | --- |
| `ob_server_host` | `server` | 同机用 `127.0.0.1`；跨机填写麦麦能访问的 Flandora 地址 |
| `ob_server_port` | `port` | 默认 `7999` |
| `ob_server_token` | `token` | 两端一致，跨机部署请设置令牌 |

跨机收取附件还需配置 `web_bind_host` 和 `web_public_host`，确保麦麦能访问附件服务。只向可信网络开放端口。

## 消息与附件

支持文字、图片、语音、文件、视频和分享卡片。发往微信的文件每个最多 50 MiB。接收文件或视频时，微信端需要先下载原件；跨机取件上限由 `attachment_max_mb` 控制。

> **提示**：发送状态不代表对方已收到。重发前先核对微信会话，避免重复发送。

## 文档

| 想看什么 | 去哪 |
| --- | --- |
| 每个配置项的类型、默认值与说明，以及可直接抄的模板 | [docs/config.md](docs/config.md) |
| 入站与出站两侧的消息段怎么对应、出站目标怎么定 | [docs/segments.md](docs/segments.md) |
| 许可与使用边界 | [docs/boundaries.md](docs/boundaries.md) |

## 许可证与致谢

本项目由 [OMSociety](https://github.com/OMSociety) 维护，采用 [MIT-NA](LICENSE) 许可。第三方内容按各自许可使用。详见[来源与致谢](NOTICE.md)。
