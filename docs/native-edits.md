# 原生对象编辑 / Native object editing

## 中文

让 Agent 先调用 `inspect_native_objects`，只传 `target` 就能离线查看字段规则、示例和高级操作的必填参数。有对象路径或 ID 时传入 `refs`，可选 `fields` 缩小读取范围。读取到的字段可能只读。Wwise 从当前对象查询字段，FMOD 展示属性和关系目标。未连接后端时不能验证工程状态。

可以直接告诉 Agent “找出选中事件里的音块，把指定音块起点改为 0.2 秒、长度改为 1.1 秒。先给我看修改前后的值和影响范围，不要执行。” FMOD 可先用 `inspect_fmod_event_graph` 找到音块和所属事件的 GUID。

调用 `draft_native_edits` 生成草稿，示例见下方。一次最多指定 100 个目标，同一对象的字段合并到一个 `changes`。Wwise 支持以原生字段名修改标量、引用，以及用 `name`、`parent` 重命名或移动。字段名不带 @。未设置的引用须显式列入 `references`。创建时名称冲突会失败。

FMOD 默认编辑 Event，指定 `event` 后，`refs` 指向该事件内的对象。关系目标用小写带大括号的 GUID。**banks 是完整目标列表，空数组会移除全部分配。** 可分别创建 Event、EventFolder、Bank 或 MixerGroup。单个图属性或引用、实例上限、参数表插入和 Command 启停各自单独起草。恢复 Command 需要明确指定原有的概率和开关。实例上限仅支持 1、2、4，不证明运行时实际播放数量。

按返回的 `validate` 工具逐份检查原始 `plans`。Wwise 要确认 `wwise_checked` 为真且校验成功。FMOD 对事件编辑先读实机校验返回的 `required_scope`。其余计划参考同序的 `review_by_plan`，单独确认创建位置、字段、引用目标和影响范围，再提供 `authorization_scope`。修改实例上限需确认 Event 和实际 Mixer 的 maxInstances。草稿和提示不授予权限。

经用户确认后，用返回的 `apply` 工具先 dry-run，核对工程路径、计划和影响范围，再用原计划及一次性令牌执行。FMOD 各份计划独立，不能保证整批撤销。前一项变更影响后续状态时重新起草。保存与构建需要单独授权。高级操作请按 `advanced_draft` 的工具说明处理，签名清单不保证当前版本可执行。

## Examples / 示例

Wwise · 批量调整音量和输出 / Adjust volume and output together

```json
{
  "target": "wwise",
  "request": "Adjust two sounds",
  "edits": [
    {"refs": ["<sound A>", "<sound B>"], "changes": {"Volume": -3, "OutputBus": "<bus>"}, "references": ["OutputBus"]}
  ]
}
```

FMOD · 多份独立草稿 / Separate plans

```json
{
  "target": "fmod",
  "request": "Review authoring edits",
  "edits": [
    {"create": "Event", "parent": "event:/", "name": "Shot"},
    {"refs": ["<event A>"], "changes": {"volume": -3, "output": "<bus GUID>"}},
    {"event": "<event B>", "refs": ["<sound GUID>"], "changes": {"start": 0.2, "length": 1.1}},
    {"refs": ["<event C>"], "changes": {"maxInstances": 2}},
    {"event": "<event D>", "refs": ["<modulator GUID>"], "changes": {"attackTime": 20}},
    {"event": "<event E>", "refs": ["<command GUID>"], "changes": {"commandEnabled": false}},
    {"event": "<event F>", "refs": ["<track GUID>"], "changes": {"parameterInstrument": {"parameter": "<proxy GUID>", "target_event": "<event GUID>", "parameter_value": 0}}}
  ]
}
```

## English

Ask your agent to call `inspect_native_objects` with only `target` for offline capabilities, examples and required inputs for advanced operations. Add `refs` for live objects and optionally `fields` to narrow the result. Wwise reads the object's native field names. FMOD shows properties and relationship destinations. Some fields may be read-only.

Try asking “Find the instrument in this event, set its start to 0.2 seconds and length to 1.1 seconds. Show me the before and after values and affected objects before applying anything.” For FMOD, use `inspect_fmod_event_graph` to find the owner Event and instrument GUIDs.

Replace the placeholders above and call `draft_native_edits`. Use up to 100 targets and combine fields for each object. Wwise accepts scalar fields and references without @, plus `name` and `parent`. Declare unset references in `references`. Creation fails on Wwise name conflicts.

FMOD edits Events by default. Add `event` to target instruments or graph nodes in that Event. Use lowercase braced GUIDs for relationship destinations. **banks replaces all assignments. An empty list clears them.** Create Event, EventFolder, Bank or MixerGroup objects individually. Draft graph fields, references, instance limits, parameter instruments and command toggles separately. Restoring a command requires its original probability and enabled flag. Limits of 1, 2 and 4 refer to authoring settings only.

Run the returned `validate` tool on each original plan. For Wwise check both validation success and `wwise_checked`. FMOD Event edits expose `required_scope` during live validation. For other operations, use the corresponding `review_by_plan` entry to review creation parents, fields and destinations before supplying independent authorization. Instance limits require the owner Event and the physical mixer's maxInstances field. Drafts confer no authority.

After approval, dry-run the returned `apply` tool, verify the project path and scope, then execute with the original plan and one-use token. FMOD plans are independent. Re-draft if earlier edits change later inputs. Saving and building require separate approval. Consult the indicated `advanced_draft` tool for specialized operations. A listed signature does not guarantee execution support.
