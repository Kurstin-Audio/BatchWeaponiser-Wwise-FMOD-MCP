"""Private, fixed-source transport; never a caller-provided JavaScript API.

Studio's terminal has no documented request framing. A large source file must
not be treated as one TCP packet. Stage bounded hex DATA under the already-cleared
bridge name, verify every receipt and the full byte SHA-256, then evaluate once.
This module does not install files, grant permission or open a project session.
The lifecycle must hold its lease/token and supply a fresh clean-identity guard.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import secrets
import time

from batchweaponiser.fmod.fmod_core import BRIDGE_GLOBAL, FmodBusyOrModal

CHUNK_BYTES = 512
MAX_SOURCE_BYTES = 1024 * 1024

# Only one temporary global: the bridge name, after its explicit guarded clear.
# The closure accepts bytes for exactly the pinned digest; it never loads files,
# calls system/window APIs, evaluates a partial source, or changes project data.
BOOTSTRAP_JS = r'''(function(g,e){
"use strict";
var key="__fmodMcpBridge_v1", holder, chunks=[], received=0, ended=false, failed=false;
function norm(p){return String(p).replace(/\\/g,"/").toLowerCase();}
function identity(){var v=studio.version;
 if(norm(studio.project.filePath)!==norm(e.project_file)||String(studio.project.workspace.id)!==e.workspace_id||
 !v||v.productVersion!==e.version_tuple[0]||v.majorVersion!==e.version_tuple[1]||v.minorVersion!==e.version_tuple[2])
 throw new Error("Project/workspace/version changed during source transfer");}
function descriptor(){return Object.getOwnPropertyDescriptor(g,key);}
function owns(){var d=descriptor();return !!d&&Object.prototype.hasOwnProperty.call(d,"value")&&d.value===holder;}
function reply(op,loaded){return {ok:true,protocol:1,nonce:e.nonce,op:op,received:received,sha256:e.sha256,loaded:loaded};}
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
function step(i){var op=i&&i.op;
 try{
  identity();if(!i||i.nonce!==e.nonce||!owns())throw new Error("Transfer ownership/nonce changed");
  if(op==="abort"){
   ended=true;chunks=[];if(!delete g[key]||descriptor())throw new Error("Owned transfer could not be removed");
   var aborted=reply(op,false);aborted.cleared=true;return JSON.stringify(aborted);
  }
  if(ended||failed)throw new Error("Transfer is not a fresh active attempt");
  if(op==="append"){
   if(i.offset!==received||typeof i.hex!=="string"||!/^([0-9a-f]{2})+$/.test(i.hex)||i.hex.length>e.chunk_bytes*2||received+i.hex.length/2>e.bytes)
    throw new Error("Invalid source chunk or offset");
   chunks.push(i.hex);received+=i.hex.length/2;return JSON.stringify(reply(op,false));
  }
  if(op!=="commit"||received!==e.bytes)throw new Error("Source is incomplete or operation is unknown");
  var hex=chunks.join(""),count=hex.length/2,bytes=new Array(count),parts=new Array(count),j,i;
  // Linear hex decode: never concatenate encoded += in this loop.
  for(j=0,i=0;j<hex.length;j+=2,i++){bytes[i]=parseInt(hex.substr(j,2),16);parts[i]="%"+hex.substr(j,2);}
  var encoded=parts.join("");
  if(sha(bytes)!==e.sha256)throw new Error("Complete source SHA-256 mismatch");
  var source=decodeURIComponent(encoded);identity();ended=true;chunks=[];
  if(!delete g[key]||descriptor())throw new Error("Owned transfer could not be released before evaluation");
  (0,eval)(source);
  var final=descriptor(),v=final&&Object.prototype.hasOwnProperty.call(final,"value")&&final.value;
  if(!v||typeof v!=="object")throw new Error("Source did not publish a bridge object");
  function data(n){var prop=Object.getOwnPropertyDescriptor(v,n);return prop&&Object.prototype.hasOwnProperty.call(prop,"value")?prop.value:undefined;}
  if(data("VERSION")!==e.bridge_version||data("API_SCHEMA")!==e.bridge_schema||data("_session")!==null)
   throw new Error("Published bridge identity/session differs");
  if(Object.getOwnPropertyDescriptor(v,"SOURCE_TRANSFER"))
   throw new Error("Published bridge already has source transfer provenance");
  Object.defineProperty(v,"SOURCE_TRANSFER",{value:Object.freeze({protocol:1,sha256:e.sha256,bytes:e.bytes,nonce:e.nonce}),
   writable:false,enumerable:false,configurable:false});
  return JSON.stringify(reply(op,true));
 }catch(err){failed=true;return JSON.stringify({ok:false,protocol:1,nonce:e.nonce,op:op,received:received,sha256:e.sha256,error:String(err)});}
}
try{
 identity();if(descriptor())throw new Error("Bridge name is not absent; refusing source staging");
 holder=Object.freeze({sourceTransfer:true,nonce:e.nonce,step:step});
 Object.defineProperty(g,key,{value:holder,writable:false,enumerable:false,configurable:true});
 return JSON.stringify(reply("begin",false));
}catch(err){return JSON.stringify({ok:false,protocol:1,nonce:e.nonce,op:"begin",received:received,sha256:e.sha256,error:String(err)});}
})(this,/*BINDING*/null)'''

STEP_JS = r'''(function(g,i){var d=Object.getOwnPropertyDescriptor(g,"__fmodMcpBridge_v1");
if(!d||!Object.prototype.hasOwnProperty.call(d,"value")||!d.value)throw new Error("Source transfer is absent");
var h=d.value,t=Object.getOwnPropertyDescriptor(h,"sourceTransfer"),n=Object.getOwnPropertyDescriptor(h,"nonce"),s=Object.getOwnPropertyDescriptor(h,"step");
if(!t||t.value!==true||!n||n.value!==i.nonce||!s||typeof s.value!=="function")throw new Error("Source transfer is not owned; refusing access");
return s.value(i);})(this,/*STEP*/null)'''


def transfer_policy() -> dict:
    return {"protocol": 1, "chunk_bytes": CHUNK_BYTES, "max_source_bytes": MAX_SOURCE_BYTES,
            "bootstrap_sha256": hashlib.sha256(BOOTSTRAP_JS.encode()).hexdigest(),
            "step_sha256": hashlib.sha256(STEP_JS.encode()).hexdigest(),
            "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _same_policy(left, right) -> bool:
    # Python equality considers True == 1 and 512.0 == 512; a reviewed wire
    # policy must preserve the exact JSON types, independently of key ordering.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _wire(fixed_script: str) -> str:
    # A fragment must not become a free-standing assignment from the middle of
    # our loader. ASCII hex escapes are only valid INSIDE the one string literal;
    # no source statement appears in clear text on the wire. This is fail-closed
    # framing, not a promise that TCP will deliver any request atomically.
    return '(0,eval)("' + ''.join('\\x%02x' % b for b in fixed_script.encode('ascii')) + '")'


def transfer_bridge_source(client, source, *, identity: dict, verify_safety, expected_policy: dict) -> dict:
    """Called only by the token-owning lifecycle; returns full non-replayed evidence."""
    report = {"loaded": False, "phase": "arguments", "receipts": [], "cleanup": None,
              "commit_attempted": False, "state_uncertain": False, "error": None,
              "source_sha256": source.sha256, "source_bytes": len(source.raw),
              "policy": transfer_policy(), "nonce": secrets.token_hex(16)}
    started = time.monotonic()
    binding = None
    began = False
    commit_may_have_evaluated = False

    def call(op, script, received, *, kind="apply"):
        value = client.evaluate(_wire(script), kind=kind).json()
        report["receipts"].append({"op": op, "reply": value})
        if (type(value) is not dict or value.get("ok") is not True
                or type(value.get("protocol")) is not int or value["protocol"] != 1
                or value.get("nonce") != report["nonce"] or value.get("op") != op
                or type(value.get("received")) is not int or value["received"] != received
                or value.get("sha256") != source.sha256
                or value.get("loaded") is not (op == "commit")):
            raise ValueError("Source transfer receipt is invalid: " + op)
        return value

    def step(op, **values):
        return STEP_JS.replace("/*STEP*/null", _json({"op": op, "nonce": report["nonce"], **values}))

    try:
        if (type(expected_policy) is not dict or not _same_policy(expected_policy, report["policy"])
                or not callable(verify_safety) or type(identity) is not dict
                or type(identity.get("project_file")) is not str or not identity["project_file"]
                or type(identity.get("workspace_id")) is not str
                or not re.fullmatch(r"\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}", identity["workspace_id"])
                or type(identity.get("version_tuple")) is not list or len(identity["version_tuple"]) != 3
                or any(type(n) is not int or n < 0 for n in identity["version_tuple"])
                or not 0 < len(source.raw) <= MAX_SOURCE_BYTES
                or hashlib.sha256(source.raw).hexdigest() != source.sha256
                or source.raw.decode("utf-8") != source.text):
            raise ValueError("Exact identity, safety callback and complete pinned source are required")
        binding = {"project_file": identity["project_file"], "workspace_id": identity["workspace_id"],
                   "version_tuple": identity["version_tuple"], "nonce": report["nonce"],
                   "bytes": len(source.raw), "sha256": source.sha256, "chunk_bytes": CHUNK_BYTES,
                   "bridge_version": source.version, "bridge_schema": source.api_schema}
        report["phase"] = "before_begin_guard"
        verify_safety()
        report["phase"] = "begin"
        began = True  # An absent receipt does not prove that staging was not published.
        call("begin", BOOTSTRAP_JS.replace("/*BINDING*/null", _json(binding)), 0)
        report["phase"] = "append"
        for offset in range(0, len(source.raw), CHUNK_BYTES):
            chunk = source.raw[offset:offset + CHUNK_BYTES]
            call("append", step("append", offset=offset, hex=chunk.hex()), offset + len(chunk))
        report["phase"] = "before_commit_guard"
        verify_safety()
        if not _same_policy(transfer_policy(), report["policy"]):
            raise ValueError("Source transfer implementation changed before commit")
        report["phase"] = "commit"
        report["commit_attempted"] = True
        try:
            call("commit", step("commit"), len(source.raw), kind="commit")
        except FmodBusyOrModal as exc:
            # A complete commit request was delivered, but no receipt came back.
            # Official eval may still be running or may have published the bridge.
            commit_may_have_evaluated = True
            report["commit_request_delivered"] = True
            raise
        report["loaded"] = True
        report["phase"] = "complete"
    except Exception as exc:
        report["error"] = {"phase": report["phase"], "type": type(exc).__name__, "message": str(exc)}
        report["state_uncertain"] = report["commit_attempted"]
        report["phase"] = "failed"
        # A lost commit reply may mean Studio is still evaluating, or already
        # published the new bridge. Do not replay the transfer. Do not send
        # abort after a delivered commit: abort can race with an in-flight
        # official eval and burns another apply deadline on a stale socket.
        try:
            client.close()
        except Exception:
            pass
        if began and not commit_may_have_evaluated:
            try:
                value = client.evaluate(_wire(step("abort")), kind="apply").json()
                report["cleanup"] = value
                if (type(value) is not dict or value.get("ok") is not True
                        or type(value.get("protocol")) is not int or value["protocol"] != 1
                        or type(value.get("received")) is not int or not 0 <= value["received"] <= len(source.raw)
                        or value.get("nonce") != report["nonce"]
                        or value.get("op") != "abort" or value.get("cleared") is not True
                        or value.get("loaded") is not False or value.get("sha256") != source.sha256):
                    report["state_uncertain"] = True
            except Exception as cleanup_error:
                report["cleanup"] = {"error": {"type": type(cleanup_error).__name__, "message": str(cleanup_error)}}
                report["state_uncertain"] = True
        elif commit_may_have_evaluated:
            report["cleanup"] = {
                "skipped": True,
                "reason": "complete commit was delivered without a receipt; abort is not sent and this transfer is not replayed",
            }
        report["remediation"] = "Reopen the project only after reviewing its unsaved edits; do not replay this transfer or token."
    report["elapsed_ms"] = round((time.monotonic() - started) * 1000, 1)
    return report
