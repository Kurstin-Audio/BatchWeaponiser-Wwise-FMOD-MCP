"use strict";

/* Fixed authoring step for an owning project mixer host. The host supplies
 * identity/lease checks, a causal allocation journal and Metadata settlement.
 * This file does not register a Bridge command or accept an arbitrary script. */
function createProjectMixerObject(binding, host) {
    var operations = {
        create_mixer_vca: "MixerVCA",
        create_mixer_return: "MixerReturn",
        add_mixer_send: "MixerSend",
        create_mixer_snapshot: "Snapshot"
    };
    var guid = /^\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}$/i;
    var own = Object.prototype.hasOwnProperty;
    if (!binding || !own.call(operations, binding.operation) || binding.live_validation_required !== false ||
            !binding.data || !binding.observations || typeof binding.binding_sha256 !== "string" ||
            !/^[0-9a-f]{64}$/.test(binding.binding_sha256))
        throw Error("Exact live project mixer binding required");
    if (!host || typeof host.requireAuthority !== "function" || typeof host.allocateOwned !== "function" ||
            typeof host.resolve !== "function" || typeof host.verifyReadback !== "function")
        throw Error("Owning project mixer host required");

    var data = binding.data, allocated = Object.create(null), receipt = {root: null, volume_properties: {}};
    var entities = Object.create(null);

    function checkedId(value, label) {
        if (typeof value !== "string" || !guid.test(value)) throw Error("Invalid mixer GUID: " + label);
        return value.toLowerCase();
    }

    function resolve(ref, types) {
        var id = checkedId(ref, "existing mixer target"), object = host.resolve(id);
        if (!object || object.isValid !== true || checkedId(object.id, "resolved mixer target") !== id ||
                types.indexOf(String(object.entity)) === -1 || allocated[id])
            throw Error("Existing mixer target differs from its reviewed identity or type");
        entities[id] = true;
        return object;
    }

    function allocate(entity) {
        host.requireAuthority(binding, "before_allocate:" + entity);
        var object = host.allocateOwned(entity), id;
        if (!object || String(object.entity) !== entity)
            throw Error("Mixer factory returned the wrong entity");
        id = checkedId(object.id, "factory allocation");
        if (allocated[id] || entities[id] || own.call(binding.observations, id))
            throw Error("Mixer factory returned a previously observed GUID");
        allocated[id] = true;
        host.requireAuthority(binding, "after_allocate:" + entity);
        return object;
    }

    function write(object, field, value) {
        var id = checkedId(object.id, "write target");
        if (!allocated[id]) throw Error("Mixer scalar and forward edges require an owned allocation");
        host.requireAuthority(binding, "before_set:" + field);
        object[field] = value;
        host.requireAuthority(binding, "after_set:" + field);
    }

    var mixer, output, chain, sendTarget, folder, members, overrides, source;
    var named = binding.operation !== "add_mixer_send";
    var root, relation, row, object;
    host.requireAuthority(binding, "before_resolve");
    if (named && (typeof data.name !== "string" || !data.name))
        throw Error("A reviewed mixer name is required");
    if (binding.operation === "create_mixer_vca") {
        mixer = resolve(data.mixer, ["Mixer"]);
        members = data.members.map(function (id) { return resolve(id, ["MixerGroup", "MixerReturn"]); });
    } else if (binding.operation === "create_mixer_return") {
        output = resolve(data.output, ["MixerGroup", "MixerMaster"]);
    } else if (binding.operation === "add_mixer_send") {
        source = resolve(data.source_bus, ["MixerGroup", "MixerReturn"]);
        chain = resolve(data.effect_chain, ["MixerBusEffectChain"]);
        sendTarget = resolve(data.return_bus, ["MixerReturn"]);
        if (!chain.bus || checkedId(chain.bus.id, "effect chain owner") !== checkedId(source.id, "source bus"))
            throw Error("Mixer Send effect chain owner changed");
        if (typeof data.level_db !== "number" || !isFinite(data.level_db))
            throw Error("A finite reviewed Send level is required");
    } else {
        mixer = resolve(data.mixer, ["Mixer"]);
        folder = resolve(data.folder, ["SnapshotGroup", "SnapshotList"]);
        overrides = (data.volume_overrides || []).map(function (entry) {
            if (typeof entry.volume_db !== "number" || !isFinite(entry.volume_db))
                throw Error("A finite reviewed Snapshot volume is required");
            return {value: entry.volume_db, target: resolve(entry.target, ["MixerGroup", "MixerMaster", "MixerReturn", "MixerVCA"])};
        });
    }
    host.requireAuthority(binding, "before_factory");
    root = allocate(operations[binding.operation]);
    receipt.root = checkedId(root.id, "root allocation");
    if (named) write(root, "name", data.name);
    if (binding.operation === "create_mixer_vca") {
        write(root, "mixer", mixer);
        relation = root.relationships && root.relationships.slaves;
        if (!relation || typeof relation.add !== "function")
            throw Error("MixerVCA.slaves relationship insertion unavailable");
        members.forEach(function (member) {
            host.requireAuthority(binding, "before_add:slaves");
            relation.add(member);
            host.requireAuthority(binding, "after_add:slaves");
        });
    } else if (binding.operation === "create_mixer_return") {
        write(root, "output", output);
    } else if (binding.operation === "add_mixer_send") {
        write(root, "mixerReturn", sendTarget);
        write(root, "level", data.level_db);
        write(root, "owner", chain);
    } else {
        write(root, "folder", folder);
        write(root, "mixer", mixer);
        for (var i = 0; i < overrides.length; i++) {
            row = overrides[i];
            object = allocate("SnapshotProperty");
            write(object, "propertyName", "volume");
            write(object, "value", row.value);
            write(object, "automatableObject", row.target);
            write(object, "snapshot", root);
            receipt.volume_properties[checkedId(row.target.id, "Snapshot target")] = checkedId(object.id, "SnapshotProperty");
        }
    }
    host.requireAuthority(binding, "before_readback");
    if (root.isValid !== true || checkedId(root.id, "readback root") !== receipt.root ||
            host.verifyReadback(binding, receipt) !== true)
        throw Error("Project mixer readback was not proved");
    host.requireAuthority(binding, "after_readback");
    return receipt;
}

if (typeof module !== "undefined" && module.exports) module.exports = createProjectMixerObject;
