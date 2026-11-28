import io, re, struct, json, os
from elftools.elf.elffile import ELFFile
data=open('analysis/p600_decrypted.bin','rb').read()
MACH={0x8:'MIPS',0x28:'ARM',0xb7:'AArch64',0x3:'x86',0x2:'SPARC',0x14:'PPC',0x6:'486'}
mods=[]
for m in re.finditer(rb'\x7fELF', data):
    off=m.start()
    if data[off+4] not in (1,2) or data[off+5] not in (1,2): continue
    try:
        # try to parse with a generous window
        sub=io.BytesIO(data[off:])
        e=ELFFile(sub)
        machine=e.header['e_machine']; etype=e.header['e_type']
        if e.header['e_ident']['EI_CLASS']=='ELFCLASS32':
            # size = max of (shoff+shnum*shentsize), (phoff+phnum*phentsize), and max section end
            hdr=e.header
            end=max(hdr['e_shoff']+hdr['e_shnum']*hdr['e_shentsize'],
                    hdr['e_phoff']+hdr['e_phnum']*hdr['e_phentsize'])
            for s in e.iter_sections():
                if s['sh_type']!='SHT_NOBITS': end=max(end, s['sh_offset']+s['sh_size'])
            nsyms=0; fnames=[]
            symtab=e.get_section_by_name('.symtab')
            if symtab:
                syms=list(symtab.iter_symbols()); nsyms=len(syms)
                fnames=[s.name for s in syms if s['st_info']['type']=='STT_FUNC' and s.name][:99999]
            segs=[(seg['p_vaddr'],seg['p_offset'],seg['p_filesz'],seg['p_memsz'],seg['p_flags']) for seg in e.iter_segments() if seg['p_type']=='PT_LOAD']
            secs=[(s.name,s['sh_addr'],s['sh_offset'],s['sh_size'],s['sh_type']) for s in e.iter_sections() if s.name]
            comment=e.get_section_by_name('.comment')
            cval=comment.data()[:200] if comment else b''
            mods.append(dict(off=off,size=int(end),machine=MACH.get(machine,str(machine)),etype=str(etype),
                             entry=e.header['e_entry'],nsec=len(secs),nsym=nsyms,nfunc=len(fnames),
                             segs=segs,secs=secs,comment=cval.decode('latin1'),fnames=fnames))
    except Exception as ex:
        mods.append(dict(off=off,err=str(ex)[:80]))
# filter valid
valid=[m for m in mods if 'size' in m]
print(f"total 7fELF matches: {len(mods)}; valid ELFs: {len(valid)}")
print()
for m in valid:
    print(f"@0x{m['off']:08x} size=0x{m['size']:<8x} {m['machine']:5} {m['etype']:12} entry=0x{m['entry']:08x} sec={m['nsec']} sym={m['nsym']} func={m['nfunc']}  {m['comment'][:50]!r}")
    for nm,va,fo,sz,ty in m['secs']:
        if sz: print(f"      {nm:20} vaddr=0x{va:08x} sz=0x{sz:<7x} {ty}")
# carve each valid ELF
os.makedirs('analysis/modules',exist_ok=True)
for i,m in enumerate(valid):
    nm=f"analysis/modules/mod{i:02d}_0x{m['off']:08x}_{m['machine']}.elf"
    open(nm,'wb').write(data[m['off']:m['off']+m['size']])
json.dump({'valid':[{k:v for k,v in m.items() if k!='fnames'} for m in valid]}, open('analysis/modules/index.json','w'), indent=1, default=int)
# save all function names per module
for i,m in enumerate(valid):
    if m['nfunc']:
        open(f"analysis/modules/mod{i:02d}_funcs.txt",'w').write("\n".join(m['fnames']))
print("\ncarved",len(valid),"ELFs to analysis/modules/")
