import sys, collections, numpy as np
raw = open(sys.argv[1],'rb').read()
HDR=0x20; SEC=256
body = raw[HDR:]
n = len(body)//SEC
sectors = np.frombuffer(body[:n*SEC], np.uint8).reshape(n,SEC)
print(f"body {len(body):,} bytes, {n} sectors of {SEC}")

# ---- Stage 1: recover T1 ^ T1[0] from repeated constant-fill sectors ----
blob = sectors.tobytes()
vals = [blob[i:i+SEC] for i in range(0,len(blob),SEC)]
cnt = collections.Counter(vals)
repeated = [s for s,c in cnt.items() if c>1]
groups = collections.Counter(bytes(b ^ s[0] for b in s) for s in repeated)
if not groups:
    print("NO repeated sectors -> scheme does not match"); sys.exit()
norm, size = groups.most_common(1)[0]
print(f"repeated distinct sectors: {len(repeated)};  dominant T1^T1[0] family size: {size}")
print(f"  (2nd family size: {groups.most_common(2)[-1][1] if len(groups)>1 else 0})")
if size < 64:
    print("dominant family too small -> scheme likely different"); sys.exit()
t1n = np.frombuffer(norm, np.uint8)            # = T1 ^ T1[0]
print("T1^T1[0] first 16:", norm[:16].hex())

# ---- Stage 3/4 (adapted): recover T2[a]^T3[b] from padding sectors ----
# padding sector (constant fill) => sectors[r] ^ t1n is constant across the row
# value = C ^ T2[a] ^ T3[b] ^ T1[0]   (constant per row, any global offset ok)
xored = sectors ^ t1n
const_rows = (xored == xored[:, :1]).all(axis=1)
r = np.nonzero(const_rows)[0]
a = (r & 0xFF); b = (r>>8) & 0xFF
val = xored[r,0]
print(f"padding (constant) sectors: {len(r)};  T3 blocks covered: {len(set(b.tolist()))}/256")
# majority value per (a,b) cell
obs={}
tmp=collections.defaultdict(collections.Counter)
for aa,bb,vv in zip(a.tolist(),b.tolist(),val.tolist()):
    tmp[(aa,bb)][vv]+=1
for k,c in tmp.items(): obs[k]=c.most_common(1)[0][0]
# bipartite propagation, gauge T2[0]=0
by_a=collections.defaultdict(list); by_b=collections.defaultdict(list)
for (aa,bb),v in obs.items(): by_a[aa].append((bb,v)); by_b[bb].append((aa,v))
t2={0:0}; t3={}
for _ in range(128):
    before=(dict(t2),dict(t3))
    for bb,pairs in by_b.items():
        seen=[v^t2[aa] for aa,v in pairs if aa in t2]
        if seen: t3[bb]=collections.Counter(seen).most_common(1)[0][0]
    for aa,pairs in by_a.items():
        seen=[v^t3[bb] for bb,v in pairs if bb in t3]
        if seen: t2[aa]=collections.Counter(seen).most_common(1)[0][0]
    if (t2,t3)==before: break
print(f"solved T2 {len(t2)}/256, T3 {len(t3)}/256")
if len(t2)<256 or len(t3)<256:
    print("incomplete coverage from this single image (need sibling firmwares)"); 
# build keystream tables we have (relative; global constant unresolved)
T2=np.array([t2.get(i,0) for i in range(256)],np.uint8)
T3=np.array([t3.get(i,0) for i in range(256)],np.uint8)
np.savez(sys.argv[2], t1n=t1n, T2=T2, T3=T3,
         have_t2=np.array([i in t2 for i in range(256)]),
         have_t3=np.array([i in t3 for i in range(256)]))
print("saved partial key to", sys.argv[2])
