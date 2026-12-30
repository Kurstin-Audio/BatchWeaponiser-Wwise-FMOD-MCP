"""Read WAAPI metadata without guessing field names or accepting query expressions."""
import re


def resolve(service, ref):
    obj = service.get_object(ref, ["id", "type", "name", "path", "parent"])
    if not obj or not obj.get("id"):
        raise ValueError(f"Wwise object not found: {ref}")
    return obj


def inspect(service, ref, fields=None):
    obj = resolve(service, ref)
    raw = service.call("ak.wwise.core.object.getPropertyAndReferenceNames", {"object": obj["id"]})
    names = sorted({key for key in service._property_names_from(raw)
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)})
    selected = names if fields is None else fields
    missing = set(selected) - set(names)
    if missing:
        raise ValueError(f"Unknown native fields on {ref}: {sorted(missing)}")
    values = {}
    for start in range(0, len(selected), 48):
        keys = selected[start:start + 48]
        row = service.get_object(obj["id"], ["id", *["@" + k for k in keys]])
        if not row or row.get("id") != obj["id"]:
            raise ValueError("Wwise object changed during field inspection")
        values.update({k: row["@" + k] for k in keys if "@" + k in row})
    kinds = {}
    groups = raw.get("return", raw)
    for key, value in values.items():
        if isinstance(value, dict) and value.get("id"):
            kinds[key] = "reference"
        elif type(value) in (str, int, float, bool):
            kinds[key] = "property"
        if isinstance(groups, dict):
            for kind, group in (("reference", "references"), ("property", "properties")):
                if key in groups.get(group, []):
                    kinds[key] = kind
    return dict(object=obj, fields=names, values=values, inferred_kinds=kinds,
                unreadable=sorted(set(selected) - values.keys()))


def check_previous(service, data):
    """Recheck only plans generated with an explicit field precondition."""
    if "native_previous" not in data:
        return
    key = data.get("property") or data["reference"]
    row = inspect(service, data["target"], [key])
    old = data["native_previous"]
    current = row["values"].get(key)
    if key not in row["values"] or current != old or isinstance(old, bool) != isinstance(current, bool):
        raise ValueError(f"Wwise {key} changed since drafting. Inspect and draft again.")
