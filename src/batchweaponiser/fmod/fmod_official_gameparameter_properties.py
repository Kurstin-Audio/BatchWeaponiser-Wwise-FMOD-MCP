"""Official GameParameter property reads beyond minimum/maximum.

Field names and types come from official entity.document() / entity.properties
on Studio 2.03.14 and from studio.project.parameterType. This module does not
invent UserContinuous: official enum member 0 is User. Write and recovery stay
closed. Schema defaultValue is never substituted for a missing instance value.

Labeled-parameter range documentation says the range is 0 to n, where n is the
index of the last label. That documented last-index convention is always the
bound official rule. The stored-maximum count pattern requires separately
qualified evidence and remains partial in the distributable runtime.
Maximum is never rewritten and labels are never invented.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from batchweaponiser.fmod.fmod_official_property_read import (
    _PARSER_MARK,
    _as_mapping,
    _finite_number,
    official_parameter_range_write_refusal,
    parse_entity_properties_catalog,
    parse_instance_property_map,
)

# Official studio.project.parameterType, scripting-api-reference-project.html
# and live studio.project.parameterType on 2.03.14.
OFFICIAL_PROJECT_PARAMETER_TYPES = {
    "Invalid": -1,
    "User": 0,
    "UserDiscrete": 1,
    "UserEnumeration": 2,
    "Distance": 3,
    "Direction": 4,
    "Elevation": 5,
    "EventConeAngle": 6,
    "EventOrientation": 7,
    "Speed": 8,
    "SpeedAbsolute": 9,
    "DistanceNormalized": 10,
}
OFFICIAL_PROJECT_PARAMETER_TYPE_NAMES = {
    number: name
    for name, number in OFFICIAL_PROJECT_PARAMETER_TYPES.items()
    if name != "Invalid"
}
UNBOUND_STORED_MAXIMUM_PROBLEM = (
    "enumeration label range matches the stored-maximum count convention, but that convention is not bound to an evidenced official source"
)


def lexical_canonical_project_path(value: Any) -> str | None:
    """Lexically normalize an absolute project path without trusting suffixes."""
    if type(value) is not str:
        return None
    raw = value.strip()
    if not raw or "\x00" in raw:
        return None
    if any(part == ".." for part in raw.replace("\\", "/").split("/")):
        return None
    try:
        path = Path(raw)
    except (OSError, ValueError):
        return None
    if not path.is_absolute():
        return None
    try:
        normalized = os.path.normpath(str(path))
    except (OSError, ValueError):
        return None
    if any(part == ".." for part in Path(normalized).as_posix().split("/")):
        return None
    if not os.path.isabs(normalized):
        return None
    try:
        absolute = os.path.abspath(normalized)
    except (OSError, ValueError):
        return None
    if any(part == ".." for part in Path(absolute).as_posix().split("/")):
        return None
    return os.path.normcase(absolute).replace("\\", "/")


def official_parameter_type_write_permitted() -> bool:
    return False


def official_parameter_type_name(value: Any, *, enum_map: Mapping[str, Any] | None = None) -> str | None:
    names = dict(OFFICIAL_PROJECT_PARAMETER_TYPE_NAMES)
    if enum_map:
        for name, number in dict(enum_map).items():
            if type(name) is str and name != "Invalid" and type(number) is int and type(number) is not bool:
                names[number] = name
    if type(value) is int and type(value) is not bool:
        return names.get(value)
    if type(value) is str and value in OFFICIAL_PROJECT_PARAMETER_TYPES and value != "Invalid":
        return value
    return None


def official_parameter_type_number(value: Any, *, enum_map: Mapping[str, Any] | None = None) -> int | None:
    types = dict(OFFICIAL_PROJECT_PARAMETER_TYPES)
    if enum_map:
        for name, number in dict(enum_map).items():
            if type(name) is str and type(number) is int and type(number) is not bool:
                types[name] = number
    if type(value) is int and type(value) is not bool and value in OFFICIAL_PROJECT_PARAMETER_TYPE_NAMES:
        return value
    if type(value) is str and value in types and value != "Invalid":
        return types[value]
    return None


DEFINITION_FIELDS = (
    "parameterType",
    "minimum",
    "maximum",
    "initialValue",
    "enumerationLabels",
    "isGlobal",
)
WRITE_REFUSAL = (
    official_parameter_range_write_refusal()
    + " Official GameParameter initialValue, parameterType, enumerationLabels, "
    "and isGlobal reads are also not a write grant."
)


def _instance_field(instance_map: Mapping[str, Any] | None, dotted: Mapping[str, Any] | None, name: str) -> dict[str, Any]:
    props = (_as_mapping(instance_map) or {}).get("properties")
    props = props if isinstance(props, Mapping) else {}
    instance = _as_mapping(props.get(name))
    dotted_value = None if dotted is None else dotted.get(name)
    official_mp = instance is not None and instance.get("present") is True and "value" in instance
    value = instance.get("value") if official_mp else dotted_value
    omitted = instance is not None and instance.get("present") is False
    unreadable = instance is not None and (instance.get("omitted") is True or "error" in instance)
    return {
        "managed_property_read": official_mp,
        "omitted": omitted is True or unreadable is True,
        "data_type": None if instance is None else instance.get("dataType"),
        "schema_or_instance_default": None if instance is None else instance.get("defaultValue"),
        "value": value,
        "dotted_value": dotted_value,
    }


def _string_list(value: Any) -> tuple[list[str] | None, str | None]:
    if value is None:
        return [], None
    if type(value) is not list:
        return None, "enumerationLabels is not a list"
    labels: list[str] = []
    for index, item in enumerate(value):
        if type(item) is not str:
            return None, "enumeration label is not a string at " + str(index)
        labels.append(item)
    if len(set(labels)) != len(labels):
        return None, "enumeration labels are missing or ambiguous"
    return labels, None


def qualify_gameparameter_property_read(
    *,
    catalog: Any = None,
    instance_map: Any = None,
    dotted: Mapping[str, Any] | None = None,
    second_instance_map: Any = None,
    second_dotted: Mapping[str, Any] | None = None,
    identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
    enum_map: Mapping[str, Any] | None = None,
    truncated: bool = False,
    selector_unset_initial_value: bool = False,
) -> dict[str, Any]:
    """Qualify official GameParameter definition-property reads. Not a write grant."""
    problems: list[str] = []
    catalog_data = _as_mapping(catalog)
    catalog_props = (_as_mapping((catalog_data or {}).get("properties")) or catalog_data or {}) if catalog_data is not None else {}
    if catalog is not None and not catalog_props:
        catalog_props = {}
    schema_listed = all(
        isinstance(catalog_props.get(name), Mapping) or name in catalog_props
        for name in DEFINITION_FIELDS
    ) if catalog is not None else False
    if truncated:
        problems.append("official GameParameter property census was truncated")

    first_fields = {name: _instance_field(instance_map, dotted, name) for name in DEFINITION_FIELDS}
    second_fields = None
    if second_instance_map is not None or second_dotted is not None:
        second_fields = {name: _instance_field(second_instance_map, second_dotted, name) for name in DEFINITION_FIELDS}
        if {name: first_fields[name]["value"] for name in DEFINITION_FIELDS} != {
            name: second_fields[name]["value"] for name in DEFINITION_FIELDS
        }:
            problems.append("official GameParameter property receipts changed between official read passes")
    if identity is not None or second_identity is not None:
        a, b = _as_mapping(identity), _as_mapping(second_identity if second_identity is not None else identity)
        if a is None or b is None:
            problems.append("project identity is missing during official GameParameter reads")
        else:
            for key in ("project_path", "workspace_id"):
                left, right = a.get(key) or "", b.get(key) or ""
                if left != right:
                    problems.append("project identity changed during official GameParameter reads")
                    break

    type_field = first_fields["parameterType"]
    type_name = official_parameter_type_name(type_field["value"], enum_map=enum_map)
    type_number = official_parameter_type_number(type_field["value"], enum_map=enum_map)
    type_readable = type_name is not None and type_number is not None
    if type_field["omitted"]:
        problems.append("parameterType was omitted or unreadable; that is not an official empty value")
    elif not type_readable:
        problems.append("parameterType is not an official studio.project.parameterType member")

    numeric_ok = True
    for name in ("minimum", "maximum", "initialValue"):
        field = first_fields[name]
        if field["omitted"]:
            numeric_ok = False
            problems.append(name + " was omitted or unreadable; that is not an official empty number")
        elif name == "initialValue" and selector_unset_initial_value and field["value"] is None:
            # The selector binds trigger slots without substituting a default.
            continue
        elif not _finite_number(field["value"]):
            numeric_ok = False
            problems.append(name + " is not an official finite number")
        if field["managed_property_read"] and field["schema_or_instance_default"] not in (None, "") and field["value"] != field["schema_or_instance_default"]:
            # recorded below as default-differs; never substitute
            pass

    labels, label_error = _string_list(first_fields["enumerationLabels"]["value"])
    labels_omitted = first_fields["enumerationLabels"]["omitted"]
    if labels_omitted:
        problems.append("enumerationLabels were omitted or unreadable; that is not an official empty list")
        labels = None
    elif label_error:
        problems.append(label_error)
        labels = None

    is_global = first_fields["isGlobal"]["value"]
    global_ok = type(is_global) is bool
    if first_fields["isGlobal"]["omitted"]:
        problems.append("isGlobal was omitted or unreadable; that is not an official empty boolean")
        global_ok = False
    elif not global_ok:
        problems.append("isGlobal is not an official boolean")

    range_reversed = False
    initial_outside_numeric_range = False
    initial_not_label_index = False
    last_index_span = False
    stored_maximum_count = False
    labels_consistent = type_name != "UserEnumeration"
    range_convention = None
    range_convention_source = None
    range_convention_unbound = False
    if numeric_ok:
        minimum, maximum, initial = first_fields["minimum"]["value"], first_fields["maximum"]["value"], first_fields["initialValue"]["value"]
        if minimum > maximum:
            range_reversed = True
            problems.append("official readable minimum is greater than maximum; values were not swapped or invented")
        elif initial is not None and not minimum <= initial <= maximum:
            initial_outside_numeric_range = True
            problems.append("parameter initialValue is outside the official numeric minimum/maximum range")
        if type_name in {"UserDiscrete", "UserEnumeration"} and any(
            value != int(value) for value in (minimum, maximum, initial) if value is not None
        ):
            problems.append("discrete/labeled parameter range and default must be integral")
        if type_name == "UserEnumeration" and labels is not None:
            last_index_span = len(labels) == maximum - minimum + 1
            stored_maximum_count = minimum == 0 and len(labels) == maximum
            if not labels:
                problems.append("enumeration labels are missing or ambiguous")
                labels_consistent = False
            elif last_index_span:
                labels_consistent = True
            elif stored_maximum_count:
                labels_consistent = False
                problems.append(UNBOUND_STORED_MAXIMUM_PROBLEM)
            else:
                labels_consistent = False
                problems.append("enumeration label count disagrees with both the documented last-index span and the stored-maximum count convention")
            if initial is not None and (initial != int(initial) or not 0 <= int(initial) < len(labels)):
                initial_not_label_index = True
                problems.append("parameter initialValue is not an index of an official enumeration label")
            if last_index_span:
                range_convention = "documented_last_index"
                range_convention_source = "official_manual"
                range_convention_unbound = False
            elif stored_maximum_count:
                range_convention = "stored_maximum_count"
                range_convention_source = None
                range_convention_unbound = True
        elif type_name != "UserEnumeration" and labels:
            problems.append("enumerationLabels are unexpected on a non-UserEnumeration GameParameter")

    defaults_differ = []
    for name in DEFINITION_FIELDS:
        default = first_fields[name]["schema_or_instance_default"]
        value = first_fields[name]["value"]
        if first_fields[name]["managed_property_read"] and default not in (None, "") and default != value:
            defaults_differ.append(name)

    fields_readable = (
        type_readable
        and numeric_ok
        and global_ok
        and not labels_omitted
        and (labels is not None or type_name != "UserEnumeration")
    )
    qualified = (
        fields_readable
        and (schema_listed or catalog is None)
        and labels_consistent
        and not range_reversed
        and not initial_outside_numeric_range
        and not initial_not_label_index
        and not truncated
        and not any("changed between official read passes" in item or "identity" in item or "omitted or unreadable" in item for item in problems)
    )
    # When no catalog is supplied, do not claim schema listing; qualified may still
    # hold for official instance/dotted reads of documented field names.
    if catalog is not None and not schema_listed:
        qualified = False
        problems.append("official GameParameter entity schema does not list the definition properties")

    return {
        _PARSER_MARK: True,
        "performed": True,
        "qualified": qualified,
        "writes_permitted": False,
        "executable": False,
        "write_contracts_verified": False,
        "recovery_verified": False,
        "official_entity_schema_listed": schema_listed if catalog is not None else None,
        "official_parameter_type_name": type_name,
        "official_parameter_type_number": type_number,
        "user_continuous_is_not_official_parameter_type_name": True,
        "minimum": first_fields["minimum"]["value"] if numeric_ok else None,
        "maximum": first_fields["maximum"]["value"] if numeric_ok else None,
        "initial_value": first_fields["initialValue"]["value"] if numeric_ok else first_fields["initialValue"]["value"],
        "enumeration_labels": labels,
        "is_global": is_global if global_ok else None,
        "fields": first_fields,
        "range_reversed": range_reversed,
        "initial_value_outside_numeric_range": initial_outside_numeric_range,
        "initial_value_not_a_label_index": initial_not_label_index,
        "enumeration_labels_match_documented_last_index_span": last_index_span,
        "enumeration_labels_match_stored_maximum_count": stored_maximum_count,
        "enumeration_labels_consistent": labels_consistent,
        "range_convention": range_convention,
        "range_convention_source": range_convention_source,
        "range_convention_unbound": range_convention_unbound,
        "read_qualified": qualified,
        "read_scope": "official_definition_property_read",
        "qualification_kind": "official_definition_property_read",
        "write_scope": "closed",
        "recovery_scope": "closed",
        "schema_default_differs_from_instance": defaults_differ,
        "schema_default_was_not_substituted_for_instance": True,
        "problems": sorted(set(problems)),
        "reasons": [WRITE_REFUSAL],
    }


def apply_official_type_and_consistency_to_describe_problems(
    *,
    parameter_type_value: Any,
    minimum: Any,
    maximum: Any,
    initial_value: Any,
    labels: Any,
    problems: list[str],
) -> tuple[str | None, list[str]]:
    """Rewrite public describe problems using official type names and label conventions."""
    audit = qualify_gameparameter_property_read(
        dotted={
            "parameterType": parameter_type_value,
            "minimum": minimum,
            "maximum": maximum,
            "initialValue": initial_value,
            "enumerationLabels": labels,
            "isGlobal": True,  # placeholder; caller should already have validated bool separately
        }
    )
    # Do not use the placeholder isGlobal in the returned type; only reuse type/label/range messages.
    filtered = [
        item
        for item in audit["problems"]
        if not item.startswith("isGlobal")
    ]
    # Keep caller problems that are not the superseded generic messages.
    superseded = {
        "parameter type is unknown or unqualified",
        "parameter range is reversed or default is outside its range",
        "enumeration label count disagrees with the parameter range",
        "parameter minimum is unreadable",
        "parameter maximum is unreadable",
        "parameter initialValue is unreadable",
    }
    kept = [item for item in problems if item not in superseded]
    # If caller already said a field is unreadable, official messages may duplicate; unique them.
    merged = list(dict.fromkeys(kept + filtered))
    return audit["official_parameter_type_name"], merged


def public_gameparameter_property_audit(
    audit: Mapping[str, Any],
    *,
    live_provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Public describe payload: read scope is explicit and is not a write grant."""
    data = dict(audit)
    provenance = dict(live_provenance) if isinstance(live_provenance, Mapping) else None
    read_qualified = data.get("read_qualified", data.get("qualified")) is True
    if provenance is not None and provenance.get("complete") is not True:
        read_qualified = False
    return {
        "read_qualified": read_qualified,
        "qualified": read_qualified,
        "qualification_kind": "official_definition_property_read",
        "read_scope": "official_definition_property_read",
        "writes_permitted": False,
        "write_scope": "closed",
        "write_contracts_verified": False,
        "recovery_verified": False,
        "recovery_scope": "closed",
        "official_entity_schema_listed": data.get("official_entity_schema_listed"),
        "official_parameter_type_name": data.get("official_parameter_type_name"),
        "official_parameter_type_number": data.get("official_parameter_type_number"),
        "user_continuous_is_not_official_parameter_type_name": True,
        "range_reversed": data.get("range_reversed") is True,
        "initial_value_outside_numeric_range": data.get("initial_value_outside_numeric_range") is True,
        "initial_value_not_a_label_index": data.get("initial_value_not_a_label_index") is True,
        "enumeration_labels_match_documented_last_index_span": data.get("enumeration_labels_match_documented_last_index_span") is True,
        "enumeration_labels_match_stored_maximum_count": data.get("enumeration_labels_match_stored_maximum_count") is True,
        "enumeration_labels_consistent": data.get("enumeration_labels_consistent") is True,
        "range_convention": data.get("range_convention"),
        "range_convention_source": data.get("range_convention_source"),
        "range_convention_unbound": data.get("range_convention_unbound") is True,
        "schema_default_differs_from_instance": data.get("schema_default_differs_from_instance") or [],
        "schema_default_was_not_substituted_for_instance": True,
        "problems": list(data.get("problems") or []),
        "read_provenance": provenance,
    }


