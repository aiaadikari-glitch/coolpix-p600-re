import sys, collections
from math import gcd
data = open(sys.argv[1],'rb').read()
body = data[0x20:]
N = len(body)

# --- Test 1: XOR autocorrelation (Kasiski / index of coincidence) ---
# If a repeating XOR keystream of period P is used, body XOR (body>>P) has
# way more zero bytes than chance (1/256). A true block cipher shows no spike.
import array
def zero_frac(shift):
    a = body[:N-shift]; b = body[shift:]
    z = sum(1 for x,y in zip(a[:400000], b[:400000]) if x==y)  # sample 400k
    return z/400000
print("XOR-autocorrelation zero-fraction (chance=0.0039):")
for P in [16,32,64,128,256,288,512,1024,2048,4096,0x10000, 0x120, 0x240]:
    print(f"  shift {P:>7}: {zero_frac(P):.5f}")

# --- Test 2: distance between repeated identical 16B blocks ---
pos = collections.defaultdict(list)
for o in range(0, N-16, 16):
    pos[body[o:o+16]].append(o)
dists=[]
for v,ps in pos.items():
    if len(ps)>1:
        for i in range(1,len(ps)):
            dists.append(ps[i]-ps[i-1])
print(f"\nrepeated-block pairs: {len(dists)}")
# common divisor structure of distances
from collections import Counter
dc = Counter(dists)
print("most common gap sizes (gap:count):", dc.most_common(8))
g = 0
for d in dists[:20000]: g = gcd(g,d)
print("gcd of first 20000 gaps:", g)
