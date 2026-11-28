import sys, collections, numpy as np, math, re
path=sys.argv[1]; raw=open(path,'rb').read(); SEC=256
n=len(raw)//SEC
sec=np.frombuffer(raw[:n*SEC],np.uint8).reshape(n,SEC).copy()

# stage1 T1^T1[0]
vals=[sec[i].tobytes() for i in range(n)]
rep=[s for s,c in collections.Counter(vals).items() if c>1]
g=collections.Counter(bytes(b^s[0] for b in s) for s in rep)
t1n=np.frombuffer(g.most_common(1)[0][0],np.uint8)

# stage3/4 T2 via padding propagation (gauge T2[0]=0)
x=sec^t1n; cr=(x==x[:, :1]).all(axis=1); r=np.nonzero(cr)[0]
a=(r&0xFF); b=(r>>8)&0xFF; v=x[r,0]
cell=collections.defaultdict(collections.Counter)
for aa,bb,vv in zip(a.tolist(),b.tolist(),v.tolist()): cell[(aa,bb)][vv]+=1
obs={k:c.most_common(1)[0][0] for k,c in cell.items()}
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
T2=np.array([t2.get(i,0) for i in range(256)],np.uint8)

# stage5: frequency-derive effT3[b] = modal of (sec ^ t1n ^ T2[a]) over block b (fills ALL b)
a_all=(np.arange(n)&0xFF); b_all=(np.arange(n)>>8)&0xFF
resid = sec ^ t1n[None,:] ^ T2[a_all][:,None]          # = plain ^ T1[0] ^ T3[b] (if gauge ok)
effT3=np.zeros(256,np.uint8); solved=0
for bb in range(256):
    rows=resid[b_all==bb]
    if rows.size==0: continue
    effT3[bb]=np.bincount(rows.ravel(),minlength=256).argmax(); solved+=1
plain = (resid ^ effT3[b_all][:,None]).reshape(-1)[:len(raw)].copy()
delta=int(np.bincount(plain,minlength=256).argmax()); plain^=delta
out=raw[:32]+plain.tobytes()[32:]
open(sys.argv[2],'wb').write(out)

c=collections.Counter(out[32:]); N=len(out)-32
ent=-sum(v/N*math.log2(v/N) for v in c.values())
print(f"blocks filled: {solved}/256   delta=0x{delta:02x}   entropy={ent:.3f}")
for kw in [b'Nikon',b'COOLPIX',b'P600',b'Milbeaut',b'Zoran',b'Fujitsu',b'Copyright',b'VxWorks',b'ThreadX',b'.elf',b'Version',b'EXPEED']:
    print(f"  {kw.decode():10} {out.count(kw)}")
strs=re.findall(rb'[\x20-\x7e]{6,}',out)
print("printable strings>=6:",len(strs))
# show the most interesting: ones containing letters and spaces (sentences / paths / filenames)
good=[s for s in strs if re.search(rb'[A-Za-z]{4,}',s) and (b' ' in s or b'.' in s or b'/' in s or b'_' in s)]
seen=set()
for s in good:
    t=s[:70].decode('latin1')
    if t not in seen:
        seen.add(t); print("   ",t)
    if len(seen)>=40: break
