# BatchWeaponiser MCP for Wwise & FMOD Studio

[English tutorial](docs/tutorial.md) · [中文教程](docs/tutorial.zh-CN.md) · [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

BatchWeaponiser is a local Model Context Protocol (MCP) server for game audio authoring. Ask your assistant to inspect a project, turn a batch edit into a reviewable plan, and show which objects it would change. Start with the offline examples in the tutorial.

BatchWeaponiser 是面向游戏音频制作的本地 MCP 服务。你可以让助手查看工程，把批量修改整理成可核对的计划，先看清会影响哪些对象。教程里的两个离线示例无需打开音频工程。

| Backend / 后端 | Inspect / 查看 | Plan / 预览 |
| --- | --- | --- |
| Audiokinetic Wwise via WAAPI | Object trees and queries / 对象树与查询 | Properties, event hierarchies, random weights and SoundBanks / 属性、事件层级、随机权重与 SoundBank |
| FMOD Studio via Script Server | Events, banks, buses and parameters / 事件、音频库、总线与参数 | Event folders, audio imports and routing / 事件文件夹、音频导入与路由 |

## Quick start · 快速开始

**1.0.0rc2** · Python 3.10+ · Windows PowerShell · Local stdio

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
