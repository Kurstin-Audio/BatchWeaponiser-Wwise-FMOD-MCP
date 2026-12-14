/* Official read-only entity.properties / ManagedProperty.value catalog reader.
 * Never a writer: no setValue, no property assignment, no create/delete.
 * BEGIN OFFICIAL ENTITY PROPERTY CATALOG READ
 */
function readOfficialEntityPropertyCatalog(entityNames, instanceRefs) {
    "use strict";
    var RESERVED = {parent: true, dump: true};
    var RANGE = ["minimum", "maximum", "initialValue", "parameterType", "isGlobal", "enumerationLabels"];
    var GUID = /^\{[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\}$/i;
    var result = {
        schema: 1,
        writes_performed: false,
        official_reader: true,
        entities: {},
        instances: [],
        problems: []
    };
    function fail(message) { var error = Error(message); throw error; }
    function text(value) { return typeof value === "string" && value.length ? value : null; }
    function description(value) {
        if (value === undefined || value === null || typeof value !== "object") return null;
        if (typeof value.dataType !== "string" || !value.dataType) return null;
        var row = {dataType: value.dataType, defaultValue: value.defaultValue};
        var extra = [];
        for (var key in value) {
            if (!Object.prototype.hasOwnProperty.call(value, key)) continue;
            if (key !== "dataType" && key !== "defaultValue") extra.push(key);
        }
        if (extra.length) row.observed_extra_fields = extra.sort();
        return row;
    }
    function namedAccess(map, name) {
        if (!map) return {present: false};
        var value;
        try { value = map[name]; } catch (error) {
            return {present: false, error: String(error)};
        }
        if (value === undefined) return {present: false};
        return {present: true, value: value};
    }
    function enumerateNamed(map) {
        var properties = {};
        if (!map || typeof map !== "object") return {shape: "missing", properties: properties};
        if (Array.isArray(map)) {
            var unnamed = [];
            for (var i = 0; i < map.length; i++) {
                var parsed = description(map[i]);
                if (parsed) unnamed.push({index: i, description: parsed, observed_name: text(map[i].name)});
            }
            return {shape: "unnamed_array", properties: properties, unnamed: unnamed};
        }
        var keys = [];
        for (var key in map) {
            if (RESERVED[key]) continue;
            if (typeof key !== "string") continue;
            keys.push(key);
            var row = description(map[key]);
            if (row) properties[key] = row;
        }
        return {shape: "named_map", properties: properties, enumerated_keys: keys.sort()};
    }
    function readEntity(name) {
        var model = studio.project.model[name];
        if (!model) {
            result.problems.push("entity model missing: " + name);
            return {entity: name, present: false};
        }
        var catalog = enumerateNamed(model.properties);
        var named = {};
        for (var i = 0; i < RANGE.length; i++) {
            var access = namedAccess(model.properties, RANGE[i]);
            named[RANGE[i]] = access.present ? {present: true, description: description(access.value)} : {present: false};
        }
        var documentText = null;
        try {
            if (typeof model.document === "function") documentText = model.document.call(model);
        } catch (error) {
            result.problems.push(name + ".document: " + String(error));
        }
        return {
            entity: name,
            present: true,
            catalog: catalog,
            named_property_access: named,
            document: typeof documentText === "string" ? documentText : null,
            isAbstract: model.isAbstract,
            isGlobal: model.isGlobal,
            isSingleton: model.isSingleton
        };
    }
    function readInstance(ref) {
        var object;
        try { object = studio.project.lookup(ref); } catch (error) {
            return {ref: ref, found: false, error: String(error)};
        }
        if (!object) return {ref: ref, found: false};
        var target = object.parameter && object.parameter.entity === "GameParameter" ? object.parameter : object;
        var map = enumerateManaged(target.properties);
        var dotted = {};
        var managed = {};
        for (var i = 0; i < RANGE.length; i++) {
            var name = RANGE[i];
            try { dotted[name] = target[name]; } catch (error) { dotted[name] = {error: String(error)}; }
            var access = namedAccess(target.properties, name);
            if (access.present && access.value && typeof access.value === "object") {
                managed[name] = {
                    present: true,
                    name: access.value.name,
                    dataType: access.value.dataType,
                    defaultValue: access.value.defaultValue,
                    value: access.value.value
                };
            } else {
                managed[name] = {present: false};
            }
        }
        return {
            ref: ref,
            found: true,
            entity: text(object.entity),
            id: text(object.id),
            definition_entity: text(target.entity),
            definition_id: text(target.id),
            definition_isValid: target.isValid === true,
            property_map: map,
            managed_properties: managed,
            dotted_accessors: dotted
        };
    }
    function enumerateManaged(map) {
        var properties = {};
        if (!map || typeof map !== "object") return {shape: "missing", properties: properties};
        if (Array.isArray(map)) return {shape: "unnamed_array", properties: properties};
        var keys = [];
        for (var key in map) {
            if (RESERVED[key]) continue;
            if (typeof key !== "string") continue;
            keys.push(key);
            var value = map[key];
            if (value && typeof value === "object") {
                properties[key] = {
                    name: value.name,
                    dataType: value.dataType,
                    defaultValue: value.defaultValue,
                    value: value.value
                };
            }
        }
        return {shape: "named_map", properties: properties, enumerated_keys: keys.sort()};
    }
    if (!studio || !studio.project || !studio.project.model || typeof studio.project.lookup !== "function") {
        fail("Official project model API unavailable");
    }
    var names = entityNames && entityNames.length ? entityNames : ["GameParameter", "ParameterPreset", "Parameter", "ParameterProxy"];
    for (var n = 0; n < names.length; n++) result.entities[names[n]] = readEntity(names[n]);
    var refs = instanceRefs || [];
    for (var r = 0; r < refs.length; r++) result.instances.push(readInstance(refs[r]));
    return result;
}
/* END OFFICIAL ENTITY PROPERTY CATALOG READ */
