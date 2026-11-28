# Exact P600 XOR cipher: encrypt/decrypt + round-trip identity.
import json, numpy as np
K=json.load(open('analysis/p600_key.json'))
def _t(hexs): return np.frombuffer(bytes.fromhex(hexs),np.uint8)
T1x=_t(K['T1_xor_T1_0']); T2=_t(K['T2']); eT3=_t(K['effT3'])
LABEL=32
def keystream(n, delta):
    i=np.arange(n,dtype=np.uint64)
    ks=(T1x[(i&0xFF).astype(int)]^T2[((i>>8)&0xFF).astype(int)]^eT3[((i>>16)&0xFF).astype(int)]^np.uint8(delta))
    ks[:LABEL]=0   # first 32 bytes are plaintext label (no keystream)
    return ks.astype(np.uint8)
def solve_delta(enc, dec):
    # delta = enc ^ dec ^ (T1x^T2^eT3) over a region past the label; take the mode
    n=min(len(enc),len(dec)); s=LABEL+0x1000; e=s+0x4000
    i=np.arange(s,e,dtype=np.uint64)
    base=(T1x[(i&0xFF).astype(int)]^T2[((i>>8)&0xFF).astype(int)]^eT3[((i>>16)&0xFF).astype(int)])
    d=np.frombuffer(enc[s:e],np.uint8)^np.frombuffer(dec[s:e],np.uint8)^base
    return int(np.bincount(d,minlength=256).argmax())
def xor(buf, delta):
    a=np.frombuffer(buf,np.uint8); return (a^keystream(len(a),delta)).tobytes()

if __name__=='__main__':
    enc=open('firmware/stock/extracted/P600Update/firmware/firmware.bin','rb').read()
    dec_tool=open('analysis/p600_decrypted.bin','rb').read()
    delta=solve_delta(enc, dec_tool); print("solved delta = 0x%02x"%delta)
    # full-length decrypt of the ENTIRE enc (incl. the 32-byte tail the old tool dropped)
    dec_full=xor(enc, delta)
    # 1) does it match the tool's decrypt on the overlapping region?
    L=min(len(dec_full),len(dec_tool))
    same=(dec_full[:L]==dec_tool[:L])
    print(f"matches tool decrypt over 0..0x{L:x}: {same}")
    # 2) ROUND-TRIP: re-encrypt the full decrypt, compare to original enc byte-for-byte
    re_enc=xor(dec_full, delta)
    identical = (re_enc==enc)
    print(f"ROUND-TRIP identical (all {len(enc)} bytes): {identical}")
    if not identical:
        import numpy as _np
        diff=_np.nonzero(_np.frombuffer(re_enc,_np.uint8)^_np.frombuffer(enc,_np.uint8))[0]
        print("  first diffs:", [hex(int(x)) for x in diff[:12]], "count:", len(diff))
    # 3) label preserved?
    print("label[0:8] enc:", enc[:8].hex(), " dec_full:", dec_full[:8].hex())
    # save the delta into the key for the repack tool
    K['delta']=delta; json.dump(K,open('analysis/p600_key.json','w'))
    print("saved delta into p600_key.json")
