import sys, collections, numpy as np
def t1norm(path, hdr):
    raw=open(path,'rb').read(); body=raw[hdr:]; n=len(body)//256
    sec=np.frombuffer(body[:n*256],np.uint8).reshape(n,256)
    vals=[sec[i].tobytes() for i in range(n)]
    rep=[s for s,c in collections.Counter(vals).items() if c>1]
    if not rep: return None,0,0,len(rep)
    g=collections.Counter(bytes(b^s[0] for b in s) for s in rep)
    norm,size=g.most_common(1)[0]
    second=g.most_common(2)[-1][1] if len(g)>1 else 0
    # count padding sectors consistent with this norm
    t1n=np.frombuffer(norm,np.uint8); x=sec^t1n
    pad=int((x==x[:,:1]).all(axis=1).sum())
    return norm,size,second,pad
for name,path in [("P600","firmware/stock/extracted/P600Update/firmware/firmware.bin"),
                  ("P610","firmware/stock/extracted_F-P610-V13M/P610Update/firmware/firmware.bin")]:
    for hdr in (0x20,0x00):
        norm,size,second,pad=t1norm(path,hdr)
        h=norm[:16].hex() if norm else "none"
        print(f"{name} hdr=0x{hdr:02x}: family={size} 2nd={second} pad_sectors={pad} T1^T1[0][:16]={h}")
