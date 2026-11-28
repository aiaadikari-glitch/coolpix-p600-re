# Zboot raw-segment disassembly library for the P600 Inflater RE.
# Code runs at 0x84100000; data/strings reached via uncached mirror 0xc4100000.
# Physical base of the segment = 0x04100000 (mask low 29 bits).
import sys,bisect
from capstone import *
from capstone.mips import *

DATA=open('analysis/p600_decrypted.bin','rb').read()
FOFF=0x205ef8; VBASE=0x84100000; SZ=0x1b5a44
SEG=DATA[FOFF:FOFF+SZ]
PHYS=0x04100000   # (VBASE & 0x1fffffff)

def p2off(p):
    """Map any pointer (0x84.. cached, 0xc4.. uncached, 0x04.. phys) to seg offset or None."""
    off=(p & 0x1fffffff) - PHYS
    return off if 0<=off<SZ else None

def inseg(p): return p2off(p) is not None
def w32(p):
    o=p2off(p); return int.from_bytes(SEG[o:o+4],'little') if o is not None else None

def strat(p):
    o=p2off(p)
    if o is None: return None
    end=SEG.find(b'\x00',o)
    if end<0 or not (0<end-o<160): return None
    s=SEG[o:end]
    if all(9<=c<127 for c in s): return s.decode('latin1')
    return None

MD=Cs(CS_ARCH_MIPS, CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); MD.detail=True

def func_starts():
    out=[]
    for off in range(0,SZ-4,4):
        w=int.from_bytes(SEG[off:off+4],'little')
        if (w>>26)==9 and ((w>>21)&31)==29 and ((w>>16)&31)==29 and (w&0x8000):
            out.append(VBASE+off)
    return out

STARTS=func_starts()
def func_of(va):
    i=bisect.bisect_right(STARTS,va)-1
    return STARTS[i] if i>=0 else None
def func_end(va):
    i=bisect.bisect_right(STARTS,va)
    return STARTS[i] if i<len(STARTS) else VBASE+SZ

def disasm_func(st, cap=0x6000):
    """Yield ins over [st, next_start), resyncing past data words. regs tracked externally if needed."""
    end=min(func_end(st), st+cap)
    va=st
    while va<end:
        code=SEG[va-VBASE:end-VBASE]
        prog=False
        for ins in MD.disasm(code, va):
            prog=True; va=ins.address+ins.size; yield ins
        if not prog:
            va+=4

def regwalk(st, cap=0x6000):
    """disasm_func but yielding (ins, resolved_const_or_None), tracking lui/addiu/ori."""
    regs={}
    for ins in disasm_func(st,cap):
        const=None; m=ins.mnemonic; ops=ins.operands
        if m=='lui' and ops:
            regs[ops[0].reg]=ops[1].imm<<16
        elif m in ('addiu','ori') and len(ops)==3 and ops[1].type==MIPS_OP_REG and ops[2].type==MIPS_OP_IMM and ops[1].reg in regs:
            v=(regs[ops[1].reg]+ops[2].imm)&0xffffffff; regs[ops[0].reg]=v; const=v
        else:
            if ops and ops[0].type==MIPS_OP_REG and m not in ('lui',):
                regs.pop(ops[0].reg,None)
        yield ins, const
