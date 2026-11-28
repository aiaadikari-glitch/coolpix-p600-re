import io, json, re, os
from elftools.elf.elffile import ELFFile
data=open('analysis/p600_decrypted.bin','rb').read()
idx=json.load(open('analysis/modules/index.json'))['valid']
import os
os.makedirs('analysis/report',exist_ok=True)
sym_out=open('analysis/report/all_symbols.txt','w')
meta=[]
for i,m in enumerate(idx):
    off=m['off']; e=ELFFile(io.BytesIO(data[off:off+m['size']]))
    rec={'i':i,'off':off,'size':m['size'],'machine':m['machine'],'etype':m['etype'],'entry':m['entry']}
    def secdata(nm):
        s=e.get_section_by_name(nm); return s.data() if s else b''
    # module name & deps from .mod.* ascii lists
    impmods=secdata('.mod.import.modules'); explist=secdata('.mod.export.list')
    rec['import_modules']=[x.decode('latin1') for x in impmods.split(b'\x00') if x]
    rec['exports']=[x.decode('latin1') for x in explist.split(b'\x00') if x][:60]
    rec['n_exports']=len([x for x in explist.split(b'\x00') if x])
    mh=secdata('.mod.header')
    rec['mod_header_hex']=mh[:48].hex() if mh else ''
    # symbols
    syms=[]
    st=e.get_section_by_name('.symtab')
    if st:
        for s in st.iter_symbols():
            if s.name and s['st_info']['type'] in ('STT_FUNC','STT_OBJECT'):
                syms.append((s['st_value'], s['st_size'], s['st_info']['type'][4], s.name))
    rec['n_func']=sum(1 for *_,t,_ in [(0,0,x[2],0) for x in syms] if t=='F')
    # write symbols
    sym_out.write(f"\n===== mod{i:02d} @0x{off:08x} {m['etype']} {m['machine']} entry=0x{m['entry']:08x} =====\n")
    for va,sz,t,nm in sorted(syms):
        sym_out.write(f"{va:08x} {sz:6x} {t} {nm}\n")
    meta.append(rec)
sym_out.close()
json.dump(meta, open('analysis/report/module_meta.json','w'), indent=1)
# print summary
for r in meta:
    print(f"mod{r['i']:02d} @0x{r['off']:08x} {r['etype']:10} funcs~{r['n_func']:4} exports={r.get('n_exports',0):3} imports={r['import_modules']}")
    if r['exports']:
        print("     exports(sample):", ", ".join(r['exports'][:14]))
print("\ntotal symbols written to analysis/report/all_symbols.txt")
