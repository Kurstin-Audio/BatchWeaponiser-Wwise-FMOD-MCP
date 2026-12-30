// Fixed, data-only Studio operation. No menu action, Save or Build.
(function (input) {
    "use strict";
    var p = studio.project;
    function check(value, reason) {
        if (!value) throw new Error("nest_stage_pairs: " + reason);
    }
    function same(a, b) { return Math.abs(a - b) < 0.000001; }
    check(p.filePath === input.project && p.workspace.id === input.workspace, "project changed");
    var owner = p.lookup(input.event), stage = p.lookup(input.stage);
    var single = input.phase === null, gateParameter = single ? stage : p.lookup(input.phase);
    var release = single ? 0 : 2;
    check(owner && owner.entity === "Event" && !owner.isPlaying(), "expected a stopped event");
    check(stage && stage.entity === "GameParameter" && !stage.isGlobal &&
        stage.parameterType === 2 && stage.maximum > owner.groupTracks.length, "local labeled stage");
    check(single || (gateParameter && gateParameter.entity === "GameParameter" &&
        stage.id !== gateParameter.id && !gateParameter.isGlobal && gateParameter.initialValue === 1 &&
        gateParameter.maximum === 3 && gateParameter.parameterType === 2), "local phase");
    var tracks = owner.groupTracks.slice(), timeline = owner.timeline;
    check(!owner.parameters.length && tracks.length > 0 && tracks.length <= 16 &&
        timeline.modules.length === tracks.length * 2 && timeline.markers.length === 1 &&
        timeline.markers[0].entity === "SustainPoint" && owner.automatableProperties.maxVoices === 65,
        "expected one sustain, unbounded parent and paired timeline sounds");
    check(!p.model.Event.findInstances().some(function (e) {
        return e.folder && e.folder.id === owner.id;
    }), "parent already has nested events");
    var hold = timeline.markers[0].position;
    var fields = ["initialValue", "finalValue", "peakValue", "sustainValue",
                  "attackTime", "releaseTime", "holdTime", "decayTime"];
    function describe(sound, index) {
        var conditions = sound.triggerConditions;
        check(sound.entity === "SingleSound" && sound.audioFile && !sound.looping &&
            conditions.length === 1 && conditions[0].entity === "ParameterCondition" &&
            conditions[0].parameter.id === stage.id && conditions[0].minimum === index &&
            conditions[0].maximum === index, "unexpected selector or sound");
        return {id: sound.id, audio: sound.audioFile.id, gain: sound.volume, length: sound.length};
    }
    var pairs = tracks.map(function (track, i) {
        check(track.modules.length === 2, "track must contain one pair");
        var a = track.modules[0], b = track.modules[1], fade = b.fadeOutCurve;
        var first = describe(a, i + 1), second = describe(b, i + 1);
        check(a.start === 0 && a.isAsync && a.isCutoff && !b.isAsync &&
            same(a.length, b.start) && same(b.start - hold, 0.001) && hold > 0 &&
            !a.fadeOutCurve && !a.fadeInCurve && !b.fadeInCurve && a.modulators.length === 1 &&
            a.modulators[0].entity === "ADSRModulator" && !b.modulators.length, "unexpected envelope or timing");
        first.envelope = fields.map(function (key) { return a.modulators[0][key]; });
        if (fade) {
            check(fade.startPoint.value === 1 && fade.endPoint.value === 0 &&
                fade.startPoint.position >= b.start && same(fade.endPoint.position, b.start + b.length),
                "unsupported fade");
            second.fade = [fade.endPoint.position - fade.startPoint.position, fade.startPoint.curveShape];
        }
        return {track: track.id, stage: i + 1, charge: first, hit: second};
    });
    var before = {event: owner.id, path: owner.getPath(), sustain: hold, pairs: pairs};
    if (!input.apply) return JSON.stringify(before);
    check(JSON.stringify(before) === JSON.stringify(input.expected), "live mix changed");
    function page(event, parameter) {
        var sheet = p.create("ParameterProxy");
        sheet.preset = parameter;
        sheet.event = event;
        return sheet;
    }
    // Use the event automatically created by EventSound, leaving no orphan.
    function nested(track, sheet, at, parent, name) {
        var sound = track.addSound(sheet, "EventSound", at, 1);
        var child = sound.event;
        check(child && child.folder.id === parent.id && !child.groupTracks.length &&
            !child.banks.length && child.references.length === 1, "unexpected EventSound factory result");
        child.name = name;
        child.outputFormat = parent.outputFormat;
        return child;
    }
    var selector = page(owner, stage), replaced = [], created = [];
    pairs.forEach(function (pair, i) {
        var track = tracks[i], a = track.modules[0], b = track.modules[1];
        replaced.push(a, b);
        var child = nested(track, selector, pair.stage, owner, "Stage " + pair.stage);
        child.automatableProperties.maxVoices = 1;
        child.automatableProperties.voiceStealing = 3; // None
        var local = child.addGroupTrack("Charge / Hit"), gate = page(child, gateParameter);
        // Hold only the empty timeline. The charge itself always plays once.
        var wait = p.create("LoopRegion");
        wait.timeline = child.timeline;
        wait.markerTrack = child.markerTracks[0] || child.addMarkerTrack();
        wait.position = 0;
        wait.length = hold;
        var start = single ? pair.stage : 0, end = single ? pair.stage : 1;
        wait.addParameterCondition(gateParameter, start, end);
        var charge = local.addSound(gate, "SingleSound", start, end - start + 1);
        charge.audioFile = a.audioFile;
        charge.volume = a.volume;
        charge.isAsync = true;
        charge.isCutoff = true;
        charge.looping = false;
        var env = charge.addModulator("ADSRModulator", "volume");
        fields.forEach(function (key, j) { env[key] = pair.charge.envelope[j]; });
        // Keep trim, fade and offset relative to KeyOff on a time-based sheet.
        var tail = nested(local, gate, release, child, "Hit");
        var hit = tail.addGroupTrack("Hit").addSound(tail.timeline, "SingleSound", 0.001, b.length);
        hit.audioFile = b.audioFile;
        hit.volume = b.volume;
        if (pair.hit.fade) {
            hit.setFadeOutCurve(pair.hit.fade[0], pair.hit.fade[1]);
            var curve = hit.fadeOutCurve;
            check(curve && same(curve.endPoint.position - curve.startPoint.position, pair.hit.fade[0]) &&
                same(curve.startPoint.curveShape, pair.hit.fade[1]), "fade mismatch");
        }
        check(child.automatableProperties.maxVoices === 1 &&
            child.automatableProperties.voiceStealing === 3 && hit.audioFile.id === pair.hit.audio &&
            charge.audioFile.id === pair.charge.audio && !charge.looping && charge.isCutoff &&
            hit.volume === pair.hit.gain && charge.volume === pair.charge.gain && same(hit.length, b.length) &&
            fields.every(function (key, j) { return same(env[key], pair.charge.envelope[j]); }), "mix mismatch");
        created.push(child.id, tail.id);
    });
    var command = owner.addGroupTrack("KeyOff").addSound(timeline, "CommandSound", hold + 0.001, 0.075);
    command.commandType = 3;
    command.commandTarget = gateParameter;
    command.targetValue = release;
    check(command.commandTarget.id === gateParameter.id && command.targetValue === release, "release command");
    // Leave the originals in place until all new instruments have been checked.
    replaced.forEach(function (sound) { check(p.deleteObject(sound), "old sound removal"); });
    check(timeline.modules.length === 1 && selector.modules.length === pairs.length, "parent readback");
    return JSON.stringify({event: owner.id, created: created, command: command.id});
})
