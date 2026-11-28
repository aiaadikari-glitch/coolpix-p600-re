import json, re, bisect
from secs import SECTIONS
ALIAS=0x40000000
secdata=[(nm,base,open(f,'rb').read()) for nm,base,f in SECTIONS]
def getseg(load):
    for nm,base,b in secdata:
        if base<=load<base+len(b): return nm,base,b
    return None,None,None
def strat(v):
    for cand in (v, v-ALIAS):
        nm,base,b=getseg(cand)
        if base is not None:
            off=cand-base; e=b.find(b'\0',off)
            if 4<=e-off<100 and all(32<=c<127 for c in b[off:e]): return b[off:e].decode('latin1')
    return None
name_by_addr={}
for a,n in json.load(open('analysis/symbols.json')):
    key = a-ALIAS if 0xc4000000<=a<0xc6000000 else a
    name_by_addr.setdefault(key,n)
addrs=sorted(k for k in name_by_addr if 0x84000000<=k<0x86000000)
def next_sym(a):
    i=bisect.bisect_right(addrs,a); return addrs[i] if i<len(addrs) else a+0x40
srcpat=re.compile(r'^[\w./]+\.(c|cpp|cc|h)$')
functions=[]
for nm,base,b in secdata:
    n=len(b)
    for fa in [a for a in addrs if base<=a<base+n]:
        fe=min(next_sym(fa), base+n, fa+0x8000)
        callees=set(); refs=set(); strings=set(); hwregs=set(); srcs=set()
        regs={}; off=fa-base; end=fe-base; pc=fa
        while off+4<=end:
            w=b[off]|(b[off+1]<<8)|(b[off+2]<<16)|(b[off+3]<<24); op=w>>26
            if op==3:
                tgt=((pc+4)&0xf0000000)|((w&0x03ffffff)<<2)
                if tgt in name_by_addr: callees.add(name_by_addr[tgt])
            elif op==0x0f: regs[(w>>16)&31]=(w&0xffff)<<16
            elif op in (0x09,0x0d):
                rs=(w>>21)&31; rt=(w>>16)&31; imm=w&0xffff
                if op==0x09 and imm>=0x8000: imm-=0x10000
                if regs.get(rs) is not None:
                    v=(regs[rs]+imm)&0xffffffff; regs[rt]=v
                    if 0xb0000000<=v<0xc0000000: hwregs.add(v&0xffffff00)
                    s=strat(v)
                    if s: (srcs if srcpat.match(s) else strings).add(s[:70])
                    elif v in name_by_addr: refs.add(name_by_addr[v])
                else: regs[rt]=None
            off+=4; pc+=4
        functions.append(dict(addr=fa,name=name_by_addr.get(fa),section=nm,size=fe-fa,
            srcfile=sorted(srcs)[0] if srcs else None, callees=sorted(callees),
            refs=sorted(refs)[:40], strings=sorted(strings)[:25],
            hwregs=['0x%08x'%h for h in sorted(hwregs)]))
bysec={}
for f in functions: bysec.setdefault(f['section'],[]).append(f)
for fl in bysec.values():
    fl.sort(key=lambda f:f['addr']); last=None
    for f in fl:
        if f['srcfile']: last=f['srcfile']
        elif last: f['srcfile']=last+' (inferred)'
json.dump(functions, open('analysis/functions.json','w'))
from collections import Counter
print("functions in DB:",len(functions))
print("by section:",dict(Counter(f['section'] for f in functions)))
