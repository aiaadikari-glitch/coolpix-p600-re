import sys, collections
data = open(sys.argv[1], 'rb').read()
print(f"size {len(data):,} = {len(data)/1024/1024:.3f} MiB")
print(f"size mod 16={len(data)%16}  mod 512={len(data)%512}  mod 1024={len(data)%1024}  mod 2048={len(data)%2048}")
# header plaintext region
print("header:", data[:32])
# Where does high entropy start? scan first 64 bytes of distinctness
# Detect repeated 16-byte blocks (would hint at ECB-mode block cipher)
seen = collections.Counter()
for o in range(0x20, len(data)-16, 16):
    seen[data[o:o+16]] += 1
dups = [(b,c) for b,c in seen.items() if c>1]
print(f"16-byte blocks: {len(seen):,} distinct positions sampled; repeated blocks: {len(dups)}")
top = sorted(dups, key=lambda x:-x[1])[:5]
for b,c in top: print(f"   x{c}: {b.hex()}")
# all-zero or all-FF runs anywhere?
zeros = data.count(b'\x00'*16)
ffs = data.count(b'\xff'*16)
print(f"16-byte all-zero runs: {zeros}   all-FF runs: {ffs}")
# tail
print("tail 32:", data[-32:].hex())
# byte value distribution chi-square-ish: min/max counts
c = collections.Counter(data[0x20:])
n = len(data)-0x20
print(f"byte-count min={min(c.values())} max={max(c.values())} expected~{n//256}")
