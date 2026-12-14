# Your first two audio plans

[中文](tutorial.zh-CN.md) · [Home](../README.md)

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
