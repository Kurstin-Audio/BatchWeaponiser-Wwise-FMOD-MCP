"""Official FMOD Studio 2.03.14 property-schema and instance property reads.

This module is a read-only qualifier. It does not invent property names or
numeric ranges, and it does not open write gates.

Official documented surfaces (FMOD Studio User Manual 2.03.14, 2026-05-28):

- ``project.Entity.properties`` returns property description objects with
  documented fields ``dataType`` and ``defaultValue``.
- ``ManagedObject.properties`` returns a ``ManagedPropertyMap``.
- ``ManagedPropertyMap.%property_name%`` returns a ``ManagedProperty``.
- ``ManagedProperty.name``, ``dataType``, ``defaultValue``, and ``value``
  are documented; ``value`` is Immutable.
- ``ManagedObject.%property_name%`` reads a property value. Assignment with
  ``=`` is a write and stays closed.
- ``ManagedProperty.setValue`` is a write and stays closed.
- The GameParameter type page documents only ``getCursorPosition`` and
  ``setCursorPosition``. It does not document ``minimum`` / ``maximum`` as
  named methods.
- ``Triggerable.addParameterCondition`` documents ``min`` / ``max`` only as
  write arguments. Condition writes stay refused.

A numeric ``minimum`` / ``maximum`` observed on a live GameParameter is
therefore not a type-page named method. It is an official instance property
read only when the documented property map binds that name. An unnamed array
of ``{dataType, defaultValue}`` does not bind names; do not invent which
slot is ``minimum``. Read-only qualification is not a write grant.
"""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any, Mapping

RANGE_FIELDS = ("minimum", "maximum")
RANGE_RELATED_FIELDS = (
    "minimum",
    "maximum",
    "initialValue",
    "parameterType",
    "isGlobal",
    "enumerationLabels",
)
GAMEPARAMETER_TYPE_PAGE_METHODS = frozenset({"getCursorPosition", "setCursorPosition"})
PROPERTY_DESCRIPTION_FIELDS = frozenset({"dataType", "defaultValue"})
PROPERTY_MAP_RESERVED = frozenset({"parent", "dump"})
OFFICIAL_RANGE_WRITES_CLOSED = (
    "Official GameParameter range writes are closed. "
    "ManagedProperty.setValue and ManagedObject property assignment stay refused. "
    "Triggerable.addParameterCondition min/max are write arguments, not a read "
    "contract, and stay refused. Read-only qualification of observed or "
    "schema-listed ranges is not a write grant."
)
PARAMETER_TYPE_PAGE = "scripting-api-reference-project-model-parameter.html"
ENTITY_PAGE = "scripting-api-reference-project-entity.html"
MANAGED_OBJECT_PAGE = "scripting-api-reference-project-managedobject.html"
TRIGGERABLE_PAGE = "scripting-api-reference-project-model-triggerable.html"
_PARSER_MARK = "official_parser"
_HEADING_RE = re.compile(r"<h[1-4][^>]*>(.*?)</h[1-4]>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script[\s\S]*?</script>", re.I)
_STYLE_RE = re.compile(r"<style[\s\S]*?</style>", re.I)


def official_parameter_range_write_permitted() -> bool:
    return False


def official_parameter_range_write_refusal(action: str | None = None) -> str:
    suffix = "" if not action else " Refused action: " + action + "."
    return OFFICIAL_RANGE_WRITES_CLOSED + suffix


def refuse_official_parameter_range_write(action: str) -> None:
    raise PermissionError(official_parameter_range_write_refusal(action))


