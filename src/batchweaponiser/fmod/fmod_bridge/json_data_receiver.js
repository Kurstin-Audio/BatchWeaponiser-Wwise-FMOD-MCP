/* Fixed DATA receiver. Does not dispatch, evaluate code, or touch Studio objects.
 * The owning lifecycle must bind identity, hold its lease, and forbid retries.
 * ASCII JSON from ensure_ascii=True avoids implicit UTF-8 replacement decoding.
 */
function createJsonDataReceiver(manifest) {
    var received=0, parts=[], ended=false;
    function exact(obj, keys) {
        if(!obj || typeof obj!=="object" || Array.isArray(obj) ||
           Object.keys(obj).sort().join("|")!==keys.slice().sort().join("|"))
            throw new Error("Unexpected JSON transfer fields");
    }
    exact(manifest,["nonce","bytes","sha256"]);
    if(typeof manifest.nonce!=="string" || !/^[0-9a-f]{64}$/.test(manifest.nonce) ||
       typeof manifest.sha256!=="string" || !/^[0-9a-f]{64}$/.test(manifest.sha256) ||
       typeof manifest.bytes!=="number" || manifest.bytes%1!==0 ||
       manifest.bytes<2 || manifest.bytes>4*1024*1024)
        throw new Error("Invalid JSON transfer manifest");
    var nonce=manifest.nonce, size=manifest.bytes, digest=manifest.sha256;
function rr(x,n){return (x>>>n)|(x<<(32-n));}
function sha(bytes){
 var h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
 var k=[],p=2,d,prime,j,t,w=[],a,b,c,f,q,r,s,u,x,y,len=bytes.length;
 while(k.length<64){prime=true;for(d=2;d*d<=p;d++){if(p%d===0){prime=false;break;}}
 if(prime)k.push((Math.pow(p,1/3)%1*4294967296)>>>0);p++;}
 bytes=bytes.slice(0);bytes.push(128);while(bytes.length%64!==56)bytes.push(0);
 bytes.push(0,0,0,0,(len>>>21)&255,(len>>>13)&255,(len>>>5)&255,(len<<3)&255);
 for(t=0;t<bytes.length;t+=64){
  for(j=0;j<16;j++)w[j]=(bytes[t+j*4]<<24)|(bytes[t+j*4+1]<<16)|(bytes[t+j*4+2]<<8)|bytes[t+j*4+3];
  for(j=16;j<64;j++){x=w[j-15];y=w[j-2];w[j]=(w[j-16]+(rr(x,7)^rr(x,18)^(x>>>3))+w[j-7]+(rr(y,17)^rr(y,19)^(y>>>10)))>>>0;}
  a=h[0];b=h[1];c=h[2];f=h[3];q=h[4];r=h[5];s=h[6];u=h[7];
  for(j=0;j<64;j++){x=(u+(rr(q,6)^rr(q,11)^rr(q,25))+((q&r)^((~q)&s))+k[j]+w[j])>>>0;
   y=((rr(a,2)^rr(a,13)^rr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
   u=s;s=r;r=q;q=(f+x)>>>0;f=c;c=b;b=a;a=(x+y)>>>0;}
  w=[a,b,c,f,q,r,s,u];for(j=0;j<8;j++)h[j]=(h[j]+w[j])>>>0;w=[];
 }
 var out="";for(j=0;j<8;j++)out+=("00000000"+h[j].toString(16)).slice(-8);return out;
}

    function receipt() {return {nonce:nonce,received:received,sha256:digest};}
    return {
        append:function(input) {
            try {
                if(ended)throw new Error("JSON transfer is terminal");
                exact(input,["nonce","offset","hex"]);
                if(input.nonce!==nonce || input.offset!==received ||
                   typeof input.hex!=="string" || !/^([0-9a-f]{2})+$/.test(input.hex) ||
                   input.hex.length>1024 || received+input.hex.length/2>size)
                    throw new Error("Invalid JSON chunk or offset");
                parts.push(input.hex); received+=input.hex.length/2;
                return receipt();
            } catch(error) {ended=true;parts=[];throw error;}
        },
        commit:function(input) {
            try {
                if(ended)throw new Error("JSON transfer is terminal");
                ended=true;
                exact(input,["nonce"]);
                if(input.nonce!==nonce || received!==size)
                    throw new Error("Incomplete JSON transfer or wrong nonce");
                var hex=parts.join(""), bytes=[], text="", i, b;
                parts=[];
                for(i=0;i<hex.length;i+=2) {
                    b=parseInt(hex.substr(i,2),16);bytes.push(b);
                    if(b>127)throw new Error("Expected ASCII-escaped JSON");
                    text+=String.fromCharCode(b);
                }
                if(sha(bytes)!==digest)throw new Error("JSON SHA-256 mismatch");
                var value=JSON.parse(text);
                if(!value || typeof value!=="object" || Array.isArray(value))
                    throw new Error("Expected JSON object");
                return value;
            } catch(error) {ended=true;parts=[];throw error;}
        },
        abort:function() {ended=true;parts=[];return receipt();}
    };
}
