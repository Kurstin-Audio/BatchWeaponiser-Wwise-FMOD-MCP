/* Fixed official 2.03 Sound fade-curve write helpers. Host supplies trusted SDK only. */
/* BEGIN FIXED FADE CURVE WRITE */
// Official 2.03 Sound.setFadeInCurve / setFadeOutCurve(length, curveShape).
// length approaching 0 removes/does not add a curve. curveShape is optional
// (default when omitted). This does not invent a point format or use AHDSR.
// Numeric length/shape readback is not officially documented; presence may
// be observed from fadeInCurve/fadeOutCurve relationship maps when readable.
var FADE_SOUND_ENTITIES = ["SingleSound", "MultiSound", "ProgrammerSound", "EventSound"];
var FADE_RELATIONSHIPS = {in: "fadeInCurve", out: "fadeOutCurve"};
var FADE_METHODS = {in: "setFadeInCurve", out: "setFadeOutCurve"};
function officialFadePresence(sound, relationship) {
    // Relationship destinations only. Empty destinations are not proof that a
    // FadeCurve or AutomationPoint object is gone.
    var rel = sound.relationships && sound.relationships[relationship];
    if (rel === undefined || rel === null) return "absent";
    var ds = rel.destinations;
    if (Object.prototype.toString.call(ds) !== "[object Array]")
        throw new BridgeError("E_STUDIO_ERROR", "Fade relationship destinations are unreadable: " + relationship);
    return ds.length > 0 ? "present" : "absent";
}
function applyOfficialFadeCurve(sound, side, length, curveShapeOmitted, curveShape) {
    var entity = String(sound.entity);
    if (FADE_SOUND_ENTITIES.indexOf(entity) < 0)
        throw new BridgeError("E_BAD_ARGS", "Fade curves are limited to addressable Sound types on a track or playlist");
    if (typeof length !== "number" || !isFinite(length) || length < 0)
        throw new BridgeError("E_BAD_ARGS", "Official setFade* length must be a finite number >= 0");
    if (!curveShapeOmitted && (typeof curveShape !== "number" || !isFinite(curveShape)))
        throw new BridgeError("E_BAD_ARGS", "Official curveShape must be a finite number when provided");
    var method = FADE_METHODS[side];
    if (typeof sound[method] !== "function")
        throw new BridgeError("E_STUDIO_ERROR", "Official " + method + " is unavailable on this Sound");
    if (curveShapeOmitted) sound[method](length);
    else sound[method](length, curveShape);
}
function requireFadeCurveInput(input) {
    var allowed = ["nonce", "planId", "operationId", "ref", "event", "side", "length",
        "curveShape", "expectedFadePresence", "beforeGraph", "recovery"];
    for (var key in input) if (allowed.indexOf(key) === -1) {
        if (["points", "curve", "curvePoints", "fadePoints", "coordinates", "values", "automationPoints"].indexOf(key) >= 0)
            throw new BridgeError("E_BAD_ARGS", "Official 2.03 fade curves use length and optional curveShape only; point/coordinate payloads are refused");
        throw new BridgeError("E_BAD_ARGS", "Unknown fade curve field: " + key);
    }
    var side = requireString(input, "side");
    if (side !== "in" && side !== "out")
        throw new BridgeError("E_BAD_ARGS", "fade side must be in or out");
    if (typeof input.length !== "number" || !isFinite(input.length) || input.length < 0)
        throw new BridgeError("E_BAD_ARGS", "Official setFade* length must be a finite number >= 0");
    var omitted = !("curveShape" in input);
    if (!omitted && (typeof input.curveShape !== "number" || !isFinite(input.curveShape)))
        throw new BridgeError("E_BAD_ARGS", "Official curveShape must be a finite number when provided");
    if (input.expectedFadePresence !== "absent" && input.expectedFadePresence !== "present")
        throw new BridgeError("E_BAD_ARGS", "expectedFadePresence must be absent or present");
    return {side: side, relationship: FADE_RELATIONSHIPS[side], method: FADE_METHODS[side],
        length: input.length, curveShapeOmitted: omitted, curveShape: omitted ? null : input.curveShape};
}
var FADE_OBJECT_ENTITIES = ["FadeCurve", "AutomationPoint"];
var FADE_POINT_RELATIONSHIPS = ["startPoint", "endPoint"];
function officialRelationshipDestinations(object, relationship) {
    var rel = object && object.relationships && object.relationships[relationship];
    if (rel === undefined || rel === null) return [];
    var ds = rel.destinations;
    if (Object.prototype.toString.call(ds) !== "[object Array]")
        throw new BridgeError("E_STUDIO_ERROR", "Fade relationship destinations are unreadable: " + relationship);
    return ds;
}
function collectOfficialFadeSideObjects(sound, relationship) {
    // Official Sound fadeInCurve/fadeOutCurve destinations, then each
    // FadeCurve startPoint/endPoint destinations. Presence of those
    // relationships is not proof of absence of other objects.
    var collected = [], seen = {};
    function take(object, expectedEntity, context) {
        if (object === undefined || object === null)
            throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is missing");
        if (object.isValid !== true)
            throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is not live");
        if (String(object.entity) !== expectedEntity)
            throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination is not " + expectedEntity);
        if (typeof object.id !== "string" || !object.id)
            throw new BridgeError("E_STUDIO_ERROR", "Official " + context + " destination has no identity");
        var id = String(object.id);
        if (seen[id]) {
            if (seen[id] !== expectedEntity)
                throw new BridgeError("E_AMBIGUOUS", "Fade object identity collided across entity types");
            return;
        }
        seen[id] = expectedEntity;
        collected.push(object);
    }
    var curves = officialRelationshipDestinations(sound, relationship);
    for (var i = 0; i < curves.length; i++) {
        take(curves[i], "FadeCurve", relationship);
        var curve = curves[i];
        for (var p = 0; p < FADE_POINT_RELATIONSHIPS.length; p++) {
            var relName = FADE_POINT_RELATIONSHIPS[p];
            var points = officialRelationshipDestinations(curve, relName);
            for (var j = 0; j < points.length; j++)
                take(points[j], "AutomationPoint", relName);
        }
    }
    return collected;
}
function fadeEntityIdsFromGraph(graph) {
    var ids = [], seen = {};
    var nodes = graph && graph.nodes;
    if (Object.prototype.toString.call(nodes) !== "[object Array]")
        throw new BridgeError("E_AMBIGUOUS", "Fade Event graph nodes are unreadable");
    for (var i = 0; i < nodes.length; i++) {
        var node = nodes[i];
        if (!node) continue;
        var entity = String(node.entity || "");
        if (FADE_OBJECT_ENTITIES.indexOf(entity) < 0) continue;
        var id = String(node.id || "");
        if (!id) throw new BridgeError("E_AMBIGUOUS", "Fade Event graph node has no identity");
        if (seen[id]) continue;
        seen[id] = true;
        ids.push(id);
    }
    return ids;
}
function selectJournalableThisPlanFadeObjects(sound, relationship, beforeGraph, presenceBefore, length, alreadyCreatedIds, thisPlanSoundAndEvent) {
    // This-plan journal only: official setFade* on a this-plan created
    // Sound and Event, starting from absent presence, length > 0.
    // Ids already in the before Event graph or already created by this
    // plan are not journaled (including 0828-style residuals or relinks).
    if (presenceBefore !== "absent" || !(length > 0) || thisPlanSoundAndEvent !== true)
        return [];
    var beforeIds = fadeEntityIdsFromGraph(beforeGraph || {nodes: []});
    var beforeSet = {};
    for (var i = 0; i < beforeIds.length; i++) beforeSet[beforeIds[i]] = true;
    var already = {};
    alreadyCreatedIds = alreadyCreatedIds || [];
    for (var j = 0; j < alreadyCreatedIds.length; j++) already[String(alreadyCreatedIds[j])] = true;
    var after = collectOfficialFadeSideObjects(sound, relationship);
    var selected = [];
    for (var k = 0; k < after.length; k++) {
        var id = String(after[k].id);
        if (beforeSet[id] || already[id]) continue;
        selected.push(after[k]);
    }
    return selected;
}
/* END FIXED FADE CURVE WRITE */
