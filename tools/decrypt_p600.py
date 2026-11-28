import sys, collections, numpy as np
path=sys.argv[1]
raw=open(path,'rb').read()
SEC=256
n=len(raw)//SEC
sec=np.frombuffer(raw[:n*SEC],np.uint8).reshape(n,SEC).copy()
print(f"{len(raw):,} bytes, {n} sectors, grid offset 0")

# Stage 1: T1 ^ T1[0]
vals=[sec[i].tobytes() for i in range(n)]
rep=[s for s,c in collections.Counter(vals).items() if c>1]
g=collections.Counter(bytes(b^s[0] for b in s) for s in rep)
norm,size=g.most_common(1)[0]
t1n=np.frombuffer(norm,np.uint8)
print(f"stage1: T1^T1[0] family={size}")

# Stage 3: padding observations -> majority T2[a]^T3[b] (relative)
x=sec^t1n
constrow=(x==x[:, :1]).all(axis=1)
r=np.nonzero(constrow)[0]
a=(r&0xFF); b=(r>>8)&0xFF; v=x[r,0]
print(f"padding sectors={len(r)}  T3 blocks covered={len(set(b.tolist()))}/256")
cell=collections.defaultdict(collections.Counter)
for aa,bb,vv in zip(a.tolist(),b.tolist(),v.tolist()): cell[(aa,bb)][vv]+=1
obs={k:c.most_common(1)[0][0] for k,c in cell.items()}

# Stage 4: bipartite propagation, gauge T2[0]=0
by_a=collections.defaultdict(list); by_b=collections.defaultdict(list)
for (aa,bb),val in obs.items(): by_a[aa].append((bb,val)); by_b[bb].append((aa,val))
t2={0:0}; t3={}
for _ in range(200):
    before=(dict(t2),dict(t3))
    for bb,ps in by_b.items():
        s=[val^t2[aa] for aa,val in ps if aa in t2]
        if s: t3[bb]=collections.Counter(s).most_common(1)[0][0]
    for aa,ps in by_a.items():
        s=[val^t3[bb] for bb,val in ps if bb in t3]
        if s: t2[aa]=collections.Counter(s).most_common(1)[0][0]
    if (t2,t3)==before: break
print(f"stage4: T2={len(t2)}/256  T3={len(t3)}/256")
if len(t2)<256 or len(t3)<256:
    print("  -> incomplete; missing T2:",sorted(set(range(256))-set(t2))[:10],"T3:",sorted(set(range(256))-set(t3))[:10])

T2=np.array([t2.get(i,0) for i in range(256)],np.uint8)
T3=np.array([t3.get(i,0) for i in range(256)],np.uint8)

# Build keystream per sector and decrypt (keystream correct up to global byte delta)
rr=np.arange(n)
ks = t1n[None,:] ^ T2[rr&0xFF][:,None] ^ T3[(rr>>8)&0xFF][:,None]   # shape n,256
plain = (sec ^ ks).reshape(-1)[:len(raw)].copy()
# resolve global delta = modal byte (true plaintext dominated by 0x00)
delta=int(np.bincount(plain,minlength=256).argmax())
plain ^= delta
out=plain.tobytes()
# keep the 32-byte plaintext label as-is from original
out=raw[:32]+out[32:]
open(sys.argv[2],'wb').write(out)
# scoring
import math
c=collections.Counter(out[32:]); N=len(out)-32
ent=-sum(v/N*math.log2(v/N) for v in c.values())
print(f"delta=0x{delta:02x}  decrypted entropy={ent:.3f} (was ~8.0)")
for kw in [b'Nikon',b'COOLPIX',b'P600',b'Milbeaut',b'Fujitsu',b'Copyright',b'VxWorks',b'ARM',b'firmware',b'.text',b'Version']:
    print(f"  {kw.decode():10} count={out.count(kw)}")
# sample printable strings
import re
strs=re.findall(rb'[\x20-\x7e]{6,}',out)
print("printable strings >=6:",len(strs))
for s in strs[:25]: print("   ",s[:60].decode('latin1'))
