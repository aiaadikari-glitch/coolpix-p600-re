#!/usr/bin/env python3
import sys, math, collections
path = sys.argv[1]
bs = int(sys.argv[2]) if len(sys.argv) > 2 else 65536
data = open(path, 'rb').read()
ents = []
for o in range(0, len(data), bs):
    blk = data[o:o + bs]
    n = len(blk)
    c = collections.Counter(blk)
    ents.append((o, -sum(v / n * math.log2(v / n) for v in c.values())))
hist = collections.Counter(round(e, 1) for _, e in ents)
print(f"{len(data):,} bytes, {len(ents)} blocks of {bs:,}")
print("entropy histogram (bits/byte : blocks):", dict(sorted(hist.items())))
low = [(o, e) for o, e in ents if e < 7.5]
print(f"blocks below 7.5: {len(low)}")
for o, e in low[:40]:
    print(f"  {o:#010x}  {e:.3f}")