def _plain_html(raw: str) -> str:
    text = _SCRIPT_RE.sub(" ", raw)
    text = _STYLE_RE.sub(" ", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def _headings(raw: str) -> list[str]:
    heads = []
    for match in _HEADING_RE.finditer(raw):
        title = _TAG_RE.sub(" ", match.group(1))
        title = re.sub(r"\s+", " ", html.unescape(title)).strip()
        if title:
            heads.append(title)
    return heads


def _require_files(manual: Path, names: tuple[str, ...]) -> dict[str, Path]:
    files = {}
    missing = []
    for name in names:
        path = manual / name
        if not path.is_file():
            missing.append(name)
        else:
            files[name] = path
    if missing:
        raise FileNotFoundError(
            "Official FMOD Studio 2.03.14 manual pages missing: " + ", ".join(missing)
        )
    return files


def audit_installed_parameter_range_docs(manual_dir: str | Path | None = None) -> dict[str, Any]:
    """Audit the installed official HTML. This is a documentation receipt, not a live range."""
    if manual_dir is None:
        raise FileNotFoundError("Supply the directory containing the installed FMOD Studio manual")
    manual = Path(manual_dir)
    files = _require_files(
        manual, (PARAMETER_TYPE_PAGE, ENTITY_PAGE, MANAGED_OBJECT_PAGE, TRIGGERABLE_PAGE)
    )
    parameter_raw = files[PARAMETER_TYPE_PAGE].read_text(encoding="utf-8", errors="strict")
    entity_raw = files[ENTITY_PAGE].read_text(encoding="utf-8", errors="strict")
    managed_raw = files[MANAGED_OBJECT_PAGE].read_text(encoding="utf-8", errors="strict")
    triggerable_raw = files[TRIGGERABLE_PAGE].read_text(encoding="utf-8", errors="strict")

    methods = []
    for heading in _headings(parameter_raw):
        match = re.fullmatch(r"GameParameter\.([A-Za-z_][A-Za-z0-9_]*)", heading)
        if match:
            methods.append(match.group(1))
    method_set = set(methods)
    type_page_plain = _plain_html(parameter_raw)
    entity_plain = _plain_html(entity_raw)
    managed_plain = _plain_html(managed_raw)
    triggerable_plain = _plain_html(triggerable_raw)

    type_page_mentions_minimum = bool(re.search(r"\bminimum\b", type_page_plain, re.I))
    type_page_mentions_maximum = bool(re.search(r"\bmaximum\b", type_page_plain, re.I))
    documents_entity_properties = "entity.properties" in entity_plain
    documents_property_description = "dataType" in entity_plain and "defaultValue" in entity_plain
    documents_managed_property_value = "ManagedProperty.value" in managed_plain
    documents_managed_property_value_immutable = bool(
        re.search(r"ManagedProperty\.value\s+The value stored by the property\.\s+Immutable\.", managed_plain)
    )
    documents_set_value = "ManagedProperty.setValue" in managed_plain
    documents_dotted_assignment_is_write = bool(
        re.search(r"Setting the property \(with the = operator\) will set the property value\.", managed_plain)
    )
    documents_condition_write_args = bool(
        re.search(
            r"Triggerable\s*\.\s*addParameterCondition\s*\(\s*parameter\s*,\s*min\s*,\s*max\s*\)",
            triggerable_plain,
        )
    )

    problems: list[str] = []
    if method_set != GAMEPARAMETER_TYPE_PAGE_METHODS:
        problems.append(
            "GameParameter type-page methods are "
            + ",".join(sorted(method_set))
            + ", expected only "
            + ",".join(sorted(GAMEPARAMETER_TYPE_PAGE_METHODS))
        )
    if type_page_mentions_minimum or type_page_mentions_maximum:
        problems.append("GameParameter type page mentions minimum or maximum")
    if not documents_entity_properties:
        problems.append("entity.properties is not documented on the Entity page")
    if not documents_property_description:
        problems.append("Property Description Object fields are not documented")
    if not documents_managed_property_value:
        problems.append("ManagedProperty.value is not documented")
    if not documents_managed_property_value_immutable:
        problems.append("ManagedProperty.value is not documented as Immutable")
    if not documents_set_value:
        problems.append("ManagedProperty.setValue is not documented as a write")
    if not documents_dotted_assignment_is_write:
        problems.append("ManagedObject property assignment is not documented as a write")
    if not documents_condition_write_args:
        problems.append("addParameterCondition min/max write arguments are not documented")

    return {
        _PARSER_MARK: True,
        "manual_dir": str(manual),
        "gameparameter_type_page_methods": tuple(methods),
        "type_page_documents_minimum_or_maximum": type_page_mentions_minimum or type_page_mentions_maximum,
        "official_type_page_named_range_methods": False,
        "documents_entity_properties": documents_entity_properties,
        "documents_property_description_object": documents_property_description,
        "documents_managed_property_value": documents_managed_property_value,
        "documents_managed_property_value_immutable": documents_managed_property_value_immutable,
        "documents_set_value_write": documents_set_value,
        "documents_dotted_assignment_write": documents_dotted_assignment_is_write,
        "documents_add_parameter_condition_min_max_write_args": documents_condition_write_args,
        "writes_permitted": False,
        "problems": problems,
        "complete": not problems,
    }


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value
    return None


def _description_fields(value: Any) -> dict[str, Any] | None:
    data = _as_mapping(value)
    if data is None or "dataType" not in data:
        return None
    data_type = data.get("dataType")
    if type(data_type) is not str or not data_type:
        return None
    extra = sorted(key for key in data.keys() if key not in PROPERTY_DESCRIPTION_FIELDS)
    row = {"dataType": data_type, "defaultValue": data.get("defaultValue")}
    if extra:
        row["observed_extra_fields"] = tuple(extra)
    return row


def parse_entity_properties_catalog(raw: Any) -> dict[str, Any]:
    """Parse a live or fixture ``entity.properties`` receipt without inventing names."""
    if raw is None:
        return {
            _PARSER_MARK: True,
            "shape": "missing",
            "properties": {},
            "unnamed": [],
            "problems": ["entity.properties catalog receipt is missing"],
        }
    if isinstance(raw, Mapping) and not isinstance(raw, (str, bytes)):
        properties: dict[str, dict[str, Any]] = {}
        problems: list[str] = []
        for key, value in raw.items():
            if type(key) is not str or key in PROPERTY_MAP_RESERVED:
                continue
            parsed = _description_fields(value)
            if parsed is None:
                problems.append("entity.properties named entry is not a Property Description Object: " + key)
                continue
            properties[key] = parsed
        return {
            _PARSER_MARK: True,
            "shape": "named_map",
            "properties": properties,
            "unnamed": [],
            "problems": problems,
        }
    if isinstance(raw, list):
        unnamed = []
        problems: list[str] = []
        for index, value in enumerate(raw):
            parsed = _description_fields(value)
            if parsed is None:
                problems.append("entity.properties[" + str(index) + "] is not a Property Description Object")
                continue
            observed_name = None
            data = _as_mapping(value)
            if data is not None and type(data.get("name")) is str and data["name"]:
                observed_name = data["name"]
                parsed = dict(parsed)
                parsed["observed_name_not_documented_on_property_description_object"] = observed_name
            unnamed.append({"index": index, **parsed})
        return {
            _PARSER_MARK: True,
            "shape": "unnamed_array",
            "properties": {},
            "unnamed": unnamed,
            "problems": problems
            + (
                [
                    "entity.properties is an array of Property Description Objects; "
                    "the documented object has no name field, so this shape does not bind minimum or maximum"
                ]
                if unnamed
                else []
            ),
        }
    return {
        _PARSER_MARK: True,
        "shape": "invalid",
        "properties": {},
        "unnamed": [],
        "problems": ["entity.properties catalog receipt has an unknown shape"],
    }


def parse_instance_property_map(raw: Any) -> dict[str, Any]:
    """Parse a live or fixture ``ManagedObject.properties`` receipt."""
    if raw is None:
        return {
            _PARSER_MARK: True,
            "shape": "missing",
            "properties": {},
            "problems": ["instance ManagedPropertyMap receipt is missing"],
        }
    data = _as_mapping(raw)
    if data is None:
        return {
            _PARSER_MARK: True,
            "shape": "invalid",
            "properties": {},
            "problems": ["instance ManagedPropertyMap receipt has an unknown shape"],
        }
    properties: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for key, value in data.items():
        if type(key) is not str or key in PROPERTY_MAP_RESERVED:
            continue
        row = _as_mapping(value)
        if row is None:
            problems.append("instance property is not a ManagedProperty: " + key)
            continue
        name = row.get("name")
        if type(name) is not str or not name:
            name = key
        elif name != key:
            problems.append("ManagedProperty.name differs from map key: " + key)
        data_type = row.get("dataType")
        if type(data_type) is not str or not data_type:
            problems.append("ManagedProperty.dataType missing: " + key)
            continue
        properties[name] = {
            "name": name,
            "dataType": data_type,
            "defaultValue": row.get("defaultValue"),
            "value": row.get("value"),
        }
    return {
        _PARSER_MARK: True,
        "shape": "named_map",
        "properties": properties,
        "problems": problems,
    }


def _require_parsed(value: Any, label: str) -> dict[str, Any] | None:
    if value is None:
        return None
    data = _as_mapping(value)
    if data is None or data.get(_PARSER_MARK) is not True:
        raise ValueError(label + " must come from the official parser; raw dicts are not a schema grant")
    return dict(data)


def _finite_number(value: Any) -> bool:
    return type(value) in (int, float) and type(value) is not bool and value == value and value not in (float("inf"), float("-inf"))


def _field_qualification(
    name: str,
    catalog: dict[str, Any] | None,
    instance_map: dict[str, Any] | None,
    dotted: Mapping[str, Any] | None,
) -> dict[str, Any]:
    catalog_props = catalog.get("properties", {}) if catalog is not None else {}
    instance_props = instance_map.get("properties", {}) if instance_map is not None else {}
    schema = catalog_props.get(name) if isinstance(catalog_props, Mapping) else None
    instance = instance_props.get(name) if isinstance(instance_props, Mapping) else None
    dotted_value = None if dotted is None else dotted.get(name)
    schema_listed = schema is not None
    schema_unknown = catalog is None
    instance_value = None if instance is None else instance.get("value")
    official_instance_read = instance is not None and "value" in instance
    instance_number = official_instance_read and _finite_number(instance_value)
    dotted_number = _finite_number(dotted_value)
    agree = None
    if official_instance_read and dotted is not None and name in dotted:
        agree = instance_value == dotted_value
    readable = instance_number or (schema_listed and dotted_number)
    if readable and schema_listed and official_instance_read:
        qualification = "official-entity-schema-and-instance"
    elif readable and official_instance_read:
        qualification = "official-instance-property-value"
    elif readable and schema_listed and dotted_number:
        qualification = "official-entity-schema-and-dotted-accessor"
    elif dotted_number and not schema_listed:
        qualification = "dotted-accessor-unbound-to-entity-schema"
    elif official_instance_read or schema_listed:
        qualification = "listed-or-mapped-but-not-a-finite-number"
    elif schema_unknown and dotted is None and instance_map is None:
        qualification = "receipts-missing"
    else:
        qualification = "unreadable"
    return {
        "field": name,
        "official_type_page_named_method": False,
        "official_entity_schema_listed": None if schema_unknown else schema_listed,
        "official_entity_schema_data_type": None if schema is None else schema.get("dataType"),
        "official_entity_schema_default_value": None if schema is None else schema.get("defaultValue"),
        "official_instance_property_value_read": official_instance_read,
        "instance_data_type": None if instance is None else instance.get("dataType"),
        "instance_default_value": None if instance is None else instance.get("defaultValue"),
        "instance_value": instance_value,
        "dotted_accessor_value": dotted_value,
        "instance_and_dotted_agree": agree,
        "invented": False,
        "readable_official_range_number": bool(readable and (instance_number or dotted_number)),
        "write_permitted": False,
        "qualification": qualification,
    }


def qualify_gameparameter_range_read(
    *,
    catalog: Any = None,
    instance_map: Any = None,
    dotted: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Qualify GameParameter minimum/maximum as official reads, never as writes or inventions."""
    parsed_catalog = _require_parsed(catalog, "entity.properties catalog")
    parsed_instance = _require_parsed(instance_map, "instance ManagedPropertyMap")
    if dotted is not None and _as_mapping(dotted) is None:
        raise ValueError("dotted accessor receipt must be a mapping or None")
    fields = {
        name: _field_qualification(name, parsed_catalog, parsed_instance, dotted)
        for name in RANGE_FIELDS
    }
    reasons = [
        "GameParameter.minimum and GameParameter.maximum are not type-page named methods",
        official_parameter_range_write_refusal(),
    ]
    if parsed_catalog is not None:
        reasons.extend(parsed_catalog.get("problems") or [])
        if parsed_catalog.get("shape") == "unnamed_array":
            reasons.append(
                "Unnamed entity.properties array does not officially bind minimum or maximum"
            )
    if parsed_instance is not None:
        reasons.extend(parsed_instance.get("problems") or [])
    both_readable = all(row["readable_official_range_number"] for row in fields.values())
    schema_bound = all(row["official_entity_schema_listed"] is True for row in fields.values())
    range_reversed = False
    if both_readable:
        lo = fields["minimum"]["instance_value"]
        hi = fields["maximum"]["instance_value"]
        if lo is None:
            lo = fields["minimum"]["dotted_accessor_value"]
        if hi is None:
            hi = fields["maximum"]["dotted_accessor_value"]
        if _finite_number(lo) and _finite_number(hi) and lo > hi:
            range_reversed = True
            reasons.append("official readable minimum is greater than maximum; values were not swapped or invented")
    return {
        _PARSER_MARK: True,
        "writes_permitted": False,
        "condition_writes_permitted": False,
        "invented": False,
        "catalog_shape": None if parsed_catalog is None else parsed_catalog.get("shape"),
        "fields": fields,
        "readable_official_range_pair": both_readable,
        "official_entity_schema_binds_range_pair": schema_bound,
        "range_reversed": range_reversed,
        "restricted_read_qualification_is_not_a_write_grant": True,
        "reasons": reasons,
    }


def compare_official_range_receipts(
    first: Any,
    second: Any,
    *,
    first_identity: Mapping[str, Any] | None = None,
    second_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Fail closed if two official range receipts or identities disagree. Not a write grant."""
    left = _require_parsed(first, "first official range receipt")
    right = _require_parsed(second, "second official range receipt")
    problems: list[str] = []
    if left is None or right is None:
        problems.append("official range receipts are missing")
    else:
        left_cmp = {key: left.get(key) for key in ("fields", "catalog_shape", "readable_official_range_pair", "range_reversed")}
        right_cmp = {key: right.get(key) for key in ("fields", "catalog_shape", "readable_official_range_pair", "range_reversed")}
        if left_cmp != right_cmp:
            problems.append("official range receipts disagree between reads")
    if first_identity is not None or second_identity is not None:
        a, b = _as_mapping(first_identity), _as_mapping(second_identity if second_identity is not None else first_identity)
        if a is None or b is None:
            problems.append("project identity is missing during official range reads")
        elif any(a.get(key) != b.get(key) or type(a.get(key)) is not str or not a.get(key) for key in ("project_path", "workspace_id")):
            problems.append("project identity changed during official range reads")
    return {
        _PARSER_MARK: True,
        "writes_permitted": False,
        "stable": not problems,
        "problems": problems,
        "restricted_read_qualification_is_not_a_write_grant": True,
    }
