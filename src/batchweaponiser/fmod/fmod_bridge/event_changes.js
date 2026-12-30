// Fixed Studio entry point. The host binds this file and the live preview to a one-use token.
(function (request) {
    "use strict";
    var project = studio.project, op = request.operation;
    function check(value, message) {
        if (!value) throw Error(message);
    }
    function identity() {
        check(project.filePath === request.project && project.workspace.id === request.workspace,
              "Project or workspace changed");
    }
    function resolve(id, kinds) {
        var item = project.lookup(id);
        check(item && item.isValid === true && item.id === id && kinds.indexOf(item.entity) >= 0,
              "Missing or incompatible object: " + id);
        return item;
    }
    function describe(item) {
        check(item && item.isValid === true && item.id, "Invalid relationship");
        return {id: item.id, path: item.getPath() || item.id};
    }
    function ordered(items) {
        return items.map(describe).sort(function (a, b) {
            return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
        });
    }
    function same(left, right) {
        if (typeof left === "number" && typeof right === "number")
            return Math.abs(left - right) < 0.00001;
        return JSON.stringify(left) === JSON.stringify(right);
    }
    identity();
    var event = resolve(op.event, ["Event"]);
    check(!event.isPlaying(), "Stop this Event before changing it");
    var changes = op.changes || {}, master = event.mixer.masterBus, input = event.mixerInput;
    var target = event;
    if (op.instrument) {
        target = resolve(op.instrument, ["SingleSound", "MultiSound", "EventSound", "CommandSound"]);
        check(event.groupTracks.some(function (track) {
            return track.modules.some(function (item) { return item.id === target.id; });
        }) || event.masterTrack && event.masterTrack.modules.some(function (item) {
            return item.id === target.id;
        }), "Instrument is not on the selected Event");
    }
    var destination = changes.output && resolve(changes.output, ["MixerGroup", "MixerMaster"]);
    var folder = changes.folder && resolve(changes.folder, ["EventFolder", "MasterEventFolder"]);
    var banks = changes.banks && changes.banks.map(function (id) { return resolve(id, ["Bank"]); });
    if (changes.name || folder) {
        var old = event.getPath();
        var parent = folder ? folder.getPath() : old.slice(0, old.lastIndexOf("/") + 1);
        var newPath = parent.replace(/\/$/, "") + "/" + (changes.name || event.name);
        var occupied = project.lookup(newPath);
        check(!occupied || occupied.isValid === false || occupied.id === event.id,
              "Destination Event path already exists");
    }
    function owner(key) {
        if (!op.instrument && (key === "volume" || key === "pitch")) return master;
        return target;
    }
    function read(key) {
        if (key === "output") return describe(input.output);
        if (key === "folder") return describe(event.folder);
        if (key === "banks") return ordered(event.banks);
        var value = owner(key)[key];
        check(typeof value === typeof changes[key], "Unsupported property: " + key);
        return value;
    }
    function desired(key) {
        if (key === "output") return describe(destination);
        if (key === "folder") return describe(folder);
        if (key === "banks") return ordered(banks);
        return changes[key];
    }
    function preview() {
        identity();
        var result = {event: describe(event), target: target.id, master: master.id,
                      input: input.id, output: describe(input.output), banks: ordered(event.banks),
                      before: {}, after: {}};
        Object.keys(changes).sort().forEach(function (key) {
            result.before[key] = read(key);
            result.after[key] = desired(key);
        });
        if (newPath) result.destination = newPath;
        if (op.type === "delete_event") {
            result.references = ordered(event.references || []);
        }
        return result;
    }
    var model = preview();
    if (request.mode === "preview") return JSON.stringify(model);
    check(request.mode === "apply" && same(model, request.expected), "Preview changed");
    identity();
    if (op.type === "delete_event") {
        var oldPath = model.event.path;
        check(project.deleteObject(event) === true, "Studio refused Event deletion");
        var byId = project.lookup(op.event), byPath = project.lookup(oldPath);
        check((!byId || byId.isValid === false) && (!byPath || byPath.isValid === false),
              "Event still resolves after deletion");
        identity();
        return JSON.stringify({deleted: op.event, path: oldPath});
    }
    check(op.type === "edit_event", "Unsupported Event operation");
    Object.keys(changes).sort().forEach(function (key) {
        if (same(model.before[key], model.after[key])) return;
        if (key === "output") input.output = destination;
        else if (key === "folder") event.folder = folder;
        else if (key === "banks") {
            var original = event.banks.slice();
            banks.forEach(function (bank) {
                if (!original.some(function (b) {return b.id === bank.id;}))
                    event.relationships.banks.add(bank);
            });
            original.forEach(function (bank) {
                if (changes.banks.indexOf(bank.id) < 0) event.relationships.banks.remove(bank);
            });
        } else owner(key)[key] = changes[key];
    });
    identity();
    var after = preview();
    check(!newPath || after.event.path === newPath, "Unexpected Event path after edit");
    Object.keys(changes).forEach(function (key) {
        check(same(after.before[key], model.after[key]), "Readback mismatch: " + key);
    });
    return JSON.stringify(after);
})
