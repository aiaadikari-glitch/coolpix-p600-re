import io, sys
from elftools.elf.elffile import ELFFile
from capstone import *
from capstone.mips import *
data=open('analysis/p600_decrypted.bin','rb').read()
MOFF=0x250
e=ELFFile(io.BytesIO(data[MOFF:MOFF+0x15e977]))
va2name={}
for s in e.get_section_by_name('.symtab').iter_symbols():
    if s.name and s['st_info']['type'] in('STT_FUNC','STT_OBJECT'): va2name[s['st_value']]=s.name
secs=[(x['sh_addr'],x['sh_offset'],x['sh_size'],x['sh_type']) for x in e.iter_sections()]
def va2file(va):
    for a,o,sz,ty in secs:
        if ty=='SHT_PROGBITS' and a<=va<a+sz: return MOFF+o+(va-a)
def strat(va):
    f=va2file(va)
    if f is None: return None
    end=data.find(b'\x00', f)
    if 0<end-f<70 and all(32<=c<127 for c in data[f:end]): return data[f:end].decode('latin1')
lo=int(sys.argv[1],16); hi=int(sys.argv[2],16)
md=Cs(CS_ARCH_MIPS, CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); md.detail=True
code=data[va2file(lo):va2file(lo)+(hi-lo)]; regs={}
for ins in md.disasm(code, lo):
    ann=''
    if ins.mnemonic in('jal','bal','j') and ins.operands:
        t=ins.operands[0].imm; ann=f'  -> {va2name.get(t, hex(t))}'
    if ins.mnemonic=='lui': regs[ins.operands[0].reg]=ins.operands[1].imm<<16
    elif ins.mnemonic in('addiu','ori') and len(ins.operands)==3 and ins.operands[1].type==CS_OP_REG and ins.operands[1].reg in regs and ins.operands[2].type==CS_OP_IMM:
        v=(regs[ins.operands[1].reg]+ins.operands[2].imm)&0xffffffff; s=strat(v)
        ann='  ; "%s"'%s if s else ('  ; =%s'%va2name[v] if v in va2name else '  ; =0x%x'%v); regs[ins.operands[0].reg]=v
    print(f"  {ins.address:08x}  {ins.mnemonic:9} {ins.op_str}{ann}")