LIVE_OFFICIAL_SCHEMA_UNOBTAINED = (
    "official GameParameter entity schema or ManagedProperty two-read was not obtained live"
)
OFFICIAL_CATALOG_READER_BEGIN = "BEGIN OFFICIAL ENTITY PROPERTY CATALOG READ"
OFFICIAL_CATALOG_READER_END = "END OFFICIAL ENTITY PROPERTY CATALOG READ"
OFFICIAL_BOUNDED_OUTPUT_BYTES = 65536


def unperformed_live_official_property_provenance(*, reason: str, reader_sha256: str | None = None) -> dict[str, Any]:
    return {
        "official_entity_schema_read": False,
        "official_managed_property_two_read": False,
        "live_identity_bound": False,
        "fixture_was_not_used_as_live_schema": True,
        "read_source": "official_script_server_entity_properties_catalog_read",
        "reader_sha256": reader_sha256,
        "complete": False,
        "reason": reason,
    }


def complete_live_official_property_provenance(*, reader_sha256: str, live_identity_bound: bool) -> dict[str, Any]:
    bound = live_identity_bound is True
    complete = bound
    return {
        "official_entity_schema_read": True,
        "official_managed_property_two_read": True,
        "live_identity_bound": bound,
        "fixture_was_not_used_as_live_schema": True,
        "read_source": "official_script_server_entity_properties_catalog_read",
        "reader_sha256": reader_sha256,
        "complete": complete,
        "reason": None if complete else "live project identity was missing or changed during official property reads",
    }


