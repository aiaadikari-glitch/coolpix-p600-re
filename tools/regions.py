import json, math, collections, re
data=open('analysis/p600_decrypted.bin','rb').read()
idx=json.load(open('analysis/modules/index.json'))['valid']
def ent(b):
    if not b: return 0
    c=collections.Counter(b); n=len(b)
    return -sum(v/n*math.log2(v/n) for v in c.values())
# build sorted list of known ELF spans
spans=sorted([(m['off'], m['off']+m['size'], f"mod{i:02d}:{m['etype']}") for i,m in enumerate(idx)])
# walk the file, emit ELF spans and the gaps between
print(f"{'range':40} {'size':>10} {'ent':>5} {'zero%':>6} {'prn%':>6}  note")
pos=0; rows=[]
def classify(b, start):
    z=b.count(0)/len(b)*100
    prn=sum(1 for x in b[:200000] if 32<=x<127)/min(len(b),200000)*100
    e=ent(b[:1<<20])
    magic=b[:4].hex()
    note=''
    if b[:2] in (b'\x78\x01',b'\x78\x9c',b'\x78\xda'): note='zlib!'
    elif b[:4]==b'\x7fELF': note='ELF'
    elif b[:5]==b'\xfd7zXZ': note='xz'
    elif b[:4]==b'\x04\x22\x4d\x18': note='lz4'
    elif z>95: note='zero-pad'
    elif e>7.8: note='packed/compressed'
    elif prn>85: note='text/strings'
    elif e<5: note='low-entropy data/tables'
    return e,z,prn,magic,note
for s,e2,lbl in spans:
    if s>pos:
        g=data[pos:s]
        en,z,prn,mg,note=classify(g,pos)
        print(f"0x{pos:08x}-0x{s:08x}  {len(g):>10} {en:5.2f} {z:6.1f} {prn:6.1f}  GAP magic={mg} {note}")
    seg=data[s:e2]; en,z,prn,mg,note=classify(seg,s)
    print(f"0x{s:08x}-0x{e2:08x}  {len(seg):>10} {en:5.2f} {z:6.1f} {prn:6.1f}  [{lbl}]")
    pos=max(pos,e2)
if pos<len(data):
    g=data[pos:]; en,z,prn,mg,note=classify(g,pos)
    print(f"0x{pos:08x}-0x{len(data):08x}  {len(g):>10} {en:5.2f} {z:6.1f} {prn:6.1f}  TAIL magic={mg} {note}")
