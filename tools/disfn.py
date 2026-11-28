import io, sys
from elftools.elf.elffile import ELFFile
from capstone import *
from capstone.mips import *
data=open('analysis/p600_decrypted.bin','rb').read()
MOFF=0x250
e=ELFFile(io.BytesIO(data[MOFF:MOFF+0x15e977]))
# symbol maps
name2sym={}; addr2name={}
st=e.get_section_by_name('.symtab')
for s in st.iter_symbols():
    if s.name and s['st_info']['type'] in ('STT_FUNC','STT_OBJECT'):
        name2sym[s.name]=(s['st_value'], s['st_size'])
        addr2name[s['st_value']]=s.name
secs=[(s['sh_addr'],s['sh_offset'],s['sh_size'],s['sh_type']) for s in e.iter_sections()]
def va2file(va):
    for addr,off,size,ty in secs:
        if ty in ('SHT_PROGBITS',) and addr<=va<addr+size:
            return MOFF+off+(va-addr)
    return None
def strat(va):
    f=va2file(va)
    if f is None: return None
    end=data.find(b'\x00', f)
    if 0<end-f<60 and all(32<=c<127 for c in data[f:end]): return data[f:end].decode('latin1')
    return None
md=Cs(CS_ARCH_MIPS, CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); md.detail=True
def analyze(name, maxins=160):
    if name not in name2sym: print(f"[{name}: not found]"); return
    va,sz=name2sym[name]; f=va2file(va)
    print(f"\n===== {name} @0x{va:08x} size={sz} =====")
    code=data[f:f+min(sz or maxins*4, maxins*4)]
    calls=[]; regs={}
    for ins in md.disasm(code, va):
        tgt=None
        if ins.mnemonic in('jal','bal','j') and ins.operands:
            t=ins.operands[0].imm; tgt=addr2name.get(t, f'0x{t:x}'); calls.append(tgt)
        # track lui/addiu to resolve string/const loads
        if ins.mnemonic=='lui': regs[ins.operands[0].reg]=ins.operands[1].imm<<16
        elif ins.mnemonic in('addiu','ori') and len(ins.operands)==3 and ins.operands[1].type==CS_OP_REG and ins.operands[1].reg in regs and ins.operands[2].type==CS_OP_IMM:
            v=(regs[ins.operands[1].reg]+ins.operands[2].imm)&0xffffffff
            s=strat(v)
            an=f'  ; "{s}"' if s else (f'  ; ={addr2name[v]}' if v in addr2name else f'  ; =0x{v:x}')
            print(f"  {ins.address:08x}  {ins.mnemonic:8} {ins.op_str}{an}"); regs[ins.operands[0].reg]=v; continue
        cm=f'  -> {tgt}' if tgt else ''
        print(f"  {ins.address:08x}  {ins.mnemonic:8} {ins.op_str}{cm}")
    print("  CALLS:", ", ".join(dict.fromkeys(calls)))
for fn in sys.argv[1:]:
    analyze(fn)
