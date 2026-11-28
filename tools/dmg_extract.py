#!/usr/bin/env python3
"""Read-only extractor for UDIF .dmg images containing an HFS+ volume.
Usage: dmg_extract.py IMAGE.dmg OUTDIR [--list]
Decompresses the image's blocks (zlib/bzip2/raw/zero), parses HFS+, and copies
every regular file out. Nothing inside the image is executed."""
import sys, os, struct, zlib, bz2, plistlib

def u16(b, o): return struct.unpack_from('>H', b, o)[0]
def u32(b, o): return struct.unpack_from('>I', b, o)[0]
def u64(b, o): return struct.unpack_from('>Q', b, o)[0]

def read_udif(path):
    data = open(path, 'rb').read()
    koly = data[-512:]
    assert koly[:4] == b'koly', 'no koly trailer'
    df_off = u64(koly, 24)
    xml_off, xml_len = u64(koly, 0xD8), u64(koly, 0xE0)
    pl = plistlib.loads(data[xml_off:xml_off + xml_len])
    parts = []
    for ent in pl['resource-fork']['blkx']:
        mish = ent['Data']
        assert mish[:4] == b'mish'
        first_sector = u64(mish, 8); nsect = u64(mish, 16); data_off = u64(mish, 24)
        nchunks = u32(mish, 200)
        out = bytearray(nsect * 512)
        for i in range(nchunks):
            c = 204 + 40 * i
            etype = u32(mish, c); s = u64(mish, c + 8); n = u64(mish, c + 16)
            co = u64(mish, c + 24); cl = u64(mish, c + 32)
            if etype in (0xFFFFFFFF, 0x7FFFFFFE): continue
            src = data[df_off + data_off + co: df_off + data_off + co + cl]
            if etype == 0x80000005: buf = zlib.decompress(src)
            elif etype == 0x80000006: buf = bz2.decompress(src)
            elif etype == 1: buf = src
            elif etype in (0, 2): buf = b'\0' * (n * 512)
            else: raise SystemExit(f'unsupported chunk type {etype:#x}')
            out[s * 512: s * 512 + len(buf)] = buf
        parts.append((ent.get('Name', ''), first_sector, bytes(out)))
    return parts

def fork_extents(rec, off):
    size = u64(rec, off); exts = []
    for k in range(8):
        sb, bc = u32(rec, off + 16 + 8 * k), u32(rec, off + 20 + 8 * k)
        if bc: exts.append((sb, bc))
    return size, exts

def read_fork(vol, bs, size, exts):
    buf = b''.join(vol[sb * bs:(sb + bc) * bs] for sb, bc in exts)
    if len(buf) < size: raise SystemExit('fork needs overflow extents (unsupported)')
    return buf[:size]

def walk_hfs(vol):
    vh = vol[1024:1536]
    assert vh[:2] in (b'H+', b'HX'), 'no HFS+ signature'
    bs = u32(vh, 40)
    csize, cext = fork_extents(vh, 272)
    cat = read_fork(vol, bs, csize, cext)
    node_size = u16(cat, 14 + 18)
    first_leaf = u32(cat, 14 + 10)
    names, files = {}, []
    n = first_leaf
    while n:
        node = cat[n * node_size:(n + 1) * node_size]
        flink, kind, nrec = u32(node, 0), node[8], u16(node, 10)
        assert kind == 0xFF, 'expected leaf node'
        for r in range(nrec):
            ro = u16(node, node_size - 2 * (r + 1))
            klen = u16(node, ro); parent = u32(node, ro + 2)
            nlen = u16(node, ro + 6)
            name = node[ro + 8: ro + 8 + 2 * nlen].decode('utf-16-be')
            d = ro + 2 + klen
            if d % 2: d += 1
            rtype = u16(node, d)
            if rtype == 1:   names[u32(node, d + 8)] = (parent, name, 'dir')
            elif rtype == 2:
                fid = u32(node, d + 8)
                size, ext = fork_extents(node, d + 88)
                names[fid] = (parent, name, 'file'); files.append((fid, size, ext))
        n = flink
    def path(i):
        parts = []
        while i in names and names[i][0] != 1:
            parts.append(names[i][1]); i = names[i][0]
        return '/'.join(reversed(parts))
    return bs, [(path(fid), size, ext) for fid, size, ext in files]

def main():
    img, outdir = sys.argv[1], sys.argv[2]
    list_only = '--list' in sys.argv
    for pname, first, raw in read_udif(img):
        if raw[1024:1026] not in (b'H+', b'HX'): continue
        bs, files = walk_hfs(raw)
        print(f'HFS+ partition "{pname}", block size {bs}, {len(files)} files')
        for p, size, ext in sorted(files):
            print(f'  {size:>12,}  {p}')
            if list_only or p.startswith('.') or '/.' in p: continue
            dst = os.path.join(outdir, p)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'wb') as f: f.write(read_fork(raw, bs, size, ext))

if __name__ == '__main__':
    main()
