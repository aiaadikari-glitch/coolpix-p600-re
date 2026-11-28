from unicorn import *
from unicorn.mips_const import *
from capstone import *
from capstone.mips import *
import collections, math
data=open('analysis/p600_decrypted.bin','rb').read()
FOFF=0x205ef8; VBASE=0x84100000; SZ=0x1b5a44
seg=data[FOFF:FOFF+SZ]
md=Cs(CS_ARCH_MIPS, CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); md.detail=True
# proper function-start scan across whole segment (4-byte aligned prologues)
starts=[]
for off in range(0, len(seg)-4, 4):
    w=int.from_bytes(seg[off:off+4],'little')
    # addiu $sp,$sp,-N  => opcode 001001, rs=29,rt=29, imm<0
    if (w>>26)==9 and ((w>>21)&31)==29 and ((w>>16)&31)==29 and (w&0x8000):
        starts.append(VBASE+off)
print("function starts found:", len(starts))

SRC=0x30000000; DST=0x31000000; STK=0x32000000; CTX=0x33000000
chunk=data[0x87efd4:0x87efd4+0x20000]   # section3 payload, plenty for 1-2 chunks
def ent(b):
    if not b: return 8
    c=collections.Counter(b); n=len(b); return -sum(v/n*math.log2(v/n) for v in c.values())

def attempt(entry, conv):
    try:
        mu=Uc(UC_ARCH_MIPS, UC_MODE_MIPS32|UC_MODE_LITTLE_ENDIAN)
        base=VBASE & ~0xFFF
        mu.mem_map(base, (len(seg)+0xFFF+0x1000)&~0xFFF)
        mu.mem_write(VBASE, seg)
        for a in (SRC,DST,STK,CTX): mu.mem_map(a, 0x200000)
        mu.mem_write(SRC, chunk)
        mu.reg_write(UC_MIPS_REG_SP, STK+0x100000)
        mu.reg_write(UC_MIPS_REG_RA, 0x0)  # return to 0 -> stops via hook
        if conv=='flat':   # a0=src,a1=dst,a2=srclen,a3=dstlen
            mu.reg_write(UC_MIPS_REG_A0, SRC); mu.reg_write(UC_MIPS_REG_A1, DST)
            mu.reg_write(UC_MIPS_REG_A2, len(chunk)); mu.reg_write(UC_MIPS_REG_A3, 0x80000)
        elif conv=='struct':  # a0=ctx; ctx+0x20=src, ctx+0x24=dst, +8/+0xc=0, +0x18=dstlen
            for off,val in [(8,0),(0xc,0),(0x18,0x80000),(0x20,SRC),(0x24,DST)]:
                mu.mem_write(CTX+off, val.to_bytes(4,'little'))
            mu.reg_write(UC_MIPS_REG_A0, CTX)
        wrote=[]
        def hk_w(uc,acc,addr,size,val,ud):
            if DST<=addr<DST+0x200000: wrote.append(addr)
        mu.hook_add(UC_HOOK_MEM_WRITE, hk_w)
        try:
            mu.emu_start(entry, 0, count=2_000_000)
        except UcError:
            pass
        if wrote:
            out=mu.mem_read(DST, min(max(wrote)-DST+1, 0x80000))
            return len(out), ent(bytes(out[:8000])), bytes(out[:16])
    except Exception as e:
        return ('ERR',str(e)[:40])
    return None

# Try the most bit-heavy candidates first, both conventions
cands=[0x84100a14,0x841001a4,0x84101038,0x84100068,0x841003fc]
# add scan of first 40 function starts
cands += [s for s in starts[:60] if s not in cands]
hits=0
for e in cands[:50]:
    for conv in ('flat','struct'):
        r=attempt(e,conv)
        if r and not (isinstance(r,tuple) and r[0]=='ERR') and r[0]>2000 and r[1]<7.0:
            print(f"*** CANDIDATE 0x{e:08x} conv={conv}: wrote {r[0]} bytes entropy={r[1]:.2f} head={r[2].hex()}")
            hits+=1
print("promising hits:", hits)
