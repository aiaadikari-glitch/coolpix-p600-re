import json,sys,bisect
from capstone import *
from capstone.mips import *
from secs import SECTIONS
ALIAS=0x40000000
data=[(base,open(f,'rb').read()) for nm,base,f in SECTIONS]
def getseg(load):
    for base,b in data:
        if base<=load<base+len(b): return base,b
    return None,None
def getbytes(load,n):
    base,b=getseg(load); return None if base is None else b[load-base:load-base+n]
name_by_addr={}
for a,n in json.load(open('analysis/symbols.json')):
    if 0xc4000000<=a<0xc6000000: name_by_addr.setdefault(a-ALIAS,n)
    else: name_by_addr.setdefault(a,n)
addrs=sorted(name_by_addr)
def name_at(a): return name_by_addr.get(a)
def next_sym(a):
    i=bisect.bisect_right(addrs,a); return addrs[i] if i<len(addrs) else a+0x400
def strat(load):
    for cand in (load,load-ALIAS):
        base,b=getseg(cand)
        if base is not None:
            off=cand-base; end=b.find(b'\0',off)
            if 0<end-off<90 and all(32<=c<127 for c in b[off:end]): return b[off:end].decode('latin1')
    return None
md=Cs(CS_ARCH_MIPS,CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); md.detail=True
def disfun(start,maxins=90):
    end=next_sym(start); code=getbytes(start,min(end-start,maxins*4+8))
    if code is None: print("  [no bytes at 0x%08x]"%start); return
    print("\n===== %s @0x%08x  (size 0x%x) ====="%(name_at(start) or 'loc_%08x'%start,start,end-start))
    regs={}; n=0
    for ins in md.disasm(code,start):
        ann=''
        if ins.mnemonic in('jal','bal','j') and ins.operands:
            t=ins.operands[0].imm; nn=name_at(t); ann='  -> %s'%(nn or '0x%x'%t)
        if ins.mnemonic=='lui': regs[ins.operands[0].reg]=ins.operands[1].imm<<16
        elif ins.mnemonic in('addiu','ori') and len(ins.operands)==3 and ins.operands[1].type==CS_OP_REG and ins.operands[1].reg in regs and ins.operands[2].type==CS_OP_IMM:
            v=(regs[ins.operands[1].reg]+ins.operands[2].imm)&0xffffffff
            s=strat(v); gn=name_at(v)
            ann='  ; "%s"'%s if s else ('  ; =%s'%gn if gn else '  ; =0x%x'%v); regs[ins.operands[0].reg]=v
        print("  %08x  %-9s %s%s"%(ins.address,ins.mnemonic,ins.op_str,ann)); n+=1
        if n>=maxins: print("  ...(truncated)"); break
for arg in sys.argv[1:]:
    if arg.startswith('0x'): disfun(int(arg,16))
    else:
        f=[a for a,n in name_by_addr.items() if n==arg]
        print("[%s -> %s]"%(arg,'0x%08x'%f[0] if f else 'NOT FOUND'))
        if f: disfun(f[0])