def official_property_catalog_reader_is_packaged(source: str) -> bool:
    return (
        type(source) is str
        and source.count(OFFICIAL_CATALOG_READER_BEGIN) == 1
        and source.count(OFFICIAL_CATALOG_READER_END) == 1
        and "function readOfficialEntityPropertyCatalog" in source
        and ".setValue(" not in source
        and "studio.project.save" not in source
        and "studio.project.build" not in source
    )


def _instance_property_map(instance: Mapping[str, Any]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    managed = instance.get("managed_properties")
    if isinstance(managed, Mapping):
        source = managed
    else:
        raw_map = _as_mapping(instance.get("property_map")) or {}
        source = raw_map.get("properties") if isinstance(raw_map.get("properties"), Mapping) else raw_map
    parsed = parse_instance_property_map(source)
    for name, row in (parsed.get("properties") or {}).items():
        properties[name] = {
            "present": True,
            "name": row.get("name") or name,
            "dataType": row.get("dataType"),
            "defaultValue": row.get("defaultValue"),
            "value": row.get("value"),
        }
    if isinstance(managed, Mapping):
        for name, row in managed.items():
            if type(name) is not str or not isinstance(row, Mapping):
                continue
            if row.get("present") is False or row.get("omitted") is True:
                properties[name] = {"present": False, "omitted": True}
    dotted = instance.get("dotted_accessors") if isinstance(instance.get("dotted_accessors"), Mapping) else instance.get("dotted")
    return {"properties": properties, "dotted": dotted if isinstance(dotted, Mapping) else {}}



def _comparable_official_number(value):
    if type(value) is bool or not _finite_number(value):
        return None
    return float(value)


def describe_values_conflict_with_official_snapshot(
    *,
    parameter_id,
    parameter_type,
    minimum,
    maximum,
    initial_value,
    enumeration_labels,
    is_global,
    snapshot,
) -> list[str]:
    """Return problems when the public describe values disagree with a complete official two-read."""
    problems: list[str] = []
    data = _as_mapping(snapshot) or {}
    official_id = data.get("parameter_id") if type(data.get("parameter_id")) is str else None
    if type(parameter_id) is str and official_id is not None and parameter_id != official_id:
        problems.append("describe parameter id conflicts with the official ManagedProperty two-read")
    official_instance_id = data.get("instance_id") if type(data.get("instance_id")) is str else None
    properties = ((_as_mapping(data.get("instance_map")) or {}).get("properties")) or {}
    dotted = _as_mapping(data.get("dotted")) or {}

    def official_value(name):
        row = _as_mapping(properties.get(name)) or {}
        if row.get("present") is False or row.get("omitted") is True:
            return None, True
        if "value" in row:
            return row.get("value"), False
        return dotted.get(name), name not in dotted

    official_type, type_omitted = official_value("parameterType")
    describe_type_number = official_parameter_type_number(parameter_type, enum_map=data.get("enum_map"))
    official_type_number = official_parameter_type_number(official_type, enum_map=data.get("enum_map"))
    if not type_omitted and describe_type_number != official_type_number:
        problems.append("describe parameterType conflicts with the official ManagedProperty two-read")

    for name, describe_value in (
        ("minimum", minimum),
        ("maximum", maximum),
        ("initialValue", initial_value),
    ):
        official, omitted = official_value(name)
        if name == "initialValue" and not omitted and describe_value is None and official is None:
            # Matching nulls agree but may not qualify for the caller.
            continue
        if omitted:
            if describe_value is not None:
                problems.append("describe " + name + " conflicts with the official ManagedProperty two-read")
            continue
        left = _comparable_official_number(describe_value)
        right = _comparable_official_number(official)
        if left is None or right is None or left != right:
            problems.append("describe " + name + " conflicts with the official ManagedProperty two-read")

    official_labels, labels_omitted = official_value("enumerationLabels")
    if not labels_omitted:
        official_list, official_error = _string_list(official_labels)
        describe_list, describe_error = _string_list(enumeration_labels if enumeration_labels is not None else [])
        if official_error or describe_error or official_list != describe_list:
            problems.append("describe enumerationLabels conflict with the official ManagedProperty two-read")

    official_global, global_omitted = official_value("isGlobal")
    if not global_omitted and is_global != official_global:
        problems.append("describe isGlobal conflicts with the official ManagedProperty two-read")

    if official_instance_id is not None:
        # reserved for two-read identity; describe preset id is compared when provided by the caller as instance_id
        pass
    return list(dict.fromkeys(problems))


def official_gameparameter_snapshot_from_catalog_payload(payload: Any, *, ref: str) -> dict[str, Any]:
    """Parse one official catalog-reader payload into qualifier inputs. Never a write grant."""
    data = _as_mapping(payload)
    problems: list[str] = []
    instance_id = None
    if data is None:
        return {
            "complete": False,
            "problems": ["official entity property catalog payload is unreadable"],
            "catalog": None,
            "instance_map": None,
            "dotted": None,
            "parameter_id": None,
            "instance_id": None,
            "enum_map": None,
        }
    if data.get("official_reader") is not True:
        problems.append("official entity property catalog reader mark is missing")
    if data.get("writes_performed") is True:
        problems.append("official entity property catalog receipt reported writes")
    if type(data.get("problems")) is list:
        problems.extend(item for item in data["problems"] if type(item) is str)
    entities = _as_mapping(data.get("entities")) or {}
    gameparameter = _as_mapping(entities.get("GameParameter")) or {}
    catalog_raw = None
    if gameparameter.get("present") is True:
        catalog_blob = _as_mapping(gameparameter.get("catalog")) or {}
        catalog_raw = catalog_blob.get("properties")
    catalog = parse_entity_properties_catalog(catalog_raw)
    problems.extend(catalog.get("problems") or [])
    instances = data.get("instances")
    instance = None
    if type(instances) is list:
        for row in instances:
            mapping = _as_mapping(row)
            if mapping is None:
                continue
            if mapping.get("ref") == ref or mapping.get("found") is True:
                instance = mapping
                if mapping.get("ref") == ref:
                    break
    if instance is None or instance.get("found") is not True:
        problems.append("official ManagedProperty instance receipt is missing for " + ref)
        instance_map = None
        dotted = None
        parameter_id = None
        instance_id = None
    else:
        extracted = _instance_property_map(instance)
        instance_map = {"properties": extracted["properties"]}
        dotted = extracted["dotted"]
        parameter_id = instance.get("definition_id") or instance.get("parameterId")
        if type(parameter_id) is not str:
            parameter_id = None
        instance_id = instance.get("id")
        if type(instance_id) is not str:
            instance_id = None
    enum_map = data.get("project_parameterType") if isinstance(data.get("project_parameterType"), Mapping) else None
    schema_listed = (
        catalog.get("shape") == "named_map"
        and all(name in (catalog.get("properties") or {}) for name in DEFINITION_FIELDS)
    )
    if data.get("official_reader") is True and not schema_listed:
        problems.append(LIVE_OFFICIAL_SCHEMA_UNOBTAINED)
    # An explicit omitted instance field is still a live official receipt; the
    # qualifier refuses to substitute a schema default and will not read-qualify.
    complete = (
        data.get("official_reader") is True
        and data.get("writes_performed") is not True
        and schema_listed
        and instance_map is not None
        and not any("catalog reader mark is missing" in item or "receipt reported writes" in item or item == LIVE_OFFICIAL_SCHEMA_UNOBTAINED for item in problems)
    )
    return {
        "complete": complete,
        "problems": list(dict.fromkeys(problems)),
        "catalog": catalog if catalog.get("shape") == "named_map" else None,
        "instance_map": instance_map,
        "dotted": dotted,
        "parameter_id": parameter_id if type(parameter_id) is str else None,
        "instance_id": instance_id if type(instance_id) is str else None,
        "enum_map": dict(enum_map) if enum_map is not None else None,
    }


def live_official_property_two_read_is_consistent(first: Mapping[str, Any], second: Mapping[str, Any]) -> tuple[bool, list[str]]:
    problems: list[str] = []
    if first.get("complete") is not True or second.get("complete") is not True:
        problems.append(LIVE_OFFICIAL_SCHEMA_UNOBTAINED)
        return False, problems
    if (first.get("catalog") or {}).get("properties") != (second.get("catalog") or {}).get("properties"):
        problems.append("official GameParameter entity schema changed between official read passes")
    if (first.get("instance_map") or {}).get("properties") != (second.get("instance_map") or {}).get("properties"):
        problems.append("official GameParameter property receipts changed between official read passes")
    if first.get("parameter_id") != second.get("parameter_id"):
        problems.append("official GameParameter id changed between official read passes")
    if first.get("instance_id") != second.get("instance_id"):
        problems.append("official parameter instance id changed between official read passes")
    if (first.get("dotted") or {}) != (second.get("dotted") or {}):
        problems.append("official GameParameter dotted receipts changed between official read passes")
    if first.get("enum_map") != second.get("enum_map"):
        problems.append("official studio.project.parameterType changed between official read passes")
    return not problems, problems


def parameter_describe_cas_payload(
    *,
    result: Mapping[str, Any],
    official_audit: Mapping[str, Any],
    live_identity: Mapping[str, Any] | None,
    live_provenance: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """Return the CAS body only when live official proof and identity are bound."""
    if result.get("problems"):
        return None
    if official_audit.get("read_qualified") is not True:
        return None
    provenance = _as_mapping(live_provenance) or {}
    if provenance.get("complete") is not True:
        return None
    if official_audit.get("range_convention_unbound") is True:
        return None
    identity = _as_mapping(live_identity) or {}
    project_path = lexical_canonical_project_path(identity.get("project_path"))
    workspace_id = identity.get("workspace_id")
    if project_path is None or type(workspace_id) is not str or not workspace_id:
        return None
    return {
        "id": result.get("id"),
        "parameter_id": result.get("parameter_id"),
        "path": result.get("path"),
        "entity": result.get("entity"),
        "parameter_type": result.get("parameter_type"),
        "minimum": result.get("minimum"),
        "maximum": result.get("maximum"),
        "initial_value": result.get("initial_value"),
        "enumeration_labels": result.get("enumeration_labels"),
        "is_global": result.get("is_global"),
        "read_scope": official_audit.get("read_scope"),
        "qualification_kind": official_audit.get("qualification_kind"),
        "range_convention": official_audit.get("range_convention"),
        "range_convention_source": official_audit.get("range_convention_source"),
        "project_path": project_path,
        "workspace_id": workspace_id,
        "official_entity_schema_listed": official_audit.get("official_entity_schema_listed") is True,
        "official_managed_property_two_read": provenance.get("official_managed_property_two_read") is True,
        "read_source": provenance.get("read_source"),
        "reader_sha256": provenance.get("reader_sha256"),
    }
