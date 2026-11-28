# Repack: decrypt stock -> apply edits -> re-encrypt. Verifies only intended bytes changed.
import sys, numpy as np, json, hashlib
K=json.load(open('analysis/p600_key.json')); delta=K.get('delta',0)
T1x=np.frombuffer(bytes.fromhex(K['T1_xor_T1_0']),np.uint8)
T2=np.frombuffer(bytes.fromhex(K['T2']),np.uint8); eT3=np.frombuffer(bytes.fromhex(K['effT3']),np.uint8)
STOCK='firmware/stock/extracted/P600Update/firmware/firmware.bin'
enc=open(STOCK,'rb').read(); n=len(enc)
i=np.arange(n,dtype=np.uint64)
ks=(T1x[(i&0xFF).astype(int)]^T2[((i>>8)&0xFF).astype(int)]^eT3[((i>>16)&0xFF).astype(int)]^np.uint8(delta)); ks[:32]=0
ks=ks.astype(np.uint8)
dec=bytearray((np.frombuffer(enc,np.uint8)^ks).tobytes())

edits=[]   # (offset, old_bytes, new_bytes, note)
# (1) version bump: plaintext label "Ver.1.2" -> "Ver.1.3"  (offset 0x17: '2'->'3')
assert dec[0x10:0x18]==b' Ver.1.2', dec[0x10:0x18]
edits.append((0x17, b'2', b'3', 'version label 1.2->1.3'))
# (2) cosmetic payload byte: inside debug source-path string in mod00
s=b'Os/Usb/Usb2_0/Device/Transfer.c'
off=dec.find(s)
assert off>0, 'anchor string not found'
a_off=off+s.index(b'Transfer')+2   # the 'a' in "Transfer"
assert dec[a_off:a_off+1]==b'a', dec[a_off:a_off+1]
edits.append((a_off, b'a', b'o', 'cosmetic: Transfer.c->Tronsfer.c (debug path)'))

for o,old,new,note in edits:
    assert dec[o:o+len(old)]==old, (hex(o),dec[o:o+len(old)],old)
    dec[o:o+len(new)]=new
    print(f"  edit @0x{o:08x}: {old!r}->{new!r}  ({note})")

# re-encrypt
out=(np.frombuffer(bytes(dec),np.uint8)^ks).tobytes()
# verify: differs from stock ONLY at intended offsets
diff=np.nonzero(np.frombuffer(out,np.uint8)^np.frombuffer(enc,np.uint8))[0]
want=set()
for o,old,new,_ in edits:
    for k in range(len(new)): want.add(o+k)
got=set(int(x) for x in diff)
print("changed byte offsets:", [hex(x) for x in sorted(got)])
assert got==want, ("UNEXPECTED DIFF", got^want)
assert len(out)==len(enc), "length changed!"
outp='patches/stage2/firmware/firmware.bin'
open(outp,'wb').write(out)
md5=hashlib.md5(out).hexdigest()
open('patches/stage2/firmware.bin.md5','w').write(md5+"  firmware/firmware.bin\n")
print(f"\nwrote {outp}  ({len(out)} bytes)")
print(f"stage2 md5: {md5}")
print(f"stock  md5: {hashlib.md5(enc).hexdigest()}")
print("bytes differing from stock:", len(got), "(expected 2)")
