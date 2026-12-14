/* Official read-only marker, MarkerTrack, and Timeline census.
 * Never a writer: no setValue, no property assignment, no addNamedMarker /
 * addRegion / addSustainPoint / addTransitionMarker / addTransitionRegion /
 * addEventMarkerTrack, no create/delete, no save, no build, no triggerAction.
 * Does not invent a DestinationMarker model.
 * BEGIN OFFICIAL MARKER CENSUS READ
 */
function readOfficialMarkerCensus(spec) {
    spec = spec || {};
    var shard = spec.shard === true;
    "use strict";
    var RESERVED = {parent: true, dump: true};
    var MAX = 20000;
    var MAX_DEST = 20000;
    var CONCRETE = ["NamedMarker", "TempoMarker", "LoopRegion", "TransitionRegion", "TransitionMarker", "SustainPoint"];
    var ABSTRACT = ["Marker", "Region", "TransitionDestination", "TransitionTimelineOwner", "Triggerable", "Quantizable"];
    var CONTAINERS = ["MarkerTrack", "Timeline"];
    var FUNCTIONAL_PROPS = {
        NamedMarker: ["position", "name"],
        TempoMarker: ["position", "tempo", "timeSignatureNumerator", "timeSignatureDenominator"],
        LoopRegion: ["position", "length", "name", "looping", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode", "quantizationInterval", "transitionOffset"],
        TransitionRegion: ["position", "length", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode", "quantizationInterval", "transitionOffset"],
        TransitionMarker: ["position", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode"],
        SustainPoint: ["position", "triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode"],
        MarkerTrack: [],
        Timeline: ["isProxyEnabled"],
        Marker: ["position"],
        Region: ["position", "length"],
        TransitionDestination: [],
        TransitionTimelineOwner: [],
        Triggerable: ["triggerProbabilityEnabled", "triggerProbability", "triggerConditionMode"],
        Quantizable: ["quantizationInterval", "transitionOffset"]
    };
    var GRAPH_RELS = {
        NamedMarker: ["timeline", "markerTrack", "references"],
        TempoMarker: ["timeline", "markerTrack"],
        LoopRegion: ["timeline", "markerTrack", "destination", "references", "transitionTimeline", "triggerConditions"],
        TransitionRegion: ["timeline", "markerTrack", "destination", "transitionTimeline", "triggerConditions"],
        TransitionMarker: ["timeline", "markerTrack", "destination", "transitionTimeline", "triggerConditions"],
        SustainPoint: ["timeline", "markerTrack", "triggerConditions"],
        MarkerTrack: ["event", "markers"],
        Timeline: ["event", "markers"],
        Marker: ["timeline", "markerTrack"],
        Region: ["timeline", "markerTrack"]
    };
    var result = {
        schema: 1,
        writes_performed: false,
        official_reader: true,
        project_file_path: null,
        workspace_id: null,
        truncated: false,
        problems: [],
        invented_destination_marker: false,
        documents: {},
        types: {}
    };

    function fail(message) {
        result.problems.push(message);
        return result;
    }
    function text(value) {
        return typeof value === "string" ? value : null;
    }
    function destinationsFromValue(value) {
        var out = [], seen = {}, i, item, id, entity;
        if (!value) return out;
        var list = value;
        if (!Array.isArray(list)) {
            if (typeof list === "object" && Array.isArray(list.destinations)) list = list.destinations;
            else if (typeof list === "object" && typeof list.id === "string") list = [list];
            else return out;
        }
        for (i = 0; i < list.length; i++) {
            if (out.length >= MAX_DEST) {
                result.truncated = true;
                break;
            }
            item = list[i];
            if (!item) continue;
            id = text(item.id);
            entity = text(item.entity);
            if (!id) continue;
            if (seen[id]) continue;
            seen[id] = true;
            out.push({id: id, entity: entity});
        }
        return out;
    }
    function readProperty(object, pname) {
        var access;
        try { access = object.properties && object.properties[pname]; } catch (error) { access = undefined; }
        if (access && typeof access === "object") {
            return {present: true, dataType: access.dataType, defaultValue: access.defaultValue, value: access.value};
        }
        try { return {present: "dotted", value: object[pname]}; } catch (error) {
            return {present: false, error: String(error)};
        }
    }
    function readNamedRelationships(object, names) {
        var out = {}, i, key, rel, dests;
        if (!names) return out;
        for (i = 0; i < names.length; i++) {
            key = names[i];
            try {
                rel = object.relationships && object.relationships[key];
                dests = destinationsFromValue(rel);
                if (dests.length === 0 && rel && typeof rel === "object") {
                    try { dests = destinationsFromValue(rel.destinations || rel.value); } catch (error) {}
                }
                out[key] = {
                    cardinality: rel && rel.cardinality,
                    destinationType: rel && rel.destinationType,
                    isRequired: rel && rel.isRequired === true,
                    destinations: dests
                };
            } catch (error) {
                out[key] = {omitted: true, error: String(error)};
            }
        }
        return out;
    }
    function readInstance(object, entityName, thin) {
        if (!object) return null;
        if (thin) {
            return {id: text(object.id), entity: text(object.entity) || entityName, isValid: object.isValid === true, thin: true};
        }
        var row = {
            id: text(object.id),
            entity: text(object.entity) || entityName,
            isValid: object.isValid === true,
            properties: {},
            relationships: {}
        };
        var props = FUNCTIONAL_PROPS[entityName] || FUNCTIONAL_PROPS[row.entity] || [];
        var i, pname;
        for (i = 0; i < props.length; i++) {
            pname = props[i];
            row.properties[pname] = readProperty(object, pname);
        }
        row.relationships = readNamedRelationships(object, GRAPH_RELS[entityName] || GRAPH_RELS[row.entity] || []);
        return row;
    }
    function documentOf(name) {
        var model = studio.project.model[name];
        if (!model) return {available: false, name: name};
        var row = {available: true, name: name, document: null, isAbstract: null};
        try {
            if (typeof model.document === "function") row.document = String(model.document.call(model));
        } catch (error) {
            result.problems.push(name + ".document: " + String(error));
        }
        return row;
    }
    function findInstances(name, includeDerived) {
        var model = studio.project.model[name];
        if (!model || typeof model.findInstances !== "function") {
            return {available: false, name: name, includeDerivedTypes: includeDerived === true, instances: [], truncated: false, count: 0};
        }
        var raw;
        try {
            raw = includeDerived ? model.findInstances({includeDerivedTypes: true}) : model.findInstances();
        } catch (error) {
            result.problems.push(name + ".findInstances: " + String(error));
            return {available: false, name: name, includeDerivedTypes: includeDerived === true, instances: [], truncated: false, count: 0};
        }
        if (!Array.isArray(raw)) {
            result.problems.push(name + ".findInstances did not return an array");
            return {available: false, name: name, includeDerivedTypes: includeDerived === true, instances: [], truncated: false, count: 0};
        }
        var truncated = raw.length > MAX;
        if (truncated) result.truncated = true;
        var slice = truncated ? raw.slice(0, MAX) : raw;
        var instances = [];
        var i, parsed;
        for (i = 0; i < slice.length; i++) {
            parsed = readInstance(slice[i], name, includeDerived && ABSTRACT.indexOf(name) !== -1);
            if (parsed) instances.push(parsed);
        }
        return {
            available: true,
            name: name,
            includeDerivedTypes: includeDerived === true,
            instances: instances,
            truncated: truncated,
            count: raw.length
        };
    }

    if (!studio || !studio.project || !studio.project.model) {
        return fail("Official project model API unavailable");
    }
    try { result.project_file_path = studio.project.filePath || studio.project.filepath || null; } catch (error) {
        result.problems.push("project.filePath: " + String(error));
    }
    try {
        result.workspace_id = studio.project.workspace && studio.project.workspace.id || null;
    } catch (error) {
        result.problems.push("workspace.id: " + String(error));
    }

    result.destination_marker_model_available = !!(studio.project.model && studio.project.model.DestinationMarker);
    if (result.destination_marker_model_available) {
        result.problems.push("DestinationMarker model is present; this census still refuses to invent DestinationMarker relationships from the name");
    }

    var ABSTRACT_SET = {Marker: true, Region: true, TransitionDestination: true, TransitionTimelineOwner: true, Triggerable: true, Quantizable: true};
    var names, i, name, first, second, derived, derivedSecond;
    if (shard) {
        result.shard = true;
        if (spec.includeDocuments === true) {
            names = CONCRETE.concat(ABSTRACT).concat(CONTAINERS);
            for (i = 0; i < names.length; i++) {
                result.documents[names[i]] = documentOf(names[i]);
            }
        }
        names = Array.isArray(spec.entities) ? spec.entities : [];
        for (i = 0; i < names.length; i++) {
            name = names[i];
            first = findInstances(name, false);
            result.types[name] = {find: first};
            if (ABSTRACT_SET[name] && spec.includeDerived !== false) {
                result.types[name].find_derived = findInstances(name, true);
            }
        }
        return result;
    }
    names = CONCRETE.concat(ABSTRACT).concat(CONTAINERS);
    for (i = 0; i < names.length; i++) {
        name = names[i];
        result.documents[name] = documentOf(name);
        first = findInstances(name, false);
        second = findInstances(name, false);
        result.types[name] = {find: first, find_second: second};
        if (ABSTRACT_SET[name]) {
            derived = findInstances(name, true);
            derivedSecond = findInstances(name, true);
            result.types[name].find_derived = derived;
            result.types[name].find_derived_second = derivedSecond;
        }
    }
    try {
        result.project_file_path_second = studio.project.filePath || studio.project.filepath || null;
        result.workspace_id_second = studio.project.workspace && studio.project.workspace.id || null;
    } catch (error) {
        result.problems.push("second identity: " + String(error));
    }
    return result;
}
function readOfficialMarkerCensusShard(spec) {
    spec = spec || {};
    spec.shard = true;
    return readOfficialMarkerCensus(spec);
}
/* END OFFICIAL MARKER CENSUS READ */
