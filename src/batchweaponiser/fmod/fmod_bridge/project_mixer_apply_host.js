/* Fixed, token-bound transport. No registration, Save, Build, or general delete. */
function runProjectMixerApply(binding, version, pendingPath, intent, action, proof, fault) {
    var project = studio.project, own = Object.prototype.hasOwnProperty;
    var expected = binding.identity, phase = "identity", root = null, parts = {}, extra = {};
    var allocations = [], baseline = {}, writing = false, deletes = [], seenFault = false;
    var types = binding.authorization_scope.create_under[0].types;
    var guid = /^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i;
    function fail(message) { throw Error(message); }
    function path(value) { return String(value || "").replace(/\\/g, "/").toLowerCase(); }
    function id(object) {
        if (!object || !guid.test(String(object.id))) fail("Mixer GUID is unreadable");
        return String(object.id).toLowerCase();
    }
    function authority(contract, step) {
        phase = step;
        if (contract !== binding ||
                path(project.filePath) !== path(expected.project_file) ||
                id(project.workspace) !== expected.workspace_id.toLowerCase() ||
                studio.version.productVersion !== version[0] ||
                studio.version.majorVersion !== version[1] || studio.version.minorVersion !== version[2] ||
                studio.version.buildNumber !== version[3])
            fail("Mixer Apply project identity changed");
        if (action === "create" && fault && step === fault && !seenFault) {
            seenFault = true;
            fail("Injected qualification failure at " + step);
        }
    }
    function pendingAbsent() {
        var entries = studio.system.readDir(pendingPath);
        if (!entries || typeof entries.length !== "number" || typeof entries === "string")
            fail("Native pending Metadata state is unreadable");
        for (var i = 0; i < entries.length; ++i)
            if (String(entries[i]) !== "." && String(entries[i]) !== "..")
                fail("Native pending Metadata was not empty before Apply");
    }
    function direct(object, name) {
        var rel = object.relationships && object.relationships[name];
        if (!rel) fail("Mixer relationship is unavailable: " + name);
        var rows = rel.destinations;
        // Studio represents an empty optional destination as null/undefined.
        if (rows === null || rows === undefined) return [];
        if (typeof rows === "string" || typeof rows.length !== "number" || rows.length > 2000)
            fail("Mixer relationship is unreadable: " + name);
        var out = [];
        for (var i = 0; i < rows.length; ++i) out.push(id(rows[i]));
        return out;
    }
    function live(ref) {
        var obj = project.lookup(ref);
        if (!obj || obj.isValid !== true || id(obj) !== ref) fail("Observed mixer GUID no longer resolves");
        return obj;
    }
    function same(left, right) { return JSON.stringify(left) === JSON.stringify(right); }
    function checkedExisting(receipt) {
        var fields = {};
        binding.authorization_scope.existing_objects.forEach(function (row) { fields[row.ref] = row.allowed_fields; });
        Object.keys(binding.observations).forEach(function (key) {
            var row = binding.observations[key], object = live(String(row.id).toLowerCase());
            if (String(object.entity) !== row.entity || (object.name === undefined ? null : String(object.name)) !== row.name)
                fail("Observed mixer object changed before allocation: " + key);
            Object.keys(row.relationships).forEach(function (field) {
                var expectedRows = row.relationships[field];
                if (!Array.isArray(expectedRows)) fail("Incomplete mixer preimage: " + field);
                var before = expectedRows.map(function (ref) { return ref.toLowerCase(); });
                var actual = direct(object, field);
                if (same(actual, before)) return;
                if (!receipt || !fields[key] || fields[key].indexOf(field) === -1)
                    fail("Unapproved existing mixer relationship changed: " + key + "." + field);
                var addition = field === "snapshotProperties" ? receipt.volume_properties[key] : receipt.root;
                if (!addition || before.indexOf(addition) !== -1) fail("Mixer inverse has no owned allocation");
                var approved = before.concat(addition);
                if (field !== "effects") { actual.sort(); approved.sort(); }
                if (!same(actual, approved)) fail("Mixer inverse includes an unreviewed change: " + field);
            });
            if (typeof row.volume === "number" && object.volume !== row.volume)
                fail("Observed base volume changed before allocation: " + key);
        });
    }
    function census(entity) {
        var model = project.model[entity], rows = model && model.findInstances({includeDerivedTypes:false});
        if (!rows || typeof rows.length !== "number" || rows.length > 2000) fail("Mixer factory census is unreadable: " + entity);
        var found = Object.create(null);
        for (var i = 0; i < rows.length; ++i) {
            var key = id(rows[i]);
            if (own.call(found, key)) fail("Duplicate factory census GUID");
            found[key] = rows[i].isValid === true;
        }
        return found;
    }
    function child(object, field, entity) {
        var links = direct(object, field), member = links.length === 1 && live(links[0]);
        if (!member || String(member.entity) !== entity) fail("Unexpected factory child: " + field);
        return links[0];
    }
    function matchLinks(object, field, expectedLinks, partial) {
        var actual = direct(object, field).sort(), wanted = expectedLinks.map(function (ref) { return ref.toLowerCase(); }).sort();
        if (partial ? actual.some(function (ref, index) { return wanted.indexOf(ref) === -1 || actual.indexOf(ref) !== index; })
                    : !same(actual, wanted)) fail("Factory forward edge differs: " + field);
    }
    function verifyReadback(contract, receipt, partial) {
        var object = live(receipt.root);
        if (String(object.entity) !== intent.entity) fail("Mixer factory root type differs");
        if (!partial)
            Object.keys(intent.properties).forEach(function (field) {
                if (object[field] !== intent.properties[field]) fail("Factory scalar differs: " + field);
            });
        Object.keys(intent.relationships).forEach(function (field) {
            var links = intent.relationships[field];
            matchLinks(object, field, Array.isArray(links) ? links : [links], partial);
        });
        var expectedIds = {};
        expectedIds[receipt.root] = intent.entity;
        [intent.required_factory_children, intent.required_factory_collections].forEach(function (fields) {
            Object.keys(fields).forEach(function (field) {
                parts[field] = child(object, field, fields[field]);
                expectedIds[parts[field]] = fields[field];
            });
        });
        if (intent.entity === "MixerReturn") {
            parts.fader = child(live(parts.effectChain), "effects", "MixerBusFader");
            expectedIds[parts.fader] = "MixerBusFader";
        }
        intent.snapshot_volume_overrides.forEach(function (row) {
            var target = row.automatableObject.toLowerCase(), propertyId = receipt.volume_properties[target];
            if (!propertyId && partial) return;
            var property = live(propertyId);
            if (String(property.entity) !== "SnapshotProperty" || property.propertyName !== "volume" || property.value !== row.value)
                fail("Factory Snapshot volume property differs");
            matchLinks(property, "snapshot", [receipt.root]);
            matchLinks(property, "automatableObject", [target]);
            expectedIds[propertyId] = "SnapshotProperty";
        });
        extra = {};
        types.forEach(function (entity) {
            var after = census(entity);
            Object.keys(baseline[entity]).forEach(function (key) {
                if (baseline[entity][key] && after[key] !== true) fail("Factory removed an existing live GUID");
                if (!baseline[entity][key] && after[key] === true) fail("Factory revived an existing tombstone");
            });
            Object.keys(after).forEach(function (key) {
                if (after[key] && !own.call(baseline[entity], key)) extra[key] = entity;
            });
        });
        if (Object.keys(expectedIds).length !== 1 + Object.keys(parts).length + Object.keys(receipt.volume_properties).length ||
                JSON.stringify(Object.keys(expectedIds).sort()) !== JSON.stringify(Object.keys(extra).sort()) ||
                Object.keys(expectedIds).some(function (key) { return expectedIds[key] !== extra[key]; }))
            fail("Factory GUID delta does not match the native readback closure");
        if (partial) {
            checkedExisting(receipt);
            var permitted = {};
            permitted[receipt.root] = intent.relationships;
            Object.keys(receipt.volume_properties).forEach(function (target) {
                permitted[receipt.volume_properties[target]] = {automatableObject: target};
            });
            Object.keys(expectedIds).forEach(function (key) {
                var owner = live(key), allowed = permitted[key] || {};
                for (var field in owner.relationships) {
                    if (field === "toString" || field === "dump") continue;
                    var value = allowed[field] || [], accepted = Array.isArray(value) ? value : [value];
                    direct(owner, field).forEach(function (ref) {
                        if (!own.call(expectedIds, ref) && accepted.indexOf(ref) === -1)
                            fail("Unapproved external relation from owned mixer object: " + field);
                    });
                }
            });
        }
        return true;
    }
    function birth(receipt) {
        if (!receipt || !root || !allocations.length || allocations[0].id !== root || allocations[0].entity !== intent.entity)
            fail("Missing causal mixer root allocation");
        var properties = {};
        allocations.slice(1).forEach(function (row) {
            var obj = live(row.id);
            if (row.entity !== "SnapshotProperty" || String(obj.entity) !== row.entity) fail("Unproved explicit mixer birth");
            var targets = direct(obj, "automatableObject");
            if (targets.length !== 1 || properties[targets[0]]) fail("Unattached or ambiguous SnapshotProperty birth");
            properties[targets[0]] = row.id;
        });
        receipt = {root:root, volume_properties:properties};
        verifyReadback(binding, receipt, true);
        return {root:root, volume_properties:properties, children:parts, census_delta:extra,
            allocations:allocations, census_preimage:baseline};
    }
    function recover() {
        if (!proof || !proof.root || !proof.allocations || !proof.census_preimage) fail("No recorded mixer ownership proof");
        root = proof.root;
        allocations = proof.allocations;
        baseline = proof.census_preimage;
        var current = birth(proof);
        if (!same(current, proof)) fail("Mixer ownership changed before recovery");
        authority(binding, "delete_owned_root");
        writing = true;
        if (project.deleteObject(live(root)) !== true) fail("Native mixer deletion did not return success");
        deletes.push(root);
        authority(binding, "verify_recovery");
        Object.keys(current.census_delta).forEach(function (ref) {
            var object = project.lookup(ref);
            if (object && (id(object) !== ref || String(object.entity) !== current.census_delta[ref] || object.isValid !== false))
                fail("Owned mixer object survived native deletion");
        });
        types.forEach(function (entity) {
            var after = census(entity);
            Object.keys(baseline[entity]).forEach(function (ref) {
                if ((baseline[entity][ref] === true) !== (after[ref] === true)) fail("Existing mixer object changed during recovery");
            });
            Object.keys(after).forEach(function (ref) {
                if (after[ref] && !own.call(baseline[entity], ref)) fail("Unexpected live mixer object after recovery");
            });
        });
        checkedExisting(null);
        return {ok:true, phase:phase, writes_attempted:writing, deletes:deletes,
            owned_absent:Object.keys(current.census_delta).sort()};
    }
    try {
        authority(binding, "native_preimage");
        if (action === "recover") return recover();
        if (action !== "create") fail("Unknown mixer Apply command");
        pendingAbsent();
        checkedExisting(null);
        types.forEach(function (entity) { baseline[entity] = census(entity); });
        var receipt = createProjectMixerObject(binding, {
            requireAuthority: authority,
            resolve: live,
            allocateOwned: function (entity) {
                if (!own.call(baseline, entity)) fail("Factory type is outside the reviewed grant");
                if (!writing) pendingAbsent();
                authority(binding, "native_create:" + entity);
                writing = true;
                var obj = project.create(entity), key = id(obj);
                if (own.call(baseline[entity], key)) fail("Factory returned a pre-existing GUID");
                allocations.push({id:key, entity:String(obj.entity)});
                if (root === null) root = key;
                return obj;
            },
            verifyReadback: verifyReadback
        });
        return {ok:true, phase:phase, writes_attempted:writing, proof:birth(receipt)};
    } catch (error) {
        var failedPhase = phase, owned = null, proofError = null;
        if (action === "create" && writing) {
            try { authority(binding, "capture_partial_birth"); owned = birth({}); }
            catch (captureError) { proofError = String(captureError); }
        }
        return {ok:false, phase:failedPhase, error:String(error), writes_attempted:writing,
            allocations:allocations, proof:owned, proof_error:proofError, deletes:deletes};
    }
}
