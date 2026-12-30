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

// Stateless transfer. Re-read the whole shard for each page so that a change
// between calls invalidates the digest, without holding mutable Studio globals.
function readMarkerPage(spec, offset) {
    function sha256Utf8(text) {
        var h = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
        var k = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
        var block = [];
        function rr(x, n) { return (x >>> n) | (x << (32 - n)); }
        function hashByte(v) {
            block.push(v);
            if (block.length !== 64) return;
            var w = [], j, x, y, a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], q = h[7];
            for (j = 0; j < 16; j++) w[j] = (block[4 * j] << 24) | (block[4 * j + 1] << 16) | (block[4 * j + 2] << 8) | block[4 * j + 3];
            for (j = 16; j < 64; j++) {
                x = w[j - 15]; y = w[j - 2];
                w[j] = (w[j - 16] + (rr(x, 7) ^ rr(x, 18) ^ (x >>> 3)) + w[j - 7] + (rr(y, 17) ^ rr(y, 19) ^ (y >>> 10))) >>> 0;
            }
            for (j = 0; j < 64; j++) {
                x = (q + (rr(e, 6) ^ rr(e, 11) ^ rr(e, 25)) + ((e & f) ^ ((~e) & g)) + k[j] + w[j]) >>> 0;
                y = ((rr(a, 2) ^ rr(a, 13) ^ rr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
                q = g; g = f; f = e; e = (d + x) >>> 0; d = c; c = b; b = a; a = (x + y) >>> 0;
            }
            var words = [a, b, c, d, e, f, g, q];
            for (j = 0; j < 8; j++) h[j] = (h[j] + words[j]) >>> 0;
            block = [];
        }
        var size = 0, i, v, lo;
        function byte(ch) { size += 1; hashByte(ch); }
        for (i = 0; i < text.length; i++) {
            v = text.charCodeAt(i);
            if (v >= 0xd800 && v <= 0xdbff) {
                lo = text.charCodeAt(++i);
                if (!(lo >= 0xdc00 && lo <= 0xdfff)) throw Error("Marker JSON contains an unpaired surrogate");
                v = 0x10000 + ((v - 0xd800) << 10) + (lo - 0xdc00);
                byte(0xf0 | (v >>> 18)); byte(0x80 | ((v >>> 12) & 63)); byte(0x80 | ((v >>> 6) & 63)); byte(0x80 | (v & 63));
            } else if (v >= 0xdc00 && v <= 0xdfff) {
                throw Error("Marker JSON contains an unpaired surrogate");
            } else if (v < 128) byte(v);
            else if (v < 2048) { byte(0xc0 | (v >>> 6)); byte(0x80 | (v & 63)); }
            else { byte(0xe0 | (v >>> 12)); byte(0x80 | ((v >>> 6) & 63)); byte(0x80 | (v & 63)); }
        }
        var bitLength = size * 8;
        hashByte(128);
        while (block.length !== 56) hashByte(0);
        [0, 0, 0, 0, (bitLength >>> 24) & 255, (bitLength >>> 16) & 255, (bitLength >>> 8) & 255, bitLength & 255].forEach(hashByte);
        return h.map(function (n) {
            var hex = n.toString(16);
            while (hex.length < 8) hex = "0" + hex;
            return hex;
        }).join("");
    }
    var text = JSON.stringify(readOfficialMarkerCensusShard(spec));
    var encoded = encodeURIComponent(text);
    if (offset === 0 && encoded.length <= 60000) return text;
    if (encoded.length > 15360000) throw Error("marker census page budget exceeded");
    return JSON.stringify({marker_page:1, offset:offset, total:encoded.length,
        digest:sha256Utf8(text), data:encoded.slice(offset,offset+60000)});
}
/* END OFFICIAL MARKER CENSUS READ */
