/* Fixed JSON report store. No Studio calls, eval, IO or dispatch. A report is
 * data, not permission or native completion proof. UTF-8 chunks keep aggregate
 * evidence out of the bounded Script Server envelope; nothing is truncated. */
function createJsonReportStore(value) {
    var CHUNK=65536,LIMIT=64*1024*1024,parts=[],hex="",size=0,discarded=false;
    // Validate before stringify: never invoke accessors/toJSON, omit hidden or
    // symbolic evidence, coerce nonfinite values, or replace invalid Unicode.
    var work=0,characters=0,active=[];
    function string(s){
        characters+=s.length;if(characters>LIMIT)throw Error('Full report exceeds character budget');
        for(var i=0;i<s.length;i++){var c=s.charCodeAt(i);
            if(c>=0xd800 && c<=0xdbff){var lo=s.charCodeAt(++i);
                if(!(lo>=0xdc00 && lo<=0xdfff))throw Error('Unpaired report surrogate');}
            else if(c>=0xdc00 && c<=0xdfff)throw Error('Unpaired report surrogate');
        }
    }
    function check(v,depth){
        // A fixed actor can retain ten separately bounded 500k-value states,
        // a diagnostic state and independently bounded native error fields.
        // Aggregate capacity must not be smaller than valid constituent reports.
        if(++work>16000000 || depth>100)throw Error('Full report traversal budget exceeded');
        if(v===null || typeof v==='boolean')return;
        if(typeof v==='string'){string(v);return;}
        if(typeof v==='number'){
            if(!isFinite(v) || (v===0 && 1/v===-Infinity))throw Error('Lossy JSON report number');return;}
        if(!v || typeof v!=='object' || active.indexOf(v)!==-1)throw Error('Non-JSON/cyclic report data');
        if(typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(v).length)
            throw Error('Symbol report evidence');
        var array=Array.isArray(v),proto=Object.getPrototypeOf(v),keys=Object.getOwnPropertyNames(v);
        if(array){
            if(proto!==Array.prototype || v.length>2000000 || keys.length!==v.length+1 || Object.keys(v).length!==v.length)
                throw Error('Non-dense/extra report array data');
            keys=[];for(var index=0;index<v.length;index++){
                if(!Object.prototype.hasOwnProperty.call(v,String(index)))throw Error('Sparse report array');
                keys.push(String(index));}
        }else if(proto!==Object.prototype && proto!==null)throw Error('Non-plain report data');
        active.push(v);
        keys.forEach(function(k){var d=Object.getOwnPropertyDescriptor(v,k);
            if(!d.enumerable || !Object.prototype.hasOwnProperty.call(d,'value'))throw Error('Accessor/hidden report evidence');
            string(k);check(d.value,depth+1);
        });active.pop();
    }
    if(!value || typeof value!=="object" || Array.isArray(value))
        throw Error("Report must be a JSON object");
    check(value,0);var text=JSON.stringify(value);
    var h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    var k=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
    var block=[];
    function rr(x,n){return (x>>>n)|(x<<(32-n));}
    function hashByte(v){
        block.push(v);if(block.length!==64)return;
        var w=[],j,x,y,a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],q=h[7];
        for(j=0;j<16;j++)w[j]=(block[4*j]<<24)|(block[4*j+1]<<16)|(block[4*j+2]<<8)|block[4*j+3];
        for(j=16;j<64;j++){x=w[j-15];y=w[j-2];w[j]=(w[j-16]+(rr(x,7)^rr(x,18)^(x>>>3))+w[j-7]+(rr(y,17)^rr(y,19)^(y>>>10)))>>>0;}
        for(j=0;j<64;j++){
            x=(q+(rr(e,6)^rr(e,11)^rr(e,25))+((e&f)^((~e)&g))+k[j]+w[j])>>>0;
            y=((rr(a,2)^rr(a,13)^rr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
            q=g;g=f;f=e;e=(d+x)>>>0;d=c;c=b;b=a;a=(x+y)>>>0;
        }
        var words=[a,b,c,d,e,f,g,q];for(j=0;j<8;j++)h[j]=(h[j]+words[j])>>>0;block=[];
    }
    function byte(v){
        if(++size>LIMIT)throw Error("Full report exceeds byte budget; never truncate");
        hashByte(v);hex+=("0"+v.toString(16)).slice(-2);
        if(size%CHUNK===0){parts.push(hex);hex="";}
    }
    for(var i=0;i<text.length;i++){
        var v=text.charCodeAt(i);
        if(v>=0xd800 && v<=0xdbff){
            var lo=text.charCodeAt(++i);
            if(!(lo>=0xdc00 && lo<=0xdfff))throw Error("Report has unpaired surrogate; no replacement decoding");
            v=0x10000+((v-0xd800)<<10)+(lo-0xdc00);
            byte(0xf0|(v>>>18));byte(0x80|((v>>>12)&63));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));
        }else if(v>=0xdc00 && v<=0xdfff)throw Error("Report has unpaired surrogate; no replacement decoding");
        else if(v<128)byte(v);
        else if(v<2048){byte(0xc0|(v>>>6));byte(0x80|(v&63));}
        else{byte(0xe0|(v>>>12));byte(0x80|((v>>>6)&63));byte(0x80|(v&63));}
    }
    if(hex)parts.push(hex);
    var bitLength=size*8;hashByte(128);while(block.length!==56)hashByte(0);
    [0,0,0,0,(bitLength>>>24)&255,(bitLength>>>16)&255,(bitLength>>>8)&255,bitLength&255].forEach(hashByte);
    var digest=h.map(function(v){return ("00000000"+v.toString(16)).slice(-8);}).join("");text=null;
    return {
        manifest:function(){return {bytes:size,sha256:digest,chunk_bytes:CHUNK};},
        read:function(offset){
            if(discarded || typeof offset!=="number" || !isFinite(offset) || offset%CHUNK!==0 || offset<0 || offset>=size)
                throw Error("Invalid report chunk offset");
            return {offset:offset,hex:parts[offset/CHUNK],bytes:size,sha256:digest};
        },
        discard:function(){parts=[];discarded=true;}
    };
}
