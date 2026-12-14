/* Official read-only ProgrammerSound findInstances and entity.relationships census.
 * Never a writer: no setValue, no property assignment, no create/delete, no save,
 * no build, no filesystem scan of source directories, keys.txt, or package audio.
 * BEGIN OFFICIAL PROGRAMMERSOUND CENSUS READ
 */
function readOfficialProgrammerSoundCensus() {
    "use strict";
    var RESERVED = {parent: true, dump: true};
    var MAX = 20000;
    var TABLE_PROPS = ["sourceDirectory", "isLocalized", "includeSubDirectories", "name"];
    var result = {
        schema: 1,
        writes_performed: false,
        official_reader: true,
        project_file_path: null,
        workspace_id: null,
        entities: {},
        locale_like_model_names: [],
        locale_like_entities: {},
        locales: [],
        locales_second: [],
        audio_tables: [],
        programmer_sounds: [],
        audio_tables_second: [],
        programmer_sounds_second: [],
        include_derived_types_exact: false,
        include_derived_types_derived: null,
        derived_programmer_sound_count: null,
        truncated: false,
        problems: []
    };

    function fail(message) { throw Error(message); }
    function text(value) { return typeof value === "string" && value.length ? value : null; }

    function relationshipDescription(value) {
        if (value === undefined || value === null || typeof value !== "object") return null;
        if (value.cardinality !== "ToOne" && value.cardinality !== "ToMany") return null;
        if (typeof value.destinationType !== "string" || !value.destinationType) return null;
        return {
            cardinality: value.cardinality,
            destinationType: value.destinationType,
            isRequired: value.isRequired === true
        };
    }

    function propertyDescription(value) {
        if (value === undefined || value === null || typeof value !== "object") return null;
        if (typeof value.dataType !== "string" || !value.dataType) return null;
        return {dataType: value.dataType, defaultValue: value.defaultValue};
    }

    function enumerateNamed(map, describe) {
        var items = {};
        if (!map || typeof map !== "object") return {shape: "missing", items: items};
        if (Array.isArray(map)) {
            var unnamed = [];
            for (var i = 0; i < map.length; i++) {
                var parsed = describe(map[i]);
                if (parsed) unnamed.push({index: i, description: parsed, observed_name: text(map[i] && map[i].name)});
            }
            return {shape: "unnamed_array", items: items, unnamed: unnamed};
        }
        var keys = [];
        for (var key in map) {
            if (RESERVED[key]) continue;
            if (typeof key !== "string") continue;
            keys.push(key);
            var row = describe(map[key]);
            if (row) items[key] = row;
        }
        return {shape: "named_map", items: items, enumerated_keys: keys.sort()};
    }

    function readEntity(name) {
        var model;
        try { model = studio.project.model[name]; } catch (error) {
            result.problems.push("entity model access failed: " + name + ": " + String(error));
            return {entity: name, present: false};
        }
        if (!model) return {entity: name, present: false};
        var properties = enumerateNamed(model.properties, propertyDescription);
        var relationships = enumerateNamed(model.relationships, relationshipDescription);
        var documentText = null;
        var superEntities = null;
        try {
            if (typeof model.document === "function") documentText = model.document.call(model);
        } catch (error) {
            result.problems.push(name + ".document: " + String(error));
        }
        try { superEntities = model.superEntities || model.superentities || null; } catch (error) {
            result.problems.push(name + ".superEntities: " + String(error));
        }
        return {
            entity: name,
            present: true,
            isAbstract: model.isAbstract,
            isGlobal: model.isGlobal,
            isSingleton: model.isSingleton,
            properties: properties,
            relationships: relationships,
            superEntities: superEntities,
            document: typeof documentText === "string" ? documentText : null
        };
    }

    function destinationsFromValue(value) {
        if (value === undefined || value === null) return [];
        if (Array.isArray(value)) {
            var out = [];
            for (var i = 0; i < value.length; i++) {
                if (value[i] && typeof value[i].id === "string") {
                    out.push({id: value[i].id, entity: text(value[i].entity)});
                }
            }
            return out;
        }
        if (typeof value === "object" && typeof value.id === "string") {
            return [{id: value.id, entity: text(value.entity)}];
        }
        return [];
    }

    function readInstance(object) {
        if (!object) return null;
        var row = {
            id: text(object.id),
            entity: text(object.entity),
            isValid: object.isValid === true,
            properties: {},
            relationships: {},
            dotted_relationships: {},
            omitted_relationships: false
        };
        try {
            var props = object.properties;
            if (props && typeof props === "object" && !Array.isArray(props)) {
                for (var p = 0; p < TABLE_PROPS.length; p++) {
                    var pname = TABLE_PROPS[p];
                    var access;
                    try { access = props[pname]; } catch (error) { access = undefined; }
                    if (access && typeof access === "object") {
                        row.properties[pname] = {present: true, dataType: access.dataType, defaultValue: access.defaultValue, value: access.value};
                    } else {
                        try { row.properties[pname] = {present: "dotted", value: object[pname]}; } catch (error) {
                            row.properties[pname] = {present: false};
                        }
                    }
                }
            }
        } catch (error) {
            result.problems.push("instance properties " + row.id + ": " + String(error));
        }
        var relMap = null;
        try { relMap = object.relationships; } catch (error) {
            row.omitted_relationships = true;
            result.problems.push("instance relationships omitted " + row.id + ": " + String(error));
            return row;
        }
        if (!relMap || typeof relMap !== "object") {
            row.omitted_relationships = true;
            return row;
        }
        var relKeys = [];
        if (Array.isArray(relMap)) {
            row.omitted_relationships = true;
            row.relationship_shape = "unnamed_array";
            return row;
        }
        for (var key in relMap) {
            if (RESERVED[key]) continue;
            if (typeof key !== "string") continue;
            relKeys.push(key);
            var relValue;
            try { relValue = relMap[key]; } catch (error) {
                row.relationships[key] = {omitted: true, error: String(error)};
                continue;
            }
            var cardinality = null;
            try { cardinality = relValue && relValue.cardinality; } catch (error) { cardinality = null; }
            var dests = destinationsFromValue(relValue);
            if (dests.length === 0 && relValue && typeof relValue === "object") {
                try { dests = destinationsFromValue(relValue.destinations || relValue.value); } catch (error) {}
            }
            if (!cardinality) {
                cardinality = Array.isArray(relValue) ? "ToMany" : "ToOne";
            }
            row.relationships[key] = {cardinality: cardinality, destinations: dests};
            try { row.dotted_relationships[key] = destinationsFromValue(object[key]); } catch (error) {
                row.dotted_relationships[key] = {error: String(error)};
            }
        }
        row.relationship_keys = relKeys.sort();
        return row;
    }

    function readLocaleInstance(object) {
        if (!object) return null;
        var row = {
            id: text(object.id),
            entity: text(object.entity),
            isValid: object.isValid === true,
            properties: {}
        };
        var names = ["name", "localeCode"];
        for (var i = 0; i < names.length; i++) {
            var pname = names[i];
            var access;
            try { access = object.properties && object.properties[pname]; } catch (error) { access = undefined; }
            if (access && typeof access === "object") {
                row.properties[pname] = {present: true, dataType: access.dataType, defaultValue: access.defaultValue, value: access.value};
            } else {
                try { row.properties[pname] = {present: "dotted", value: object[pname]}; } catch (error) {
                    row.properties[pname] = {present: false};
                }
            }
        }
        return row;
    }

    function findLocaleInstances() {
        var model = studio.project.model.Locale;
        if (!model || typeof model.findInstances !== "function") {
            result.problems.push("findInstances unavailable for Locale");
            return {available: false, instances: [], truncated: false};
        }
        var raw;
        try { raw = model.findInstances(); } catch (error) {
            result.problems.push("Locale.findInstances: " + String(error));
            return {available: false, instances: [], truncated: false};
        }
        if (!Array.isArray(raw)) {
            result.problems.push("Locale.findInstances did not return an array");
            return {available: false, instances: [], truncated: false};
        }
        var truncated = raw.length > MAX;
        var slice = truncated ? raw.slice(0, MAX) : raw;
        var instances = [];
        for (var i = 0; i < slice.length; i++) {
            var parsed = readLocaleInstance(slice[i]);
            if (parsed) instances.push(parsed);
        }
        return {available: true, instances: instances, truncated: truncated, count: raw.length};
    }

    function findInstances(name, includeDerived) {
        var model = studio.project.model[name];
        if (!model || typeof model.findInstances !== "function") {
            result.problems.push("findInstances unavailable for " + name);
            return {available: false, instances: [], truncated: false};
        }
        var raw;
        try {
            raw = includeDerived ? model.findInstances({includeDerivedTypes: true}) : model.findInstances();
        } catch (error) {
            result.problems.push(name + ".findInstances: " + String(error));
            return {available: false, instances: [], truncated: false};
        }
        if (!Array.isArray(raw)) {
            result.problems.push(name + ".findInstances did not return an array");
            return {available: false, instances: [], truncated: false};
        }
        var truncated = raw.length > MAX;
        var slice = truncated ? raw.slice(0, MAX) : raw;
        var instances = [];
        for (var i = 0; i < slice.length; i++) {
            var parsed = readInstance(slice[i]);
            if (parsed) instances.push(parsed);
        }
        return {available: true, instances: instances, truncated: truncated, count: raw.length};
    }

    if (!studio || !studio.project || !studio.project.model) {
        fail("Official project model API unavailable");
    }
    try { result.project_file_path = studio.project.filePath || studio.project.filepath || null; } catch (error) {
        result.problems.push("project.filePath: " + String(error));
    }
    try {
        var workspace = studio.project.workspace;
        result.workspace_id = workspace && workspace.id || null;
    } catch (error) {
        result.problems.push("workspace.id: " + String(error));
    }

    var entityNames = ["AudioTable", "ProgrammerSound", "ProgrammerSoundPlaceholder"];
    for (var n = 0; n < entityNames.length; n++) {
        result.entities[entityNames[n]] = readEntity(entityNames[n]);
    }

    try {
        var model = studio.project.model;
        for (var mName in model) {
            if (typeof mName !== "string") continue;
            if (/locale|localization|preference/i.test(mName)) {
                result.locale_like_model_names.push(mName);
                result.locale_like_entities[mName] = readEntity(mName);
            }
        }
        result.locale_like_model_names.sort();
    } catch (error) {
        result.problems.push("locale-like model scan: " + String(error));
    }

    var firstTables = findInstances("AudioTable", false);
    var firstSounds = findInstances("ProgrammerSound", false);
    var derivedSounds = findInstances("ProgrammerSound", true);
    result.include_derived_types_exact = false;
    result.include_derived_types_derived = derivedSounds.available === true;
    result.derived_programmer_sound_count = derivedSounds.count;
    if (firstTables.truncated || firstSounds.truncated || derivedSounds.truncated) result.truncated = true;
    result.audio_tables = firstTables.instances;
    result.programmer_sounds = firstSounds.instances;

    var secondTables = findInstances("AudioTable", false);
    var secondSounds = findInstances("ProgrammerSound", false);
    if (secondTables.truncated || secondSounds.truncated) result.truncated = true;
    result.audio_tables_second = secondTables.instances;
    result.programmer_sounds_second = secondSounds.instances;
    result.programmer_sounds_derived = derivedSounds.instances;
    var firstLocales = findLocaleInstances();
    var secondLocales = findLocaleInstances();
    if (firstLocales.truncated || secondLocales.truncated) result.truncated = true;
    result.locales = firstLocales.instances;
    result.locales_second = secondLocales.instances;
    result.locales_available = firstLocales.available === true && secondLocales.available === true;
    function readNamedRelationships(object) {
        var out = {}, map, key, rel, dests, ds, i;
        try { map = object && object.relationships; } catch (error) {
            result.problems.push("named relationships omitted: " + String(error));
            return null;
        }
        if (!map || typeof map !== "object") return null;
        for (key in map) {
            if (RESERVED[key]) continue;
            if (typeof key !== "string") continue;
            try { rel = map[key]; } catch (error) { continue; }
            ds = [];
            dests = rel && rel.destinations;
            if (Array.isArray(dests)) {
                for (i = 0; i < dests.length && i < MAX; i++) {
                    if (dests[i] && dests[i].id) ds.push({id: text(dests[i].id), entity: text(dests[i].entity)});
                }
            }
            out[key] = {
                cardinality: rel && rel.cardinality,
                destinationType: rel && rel.destinationType,
                isRequired: rel && rel.isRequired === true,
                destinations: ds
            };
        }
        return out;
    }
    try {
        result.workspace_relationships = readNamedRelationships(studio.project.workspace);
        result.workspace_relationships_second = readNamedRelationships(studio.project.workspace);
        result.workspace_document = (studio.project.model.Workspace && typeof studio.project.model.Workspace.document === "function")
            ? studio.project.model.Workspace.document.call(studio.project.model.Workspace) : null;
        result.project_settings_document = (studio.project.model.ProjectSettings && typeof studio.project.model.ProjectSettings.document === "function")
            ? studio.project.model.ProjectSettings.document.call(studio.project.model.ProjectSettings) : null;
        var firstSettings = findInstances("ProjectSettings", false);
        var secondSettings = findInstances("ProjectSettings", false);
        if (firstSettings.truncated || secondSettings.truncated) result.truncated = true;
        result.project_settings = firstSettings.instances;
        result.project_settings_second = secondSettings.instances;
    } catch (error) {
        result.problems.push("workspace locale relationships: " + String(error));
    }
    return result;
}
/* END OFFICIAL PROGRAMMERSOUND CENSUS READ */
