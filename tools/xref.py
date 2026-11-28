import io, sys
from elftools.elf.elffile import ELFFile
from capstone import *
from capstone.mips import *
data=open('analysis/p600_decrypted.bin','rb').read()
MOFF=0x250
e=ELFFile(io.BytesIO(data[MOFF:MOFF+0x15e977]))
name2va={}; va2name={}
st=e.get_section_by_name('.symtab')
for s in st.iter_symbols():
    if s.name and s['st_info']['type']=='STT_FUNC':
        name2va[s.name]=s['st_value']; va2name[s['st_value']]=s.name
funcs=sorted(va2name)
def owner(va):
    import bisect
    i=bisect.bisect_right(funcs,va)-1
    return va2name[funcs[i]] if i>=0 else '?'
secs=[(x['sh_addr'],x['sh_offset'],x['sh_size'],x['sh_type'],x.name) for x in e.iter_sections()]
def va2file(va):
    for a,o,sz,ty,nm in secs:
        if ty=='SHT_PROGBITS' and a<=va<a+sz: return MOFF+o+(va-a)
    return None
# find the .text section span
text=[(a,sz) for a,o,sz,ty,nm in secs if nm=='.text'][0]
tstart,tsz=text
tfile=va2file(tstart)
md=Cs(CS_ARCH_MIPS, CS_MODE_MIPS32|CS_MODE_LITTLE_ENDIAN); md.detail=True
targets={name2va[n]:n for n in sys.argv[1:] if n in name2va}
print("xref targets:", {hex(k):v for k,v in targets.items()})
for ins in md.disasm(data[tfile:tfile+tsz], tstart):
    if ins.mnemonic in('jal','bal','j') and ins.operands and ins.operands[0].imm in targets:
        print(f"  {ins.address:08x}  in {owner(ins.address):28} -> {targets[ins.operands[0].imm]}")
