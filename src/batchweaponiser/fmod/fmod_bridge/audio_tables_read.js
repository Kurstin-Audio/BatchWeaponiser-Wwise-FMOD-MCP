/* Fixed read-only AudioTable/Bank census. No path expansion, file IO or writes.
 * sourceDirectory and Bank.audioTable are documented by FMOD's scripting example.
 * Other properties/relationships are retained without assigning them semantics.
 */
function readAudioTables(cap) {
    var p=studio.project, problems=[], truncated=false, work=0, textRead=0;
    var identity={project_path:p.filePath,workspace_id:String(p.workspace.id).toLowerCase()};
    function fail(message) {throw Error(message);}
    function count(n) {work+=n;if(work>cap*64) {truncated=true;fail("AudioTable work budget exceeded");}}
    function text(value) {
        if(typeof value!=="string" || value.length>32768) fail("unreadable AudioTable text");
        textRead+=value.length;
        if(textRead>1000000) {truncated=true;fail("AudioTable text budget exceeded");}
        return value;
    }
    function live(o) {
        if(!o || o.isValid!==true || !o.id || !o.entity) fail("unreadable AudioTable census object");
        return o;
    }
    function id(o) {return String(live(o).id).toLowerCase();}
    function array(xs) {
        if(!xs || typeof xs==="string" || typeof xs.length!=="number" || xs.length<0 || Math.floor(xs.length)!==xs.length)
            fail("unreadable AudioTable array");
        if(xs.length>cap) {truncated=true;fail("AudioTable census limit exceeded");}
        count(xs.length);return xs;
    }
    function keys(map) {
        if(!map || typeof map!=="object") fail("AudioTable map is unavailable");
        var result=[];
        for(var key in map) {
            if(["parent","toString","dump"].indexOf(key)!==-1) continue;
            count(1);result.push(text(key));
        }
        result.sort();return result;
    }
    function instances(name) {
        var model=p.model[name];
        if(!model || typeof model.findInstances!=="function") fail("missing AudioTable census model: "+name);
        var xs=array(model.findInstances({includeDerivedTypes:true})), result=[], seen={};
        for(var i=0;i<xs.length;i++) {
            var o=xs[i];if(o && o.isValid===false) continue;
            var identifier=id(o);
            if(String(o.entity)!==name) fail("unsupported derived AudioTable census entity");
            if(seen[identifier]) fail("duplicate AudioTable census object");
            seen[identifier]=true;result.push(o);
        }
        result.sort(function(a,b){return id(a)<id(b)?-1:1;});return result;
    }
    function scalar(value) {
        count(1);
        if(value===null || typeof value==="boolean" || (typeof value==="number" && isFinite(value))) return value;
        if(typeof value==="string") return text(value);
        fail("unsupported AudioTable property value");
    }
    function property(value) {
        if(Object.prototype.toString.call(value)==="[object Array]") {
            var xs=array(value), result=[];
            for(var i=0;i<xs.length;i++) result.push(scalar(xs[i]));
            return result;
        }
        return scalar(value);
    }
    function relation(o,key) {
        var r=o.relationships && o.relationships[key];
        if(!r || ["ToOne","ToMany"].indexOf(r.cardinality)===-1 || typeof r.isOrdered!=="boolean")
            fail("unreadable AudioTable relationship: "+key);
        var xs=array(r.destinations), ds=[], seen={};
        if(r.cardinality==="ToOne" && xs.length>1) fail("invalid AudioTable ToOne relationship");
        for(var i=0;i<xs.length;i++) {
            var identifier=id(xs[i]);if(seen[identifier]) fail("duplicate AudioTable relationship destination");
            seen[identifier]=true;ds.push({id:identifier,entity:text(String(xs[i].entity))});
        }
        if(!r.isOrdered) ds.sort(function(a,b){return a.id<b.id?-1:1;});
        return {cardinality:r.cardinality,ordered:r.isOrdered,destinations:ds};
    }
    function collect() {
        var tables=instances("AudioTable"), banks=instances("Bank"), result={tables:[],banks:[]}, bytes=0;
        if(tables.length+banks.length>cap) {truncated=true;fail("total AudioTable node limit exceeded");}
        function append(list,row) {
            bytes+=JSON.stringify(row).length;
            if(bytes>1500000) {truncated=true;fail("AudioTable serialized budget exceeded");}
            list.push(row);
        }
        for(var ti=0;ti<tables.length;ti++) {
            // Declared names are data; an unknown __proto__ field must survive
            // serialization instead of invoking Object.prototype's setter.
            var table=tables[ti], props=Object.create(null), relations=Object.create(null), pk=keys(table.properties), rk=keys(table.relationships);
            for(var pi=0;pi<pk.length;pi++) {
                if(/^ui/.test(pk[pi]) || ["isSelected","cursorPosition","playheadPosition"].indexOf(pk[pi])!==-1) continue;
                props[pk[pi]]=property(table[pk[pi]]);
            }
            if(typeof props.sourceDirectory!=="string") fail("AudioTable.sourceDirectory is unavailable");
            for(var ri=0;ri<rk.length;ri++) relations[rk[ri]]=relation(table,rk[ri]);
            append(result.tables,{id:id(table),entity:"AudioTable",properties:props,relationships:relations});
        }
        for(var bi=0;bi<banks.length;bi++) {
            var bank=banks[bi], link=relation(bank,"audioTable");
            if(link.cardinality!=="ToOne" || typeof bank.getPath!=="function") fail("Bank.audioTable contract is unavailable");
            var path=bank.getPath();if(typeof path!=="string" || !path || path.length>32768) fail("unreadable Bank path");
            append(result.banks,{id:id(bank),path:path,audio_table:link});
        }
        return result;
    }
    var result={tables:[],banks:[]};
    try {
        result=collect();var again=collect();
        if(JSON.stringify(result)!==JSON.stringify(again)) fail("AudioTable census changed during inspection");
        if(p.filePath!==identity.project_path || String(p.workspace.id).toLowerCase()!==identity.workspace_id)
            fail("project changed during AudioTable inspection");
    } catch(error) {problems.push(String(error));}
    result.schema=1;result.project_path=identity.project_path;result.workspace_id=identity.workspace_id;
    result.problems=problems;result.truncated=truncated;return result;
}
