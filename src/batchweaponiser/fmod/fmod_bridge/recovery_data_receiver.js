/* Private recovery DATA input, not embedded/exported by Bridge. Complete original
 * causal receipts may exceed the generic 4 MiB receiver. This separate bounded
 * 64 MiB transport hashes incrementally, retaining ASCII text chunks, not an
 * aggregate hex string/byte array. It grants no Token, lease or SDK authority.
 * Identity and whole original plan binding remain the fixed owning host's job.
 */
function createRecoveryJsonDataReceiver(suppliedManifest) {
    var LIMIT=64*1024*1024, received=0, parts=[], ended=false;
    function fail(message){throw Error(message);}
    function exact(value,keys){
        if(!value || typeof value!=='object' || Array.isArray(value) ||
                (Object.getPrototypeOf(value)!==Object.prototype && Object.getPrototypeOf(value)!==null) ||
                (typeof Object.getOwnPropertySymbols==='function' && Object.getOwnPropertySymbols(value).length) ||
                Object.getOwnPropertyNames(value).sort().join('|')!==keys.slice().sort().join('|'))
            fail('Unexpected recovery DATA fields');
        keys.forEach(function(key){var descriptor=Object.getOwnPropertyDescriptor(value,key);
            if(!descriptor || !descriptor.enumerable || !Object.prototype.hasOwnProperty.call(descriptor,'value'))
                fail('Recovery DATA must not invoke accessors');});
    }
    exact(suppliedManifest,['nonce','bytes','sha256']);
    var nonce=suppliedManifest.nonce,size=suppliedManifest.bytes,digest=suppliedManifest.sha256;
    if(typeof nonce!=='string' || !/^[0-9a-f]{64}$/.test(nonce) ||
            typeof digest!=='string' || !/^[0-9a-f]{64}$/.test(digest) ||
            typeof size!=='number' || !isFinite(size) || size%1!==0 || size<2 || size>LIMIT)
        fail('Invalid complete recovery DATA manifest');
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
    function hashByte(value){
        block.push(value);if(block.length!==64)return;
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
    function receipt(){return {nonce:nonce,received:received,sha256:digest};}
    function clear(){parts=[];block=[];h=[];k=[];}
    return {
        append:function(input){
            try{
                if(ended)fail('Recovery DATA is terminal');
                exact(input,['nonce','offset','hex']);
                if(input.nonce!==nonce || input.offset!==received || typeof input.hex!=='string' ||
                        !input.hex.length || input.hex.length>1024 || input.hex.length%2!==0 ||
                        !/^[0-9a-f]+$/.test(input.hex) || received+input.hex.length/2>size)
                    fail('Invalid recovery DATA chunk/offset');
                // Validate the entire small chunk before touching digest/state.
                var bytes=[],text='',i,value;
                for(i=0;i<input.hex.length;i+=2){value=parseInt(input.hex.substr(i,2),16);
                    if(value>127)fail('Recovery DATA requires ASCII-escaped JSON');
                    bytes.push(value);text+=String.fromCharCode(value);}
                bytes.forEach(hashByte);parts.push(text);received+=bytes.length;
                return receipt();
            }catch(error){ended=true;clear();throw error;}
        },
        commit:function(input){
            try{
                if(ended)fail('Recovery DATA is terminal');ended=true;
                exact(input,['nonce']);
                if(input.nonce!==nonce || received!==size)fail('Incomplete recovery DATA or wrong nonce');
                var bitLength=received*8;hashByte(128);while(block.length!==56)hashByte(0);
                [0,0,0,0,(bitLength>>>24)&255,(bitLength>>>16)&255,(bitLength>>>8)&255,bitLength&255].forEach(hashByte);
                var actual=h.map(function(value){return ('00000000'+value.toString(16)).slice(-8);}).join('');
                if(actual!==digest)fail('Complete recovery DATA SHA-256 mismatch');
                var text=parts.join('');clear();var value=JSON.parse(text);text=null;
                if(!value || typeof value!=='object' || Array.isArray(value))fail('Recovery DATA requires a JSON object');
                return value;
            }catch(error){ended=true;clear();throw error;}
        },
        abort:function(){ended=true;clear();return receipt();}
    };
}
