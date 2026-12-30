# Your first two audio plans

[中文](tutorial.zh-CN.md) · [Home](../README.md) · [Native editing guide](native-edits.md)

## 1. Connect your assistant

Run the [installation commands](../README.md#quick-start--快速开始) with Python 3.10 or newer. For clients using JSON with `mcpServers`, merge the entry below into the existing configuration. Replace the example executable path with the absolute path you printed. Use forward slashes in JSON. In a graphical client choose stdio and enter the same command and two arguments separately.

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

Restart the client and ask it to list BatchWeaponiser tools. Look for `wwise_status` and `fmod_status`. You can leave both authoring applications closed for steps 2 and 3. These examples pass arguments to named tools in the client. Keep automatic approval for write tools disabled.

## 2. Preview a Wwise volume change

> Use preview_set_properties to set DemoUI's Volume to −3 dB in a draft. Show the target and proposed value. Stop before applying or saving.

Use these arguments for `preview_set_properties` if your client offers direct calls.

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

Expect `target = wwise`, one `set_property` operation and a value of −3. This sets an absolute value. Pass the entire returned plan to `validate_operation_plan` as `plan` with `check_wwise=false` to check its structure offline. The example object is fictional.

For a live check, open a saved project copy in Wwise with WAAPI enabled. Call `wwise_status` and verify the project path. Use `inspect_object_tree` with an existing `object_path`, copy a real object's path into the example, then regenerate and validate with `check_wwise=true`.

## 3. Draft an FMOD event folder

> Use draft_fmod_operation_plan to preview creating DemoUI under event:/. Show the affected paths and stop at the draft.

Call `draft_fmod_operation_plan` with these arguments.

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

Expect `target = fmod` and one `create_event_folder` operation. Inspect `fmod_preview.declared_targets` for `event:/`. Pass the whole plan to `validate_fmod_operation_plan` with `check_fmod=false` for offline validation.

For live inspection, open a saved project copy in FMOD Studio and enable its Script Server (default local TCP port 3663). Check `fmod_status`, then call `list_fmod_events` with `limit=10`. Verify the open project and check for existing folders before using `check_fmod=true`.

## 4. Review before writing

- **FMOD Bridge**. Run `check_fmod_bridge` before writing. If missing, preview `install_fmod_bridge` with the exact absolute .fspro path as `confirm_project_path`, `scope="project"` and `dry_run=true`. This scope places the script in the project's shared Scripts folder. Review the proposed file and any conflicts. Only after approval, repeat with the same scope and path, the returned one-time token and `dry_run=false`. Check again. For a version mismatch, preview `upgrade_fmod_bridge`.
- **Apply**. Use `apply_operation_plan` for Wwise or `apply_fmod_operation_plan` for FMOD. Supply the full validated plan, the exact project path and `dry_run=true`. Review warnings, file changes and required acknowledgements. Stop on errors or unsupported operations. Only after explicit approval, repeat the approved request with its fresh token and `dry_run=false`. Never store tokens in configuration.
- **Verify**. Read back affected objects and inspect file changes before deciding to save. Keep FMOD Save and Build separate. If a call times out, check the project and report before retrying. An operation may already have changed files.

## Troubleshooting

| Symptom | Next check |
| --- | --- |
| No tools | Run the configured executable with `--help`. Verify the absolute path and restart the client. A manually started stdio process waits silently for input. |
| Tools listed, backend unavailable | Check the open project and the corresponding WAAPI or Script Server setting. |
| Validation fails or token expires | Check the object path, project identity and unsaved changes. Generate a fresh preview after correcting the cause. |

## FMOD stage pairs and KeyOff

Use `nest_stage_pairs` on a saved, clean project with the event stopped. Each track must contain one non-looping async cutoff charge with a volume ADSR and one synchronous hit, both conditioned on the same numbered stage (1, 2, … in track order). All hits start 1 ms after a shared sustain point at the end of the charge region. The parent must have unlimited instances and no parameter sheets or nested events. Use a local labeled GameParameter ID including braces. Reserve index 0 for release. The stage selector must cover every numbered track.

Pass this single operation to `draft_fmod_operation_plan` with a descriptive request. Replace all example IDs.

```json
[{
  "type": "nest_stage_pairs",
  "event": "{00000000-0000-0000-0000-000000000001}",
  "stage_parameter": "{00000000-0000-0000-0000-000000000002}"
}]
```

1. Run `validate_fmod_operation_plan` with the original draft and `check_fmod=true`. Review the event, sources, envelopes and ordered list of instruments to replace. Independently confirm the event and each sound before supplying `authorization_scope` with exactly `event` and `replace_sounds` in that order of sounds.
2. Pass the original draft, `confirm_project_path` and that scope to `apply_fmod_operation_plan` with `dry_run=true`. After approving the replacement and lack of transactions, set both `ack_metadata_changes` and `ack_no_transaction` to true on the dry run to obtain a one-use token.
3. Repeat with the same draft, scope, path and acknowledgments, the token, and `dry_run=false`. Inspect pending changes before saving separately. On interruption, inspect Studio and the snapshot before trying again. Apply has no automatic rollback, Save or Build.

Set the stage before starting each instance. Keep it fixed until KeyOff resets that instance’s stage to 0 and triggers its hit. Check the preview’s `keyoff` target and value. To keep the stage unchanged in an older two-parameter design, supply the optional `phase_parameter` GUID for a separate local three-label parameter with initial index 1 and release index 2. Each nested stage accepts one active instance with stealing disabled. The charge plays once while an empty timeline waits. A nested hit timeline preserves the trim and fade. A completed stage can play again. Enforce once per round in game logic.

## Edit or delete a saved FMOD event

Stop the event and resolve pending project changes first. Use one operation in `draft_fmod_operation_plan` per confirmation. Replace the sample GUID with the actual event GUID.

```json
[{"type":"edit_event","event":"{00000000-0000-0000-0000-000000000001}","changes":{"volume":-6,"note":"UI"}}]
```

Combine name, note, master volume and pitch, folder and output GUIDs, or banks in one edit. The banks array replaces all assignments. An empty array clears them. For an instrument edit, add its GUID as `instrument` beside `event` and use instrument fields such as start, length or volume. To remove the entire event, use `delete_event` with only the event GUID and no changes. This leaves source audio files in place.

Run `validate_fmod_operation_plan` with `check_fmod=true`. Review the target, field changes or deletion scope and incoming references with the user. After approval, call `apply_fmod_operation_plan` with the original draft, exact `confirm_project_path`, reviewed `required_scope` as `authorization_scope`, and `dry_run=true`, `ack_metadata_changes=true`, `ack_no_transaction=true`. Repeat with `dry_run=false` and `confirmation.token` as `token`. Review changes before saving separately. If interrupted, inspect Studio and the snapshot before retrying. There is no automatic rollback.
