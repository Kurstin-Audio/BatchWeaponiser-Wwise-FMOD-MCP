# 从两个音频修改计划开始

[English](tutorial.md) · [首页](../README.md) · [原生编辑指南](native-edits.md)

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

## FMOD 分档限声和 KeyOff

`nest_stage_pairs` 适用于已保存、无待保存修改且已停止播放的事件。母事件不限实例数，没有参数页和内部事件。每轨按顺序放一段带音量 ADSR、开启 Async 和 Cut 的非循环蓄力，再接一段同步打击。两段都按轨道顺序匹配同一档位，从 1 开始。所有打击在共用 Sustain Point 后 1 毫秒、蓄力音块结束处开始。使用局部标签型 GameParameter 的 GUID，档位参数需覆盖所有轨道编号，并保留索引 0 用于释放。

用 `draft_fmod_operation_plan` 说明用途，单独传入以下操作。请替换两个示例 GUID。

```json
[{
  "type": "nest_stage_pairs",
  "event": "{00000000-0000-0000-0000-000000000001}",
  "stage_parameter": "{00000000-0000-0000-0000-000000000002}"
}]
```

1. 将原始草稿传入 `validate_fmod_operation_plan`，开启 `check_fmod`。核对目标事件、音源、包络及将替换的音块。逐一确认授权后，在 `authorization_scope` 中仅提供 `event` 和按预览顺序排列的 `replace_sounds`。
2. 将原始草稿、`confirm_project_path` 和授权范围传入 `apply_fmod_operation_plan`，先用 `dry_run=true` 预览。确认替换范围并接受操作无事务保护后，在预览时同时将 `ack_metadata_changes` 和 `ack_no_transaction` 设为 true，取得一次性令牌。
3. 保持草稿、工程路径、授权范围和确认项不变，传入令牌并设 `dry_run=false`。检查待保存内容后单独保存。操作中断时先核对 Studio 和快照。工具不会自动回滚、保存或构建。

每次播放前设定档位，保持到 KeyOff。释放时，母事件将本实例的档位归零并触发打击。预览时核对 `keyoff` 的目标和值。旧版双参数设计若要保留原档位，可显式提供 `phase_parameter`，另用局部三标签参数，初始索引为 1，释放索引为 2。每档内部事件同时只接受一个实例，禁止抢占。蓄力只播一次，空时间线负责等待，打击通过独立时间线保留裁剪和淡出。同档播完可再次触发，每轮去重由游戏逻辑负责。

## 编辑或删除 FMOD 已有事件

先停止播放目标事件，并处理工程里待保存的改动。每次确认只给 `draft_fmod_operation_plan` 传一条操作。将示例 GUID 换成目标事件的实际 GUID。

```json
[{"type":"edit_event","event":"{00000000-0000-0000-0000-000000000001}","changes":{"volume":-6,"note":"UI"}}]
```

一次可修改多个字段，包括名称、备注、主轨音量和音高、文件夹 GUID、输出总线 GUID 和 Bank 列表。`banks` 会替换全部分配，空数组表示清空。编辑音块时，在 `event` 同级传入 `instrument` GUID，在 `changes` 中指定 start、length、volume 等音块属性。删除整个事件时使用 `delete_event`，只指定事件 GUID，省略 changes。源音频文件会保留。

用 `validate_fmod_operation_plan` 并设置 `check_fmod=true`。请用户核对目标、修改前后值或删除范围及引用。确认后，用原草稿调用 `apply_fmod_operation_plan`，传入准确的 `confirm_project_path`，把核对过的 `required_scope` 作为 `authorization_scope`，将 `dry_run`、`ack_metadata_changes`、`ack_no_transaction` 均设为 true。再将 `dry_run` 改为 false，并把 `confirmation.token` 作为 `token` 执行。检查结果后单独保存。操作中断时先核对 Studio 和快照，系统不会自动回滚。
