# 从两个音频修改计划开始

[English](tutorial.md) · [首页](../README.md)

## 1. 连接助手

使用 Python 3.10 或更高版本执行[首页安装命令](../README.md#quick-start--快速开始)。如果客户端使用带有 `mcpServers` 的 JSON 配置，将下面的条目合并到现有配置里。把示例路径替换为安装时输出的绝对路径，JSON 中可用正斜杠。图形界面客户端可选择 stdio，分别填写启动程序和两个参数。

```json
{
  "mcpServers": {
    "batchweaponiser": {
      "command": "C:/AudioTools/BatchWeaponiser/.venv/Scripts/batchweaponiser-mcp.exe",
      "args": ["--transport", "stdio"]
    }
  }
}
```

重启客户端，请助手列出 BatchWeaponiser 工具。能看到 `wwise_status` 和 `fmod_status` 就可以开始。第 2、3 节的离线练习无需打开制作软件。示例中的 JSON 是传给指定工具的参数。请关闭写入工具的自动批准。

## 2. 预览 Wwise 音量修改

> 用 preview_set_properties 起草计划，把 DemoUI 的 Volume 设为 −3 dB。列出目标和新值，停在预览，不执行、不保存。

如果客户端支持直接调用工具，向 `preview_set_properties` 传入以下参数。

```json
{
  "request": "Preview DemoUI volume",
  "changes": [
    {
      "target": "\\Actor-Mixer Hierarchy\\Default Work Unit\\DemoUI",
      "property": "Volume",
      "value": -3
    }
  ]
}
```

结果应显示 `target = wwise`，包含一条 `set_property` 操作。这里的 −3 dB 是目标值。将完整返回结果作为 `plan` 传给 `validate_operation_plan`，同时指定 `check_wwise=false`，即可离线检查结构。示例中的对象为虚构对象。

要在线核对，请在 Wwise 中打开已保存的工程副本并启用 WAAPI。调用 `wwise_status` 核对工程路径。给 `inspect_object_tree` 传入已有的 `object_path`，从结果中复制真实对象路径替换示例，重新起草并用 `check_wwise=true` 校验。

## 3. 起草 FMOD 事件文件夹计划

> 用 draft_fmod_operation_plan 预览在 event:/ 下新建 DemoUI 文件夹。显示受影响路径，停在草案阶段。

向 `draft_fmod_operation_plan` 传入以下参数。

```json
{
  "request": "Preview a DemoUI event folder",
  "operations": [
    {
      "id": "folder",
      "type": "create_event_folder",
      "parent_folder": "event:/",
      "name": "DemoUI"
    }
  ]
}
```

结果应显示 `target = fmod`，包含一条 `create_event_folder` 操作。在 `fmod_preview.declared_targets` 中应看到 `event:/`。将完整计划传给 `validate_fmod_operation_plan`，指定 `check_fmod=false` 做离线检查。

要在线查看，请在 FMOD Studio 中打开已保存的工程副本，启用 Script Server，默认使用本机 TCP 3663 端口。调用 `fmod_status`，再用 `limit=10` 调用 `list_fmod_events`。核对工程并检查是否有同名文件夹，再用 `check_fmod=true` 校验。

## 4. 执行前复核

- **FMOD Bridge**。写入前先调用 `check_fmod_bridge`。如果缺失，用 `install_fmod_bridge` 预览安装。将 .fspro 文件的完整绝对路径填入 `confirm_project_path`，指定 `scope="project"` 和 `dry_run=true`。这个范围会把脚本装入团队共享的工程 Scripts 目录。核对拟写入文件和冲突，批准后保持路径和范围不变，带上返回的一次性令牌，将 `dry_run` 改为 `false` 执行，再检查一次。版本不匹配时请先预览 `upgrade_fmod_bridge`。
- **执行计划**。Wwise 使用 `apply_operation_plan`，FMOD 使用 `apply_fmod_operation_plan`。输入完整的已校验计划、准确的工程路径和 `dry_run=true`。检查警告、文件改动和需要确认的事项。遇到报错或不支持的操作就停止。明确批准后，使用本次预览返回的新令牌和 `dry_run=false` 执行已核准的请求。不要将令牌写进配置。
- **检查结果**。回读对象并核对文件差异，再决定是否保存。FMOD 的保存和构建分别确认。若调用超时，先查工程和执行报告，确认是否已有文件改动，再决定是否重试。

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 看不到工具 | 用配置里的可执行文件运行 `--help`，核对绝对路径并重启客户端。手动启动 stdio 时，程序会安静地等待输入。 |
| 能列出工具，连不上制作软件 | 核对已打开的工程和相应的 WAAPI 或 Script Server 设置。 |
| 校验失败或令牌过期 | 检查对象路径、工程身份和未保存改动。解决原因后重新预览。 |
