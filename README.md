# BatchWeaponiser MCP for Wwise & FMOD Studio

[English tutorial](docs/tutorial.md) · [中文教程](docs/tutorial.zh-CN.md) · [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

BatchWeaponiser is a local Model Context Protocol (MCP) server for game audio authoring. Ask your assistant to inspect a project, turn a batch edit into a reviewable plan, and show which objects it would change. Start with the offline examples in the tutorial.

BatchWeaponiser 是面向游戏音频制作的本地 MCP 服务。你可以让助手查看工程，把批量修改整理成可核对的计划，先看清会影响哪些对象。教程里的两个离线示例无需打开音频工程。

| Backend / 后端 | Inspect / 查看 | Plan / 预览 |
| --- | --- | --- |
| Audiokinetic Wwise via WAAPI | Object trees and queries / 对象树与查询 | Properties, event hierarchies, random weights and SoundBanks / 属性、事件层级、随机权重与 SoundBank |
| FMOD Studio via Script Server | Events, banks, buses and parameters / 事件、音频库、总线与参数 | Event folders, audio imports and routing / 事件文件夹、音频导入与路由 |

## Native editing · 原生编辑

This source candidate includes 62 tools and FMOD Studio Bridge 1.11.0.
See the [bilingual guide](docs/native-edits.md) for batch edits, routing and timeline changes.
Run `check_fmod_bridge` before editing. If versions differ, preview `upgrade_fmod_bridge` and review the proposed changes.

本源码候选版包含 62 个工具和 FMOD Studio Bridge 1.11.0。[双语指南](docs/native-edits.md) 介绍批量编辑、路由和时间轴操作。旧工程请先运行 `check_fmod_bridge`，如版本不匹配，先预览 `upgrade_fmod_bridge` 并核对改动。

## Quick start · 快速开始

**Ask your agent to set it up.** Try “Install this repository in a virtual environment, configure my MCP client for local stdio, then call `inspect_native_objects` with only `target` set to `wwise` or `fmod`. Show me the available edits without changing a project.”

**推荐让 Agent 帮你配置。** 可以直接说“请用虚拟环境安装这个仓库，帮我配置本地 stdio MCP 客户端。只传 `target` 为 `wwise` 或 `fmod` 调用 `inspect_native_objects`，列出可编辑内容，先不要改工程。”

**1.0.0rc4** · Python 3.10+ · Windows PowerShell · Local stdio

From the source root, run these commands. 在源码根目录执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\batchweaponiser-mcp.exe --help
(Resolve-Path .\.venv\Scripts\batchweaponiser-mcp.exe).Path
```

Give the last path to your MCP client as the command, with arguments `--transport stdio`. The client launches the server. Install the authoring application you use separately. For live work, start with a disposable project copy. Some plans support preview only. Applying changes can write files before you save.

把最后一行输出的绝对路径填入 MCP 客户端的启动命令，参数为 `--transport stdio`。由客户端启动服务。按需另行安装 Wwise 或 FMOD Studio。连接实机时请先用可丢弃的工程副本。部分操作仅支持预览，执行修改时即使还没有保存工程，也可能已经写入文件。

## License · 许可证

Copyright (c) 2026 Kurstin-Audio. Licensed under [GNU GPL version 3 only](LICENSE) (`GPL-3.0-only`). 本项目采用 GNU GPL 第 3 版。第三方依赖和厂商软件适用各自条款，详见 [第三方声明](THIRD_PARTY_NOTICES.md)。
