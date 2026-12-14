"""Stage copyPlaylistModes CAS graphs over the official JSON/TCP chunk protocol.

Unframed official TCP evaluate was measured (Studio 2.03.14, 2026-11-18) to
fire once 65536 request bytes have arrived. Inlining both CAS graphs in one
copyPlaylistModes script (the 0808 public plan was 109,356 wire bytes) is
therefore unsafe. This helper keeps the full graphs: when the inlined call
would exceed that measured bound, it stages them with transfer_json_object
(512-byte hex chunks, SHA-256, nonce, one-time, no retry) and then sends a
short copyPlaylistModes that consumes the committed receipt. It does not
invent a Studio API or drop CAS proof.
"""
from __future__ import annotations

import json
import secrets

from batchweaponiser.fmod.fmod_core import (
    BRIDGE_GLOBAL,
    OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES,
)
from batchweaponiser.fmod.fmod_json_transfer import transfer_json_object

NONCE_PLACEHOLDER = "0" * 64


def estimated_call_bridge_wire_bytes(fn: str, args: dict) -> int:
    """Same framing call_bridge uses: ensure_ascii JSON plus one trailing newline."""
    payload = dict(args)
    payload["nonce"] = NONCE_PLACEHOLDER
    script = (
        BRIDGE_GLOBAL
        + "."
        + fn
        + "("
        + json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        + ")"
    )
    return len((script + "\n").encode("utf-8"))


def live_mode_graph_identity(adapter) -> tuple[str, str]:
    info = adapter.check_connection()
    if not getattr(info, "connected", False):
        raise ValueError("Mode-graph transfer requires a connected Studio identity")
    project = str(getattr(info, "project_path", "") or "")
    details = getattr(info, "details", None) or {}
    workspace = str(details.get("workspace_id") or "")
    if not project or not workspace:
        raise ValueError("Mode-graph transfer identity is incomplete")
    return project, workspace


class PlaylistModeCopyReceipt(dict):
    """Official copy receipt with a detached, redacted public transfer record."""

    __slots__ = ("graph_transfer",)

    def __init__(self, receipt, graph_transfer):
        super().__init__(receipt)
        self.graph_transfer = dict(graph_transfer)


def public_mode_graph_transfer_receipt(*, staged, evidence=None):
    """Non-secret transfer fields for a public operation receipt.

    Includes the chunk nonce, SHA-256, complete length, and one-time commit
    result. Never includes modeGraphSessionKey or an apply/spend token.
    """
    forbidden = ("modeGraphSessionKey", "session_key", "token", "apply_token", "confirmation")
    if not staged:
        receipt = dict(staged=False, inline=True, committed=False, one_time=False)
    else:
        evidence = evidence or {}
        manifest = evidence.get("manifest") or {}
        receipt = dict(
            staged=True,
            inline=False,
            nonce=manifest.get("nonce"),
            sha256=manifest.get("sha256"),
            bytes=manifest.get("bytes"),
            committed=bool(evidence.get("completed") is True and evidence.get("phase") == "complete"),
            one_time=True,
        )
    if any(key in receipt for key in forbidden):
        raise ValueError("Public mode-graph transfer receipt must not include replayable tokens")
    return receipt


def call_copy_playlist_modes(adapter, args: dict, *, kind: str = "write"):
    """Call copyPlaylistModes, staging CAS graphs when the unframed wire would overflow."""
    payload = dict(args)
    if "beforeGraph" not in payload or "sourceGraph" not in payload:
        raise ValueError("Mode copy requires beforeGraph and sourceGraph")
    if estimated_call_bridge_wire_bytes("copyPlaylistModes", payload) <= OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
        receipt = adapter.call_bridge("copyPlaylistModes", payload, kind=kind)
        if type(receipt) is not dict:
            raise ValueError("Mode copy receipt must be an object")
        return PlaylistModeCopyReceipt(receipt, public_mode_graph_transfer_receipt(staged=False))

    project_file, workspace_id = live_mode_graph_identity(adapter)
    graphs = {
        "beforeGraph": payload.pop("beforeGraph"),
        "sourceGraph": payload.pop("sourceGraph"),
    }
    session_key = secrets.token_hex(32)
    evidence: dict = {}

    def guard():
        current_project, current_workspace = live_mode_graph_identity(adapter)
        if current_project != project_file or current_workspace != workspace_id:
            raise ValueError("Mode-graph transfer project/workspace changed")

    def dispatch(operation, message):
        if operation == "begin":
            return adapter.call_bridge(
                "beginPlaylistModeGraphTransfer",
                {
                    "planId": payload["planId"],
                    "operationId": payload["operationId"],
                    "projectFile": project_file,
                    "workspaceId": workspace_id,
                    "modeGraphSessionKey": session_key,
                    "transfer": message,
                },
                kind=kind,
            )
        return adapter.call_bridge(
            "transferPlaylistModeGraphs",
            {
                "planId": payload["planId"],
                "operationId": payload["operationId"],
                "modeGraphSessionKey": session_key,
                "operation": operation,
                "chunk": message,
            },
            kind=kind,
        )

    receipt = transfer_json_object(graphs, dispatch=dispatch, guard=guard, evidence=evidence)
    payload["graphTransfer"] = {
        "nonce": receipt["nonce"],
        "bytes": receipt["received"],
        "sha256": receipt["sha256"],
    }
    payload["modeGraphSessionKey"] = session_key
    if estimated_call_bridge_wire_bytes("copyPlaylistModes", payload) > OFFICIAL_UNFRAMED_EVAL_MAX_WIRE_BYTES:
        raise ValueError("Staged copyPlaylistModes call still exceeds the unframed eval buffer")
    official = adapter.call_bridge("copyPlaylistModes", payload, kind=kind)
    if type(official) is not dict:
        raise ValueError("Mode copy receipt must be an object")
    return PlaylistModeCopyReceipt(official, public_mode_graph_transfer_receipt(staged=True, evidence=evidence))
