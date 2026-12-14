"""Official 2.03.14 plug-in effect creation and effect-chain placement.

Factory: studio.project.workspace.createPlugin(identifier)
    FMOD Studio User Manual 2.03.14 (2026-05-28), Project.Workspace.
    identifier must match an FMOD_DSP_DESCRIPTION name.
    Returns a plug-in effect or a plug-in instrument ManagedObject.

Availability: studio.project.findAvailablePlugins()
    Official Project API; lists available plugin names.

Placement: official MixerBusEffectChain.addEffect allowlist in 2.03.14 still
accepts only builtin effect type strings, an EffectPreset, or a shared
MixerEffect -- not a plugin identifier or a freshly created plugin. Staff
engineer Leah_FMOD (2023-10-26 01:14 UTC, 09:14 Asia/Shanghai) documented the
remaining path: pluginEffect.owner = event.masterTrack.mixerGroup.effectChain,
using the official ManagedObject ToOne relationship assignment
(ManagedObject.%relationship_name% = destination).

This module only admits plug-in *effects* placed on the new Event's master
track effect chain. Plug-in *instruments*, parameter writes, and invented
addEffect signatures are refused. Live Studio admission stays closed.
"""
from __future__ import annotations

import re
from typing import Any

from batchweaponiser.fmod.fmod_project_identity import same_bound_project

PLUGIN_EFFECT_OPERATION = "add_event_plugin_effect"
PLUGIN_EFFECT_ENTITY = "PluginEffect"
# Official staff example identifier; not a complete catalog. Offline tests may
# use it. Live admission still requires findAvailablePlugins() at execution.
OFFICIAL_EXAMPLE_PLUGIN_IDENTIFIER = "Resonance Audio Source"
_IDENTIFIER_RE = re.compile(r'^(?=.*[^\s])[^/\\\x00-\x1f\x7f]{1,128}$')
_ALLOWED_FIELDS = frozenset({"event", "plugin_identifier", "declared_targets", "touches_metadata", "touches_disk"})


def is_safe_plugin_identifier(value: Any) -> bool:
    return isinstance(value, str) and _IDENTIFIER_RE.match(value) is not None


def validate_plugin_effect_fields(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    extra = set(data) - _ALLOWED_FIELDS
    if extra:
        errors.append(
            "add_event_plugin_effect has unknown fields; plugin parameters, name, track, "
            "instrument placement and invented addEffect arguments are not accepted: "
            + ", ".join(sorted(map(str, extra)))
        )
    identifier = data.get("plugin_identifier")
    if not is_safe_plugin_identifier(identifier):
        errors.append(
            "plugin_identifier must be a 1-128 character FMOD_DSP_DESCRIPTION name "
            "without slashes or control characters"
        )
    event = data.get("event")
    if not isinstance(event, str) or not event.startswith("op:"):
        errors.append("event must be an exact prior create_event operation, not an existing object")
    return errors



def _inspect_effect_graph(adapter, event_id):
    """Prefer the official master-chain census over playlist/path-preservation graphs."""
    inspect_chain = getattr(adapter, "inspect_event_master_effect_chain", None)
    if inspect_chain is not None:
        try:
            graph = inspect_chain(event_id) if getattr(inspect_chain, "__code__", None) and inspect_chain.__code__.co_argcount == 1 else inspect_chain(ref=event_id)
        except TypeError:
            graph = inspect_chain(ref=event_id)
        return graph
    inspect = getattr(adapter, "inspect_event_playlists", None) or getattr(adapter, "inspect_event_graph", None)
    if inspect is None:
        raise ValueError("effect readback needs an event graph inspector")
    return inspect(event_id) if getattr(inspect, "__code__", None) and inspect.__code__.co_argcount == 1 else inspect(ref=event_id)

def verify_plugin_effect_readback(adapter, plan, created_refs, operation_results, identity):
    """Confirm the new PluginEffect is owned by the new Event master effect chain."""
    result = {"passed": False, "problems": []}
    try:
        ops = [op for op in plan.operations if op.enabled and op.type == PLUGIN_EFFECT_OPERATION]
        if not ops:
            result["passed"] = True
            return result
        for op in ops:
            event_ref = op.data["event"]
            event_id = created_refs.get(event_ref)
            effect_id = created_refs.get("op:" + op.id)
            row = next((item for item in operation_results if item.get("id") == op.id), None)
            if not event_id or not effect_id:
                raise ValueError("plugin effect creation refs are missing")
            if not isinstance(row, dict) or not isinstance(row.get("details"), dict):
                raise ValueError("plugin effect receipt is missing")
            details = row["details"]
            if details.get("id") != effect_id or details.get("entity") != PLUGIN_EFFECT_ENTITY or details.get("isValid") is not True:
                raise ValueError("plugin effect receipt does not match the created PluginEffect")
            graph = _inspect_effect_graph(adapter, event_id)
            if not isinstance(graph, dict):
                raise ValueError("plugin effect graph is unreadable")
            if graph.get("observed_stable") is False or graph.get("complete") is False:
                raise ValueError("plugin effect graph is incomplete")
            if not same_bound_project(graph.get("project_path") or graph.get("project_file"), graph.get("workspace_id"), identity):
                raise ValueError("plugin effect graph identity disagrees")
            nodes = {str(node["id"]): node for node in graph.get("nodes") or [] if isinstance(node, dict) and node.get("id")}
            event = nodes.get(event_id)
            effect = nodes.get(effect_id)
            if not event or event.get("entity") != "Event":
                raise ValueError("plugin effect Event is missing from the graph")
            if not effect or effect.get("entity") != PLUGIN_EFFECT_ENTITY or effect.get("isValid") is False:
                raise ValueError("created PluginEffect is missing or invalid")
            def dest(node, name):
                rel = (node.get("relationships") or {}).get(name) or {}
                values = rel.get("destinations") or []
                return values
            def one(node, name):
                values = dest(node, name)
                return values[0] if len(values) == 1 else None
            master_id = one(event, "masterTrack")
            master = nodes.get(master_id) if master_id else None
            if not master:
                raise ValueError("new Event is missing masterTrack")
            mixer_id = one(master, "mixerGroup")
            mixer = nodes.get(mixer_id) if mixer_id else None
            chain_id = one(mixer, "effectChain") if mixer else None
            chain = nodes.get(chain_id) if chain_id else None
            if not chain or chain.get("entity") != "MixerBusEffectChain":
                raise ValueError("master track is missing MixerBusEffectChain")
            if one(effect, "owner") != chain_id:
                raise ValueError("PluginEffect.owner is not the master effect chain")
            if effect_id not in dest(chain, "effects"):
                raise ValueError("master effect chain does not contain the new PluginEffect")
        result["passed"] = True
    except Exception as exc:
        result["problems"].append(str(exc))
    return result
