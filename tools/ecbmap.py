import sys, collections
data = open(sys.argv[1], 'rb').read()
body = data[0x20:]
# Map repeated-16B-block density across the file in 1 MiB windows
win = 1<<20
seen = {}
dup_per_win = collections.Counter()
for o in range(0, len(body)-16, 16):
    b = body[o:o+16]
    if b in seen:
        dup_per_win[o//win]+=1
    else:
        seen[b]=o
print("repeated-block density by 1 MiB window (window : repeats):")
for w in range(0,(len(body)//win)+1):
    c=dup_per_win.get(w,0)
    bar='#'*(c//20)
    print(f"  {w:>2} {c:>5} {bar}")
# Does the most-repeated block correspond to a common delta spacing?
