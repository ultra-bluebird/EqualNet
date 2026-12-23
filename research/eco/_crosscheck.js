
const fs=require('fs'),crypto=require('crypto');
const V=JSON.parse(fs.readFileSync('vectors/evidence_bundle_vectors.json','utf8'));
const sha=(...p)=>{const h=crypto.createHash('sha256');p.forEach(x=>h.update(x));return h.digest();};
const u64=n=>{const b=Buffer.alloc(8);b.writeBigUInt64BE(BigInt(n));return b;};
const u32=n=>{const b=Buffer.alloc(4);b.writeUInt32BE(n);return b;};
const fld=b=>Buffer.concat([u64(b.length),b]);
function val(f){switch(f.type){case'null':return Buffer.from([0]);case'bool':return Buffer.from([1,f.value?1:0]);
 case'int':{const b=Buffer.alloc(8);b.writeBigInt64BE(BigInt(f.value));return Buffer.concat([Buffer.from([2]),b]);}
 case'str':return Buffer.concat([Buffer.from([3]),Buffer.from(f.value,'utf8')]);
 case'bytes':return Buffer.concat([Buffer.from([4]),Buffer.from(f.value,'hex')]);}}
function rec(r){const fs_=r.fields.map(f=>({n:Buffer.from(f.name,'utf8'),f}));
 if(new Set(fs_.map(x=>x.n.toString('hex'))).size!==fs_.length) throw new Error('dup');
 fs_.sort((a,b)=>Buffer.compare(a.n,b.n));
 return Buffer.concat([u32(fs_.length),...fs_.flatMap(x=>[fld(x.n),fld(val(x.f))])]);}
const leaf=b=>sha(Buffer.from([0]),b), node=(l,r)=>sha(Buffer.from([1]),l,r);
function split(n){let k=1;while(k*2<n)k*=2;return k;}
function root(h){const n=h.length;if(n===0)return sha(Buffer.alloc(0));if(n===1)return h[0];const k=split(n);return node(root(h.slice(0,k)),root(h.slice(k)));}
function commit(id,h){return sha(Buffer.from([2]),Buffer.from([0,2]),fld(Buffer.from(id,'utf8')),u64(h.length),root(h));}
let ok=0,bad=0;const chk=(c,m)=>{if(c)ok++;else{bad++;console.log('FAIL',m);}};
for(const v of V.vectors){const e=v.records.map(rec);chk(e.map(x=>x.toString('hex')).join()===v.encodings.join(),v.id+' enc');
 const l=e.map(leaf);chk(l.map(x=>x.toString('hex')).join()===v.leaves.join(),v.id+' leaves');chk(root(l).toString('hex')===v.root,v.id+' root');chk(commit(v.bundle_id,l).toString('hex')===v.commitment,v.id+' commit');}
for(const a of V.ambiguity){chk(rec(a.a).toString('hex')===a.encoding_a&&rec(a.b).toString('hex')===a.encoding_b,a.id+' enc');chk(a.encoding_a!==a.encoding_b,a.id+' differ');}
for(const t of V.tamper){const l=t.records.map(rec).map(leaf);const id=t.id==='change_bundle_id_only'?'bundle-other-id':'bundle-V3_three_mixed';chk(root(l).toString('hex')===t.root&&commit(id,l).toString('hex')===t.commitment,t.id);}
function verify(leafh,index,size,path,rt){if(index<0||index>=size)return false;let fn=index,sn=size-1,r=leafh;
 for(const p of path){if(sn===0)return false;if((fn&1)||fn===sn){r=node(p,r);if(!(fn&1)){while(!(fn&1)&&fn!==0){fn>>=1;sn>>=1;}}}else r=node(r,p);fn>>=1;sn>>=1;}
 return sn===0&&r.equals(rt);}
for(const i of V.inclusion){const res=verify(Buffer.from(i.leaf,'hex'),i.index,i.size,i.path.map(x=>Buffer.from(x,'hex')),Buffer.from(i.root,'hex'));chk(res===i.valid,'inclusion '+i.index+' '+(i.reason||'ok'));}
console.log('checks passed',ok,'failed',bad);
