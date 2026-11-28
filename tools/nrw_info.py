#!/usr/bin/env python3
"""Show the structure of a P600 .NRW (Zoran TIFF raw) and check what in-camera playback needs.

Playback (stage 3e) draws an NRW through Zoran's ApsDngLoad, which reads the JPEG named by the
0x201/0x202 tags of IFD0 (160x120 thumbnail) and of SubIFD0 (the 4000x3000 preview). Both are
written by the camera itself into every NRW - no separate .JPG file is needed.

Usage:  python3 tools/nrw_info.py FILE.NRW [...]
"""
import struct
import sys

NAMES = {0xfe: 'NewSubfileType', 0x100: 'Width', 0x101: 'Height', 0x102: 'BitsPerSample',
         0x103: 'Compression', 0x106: 'Photometric', 0x10f: 'Make', 0x110: 'Model',
         0x111: 'StripOffsets', 0x112: 'Orientation', 0x117: 'StripByteCounts', 0x131: 'Software',
         0x14a: 'SubIFDs', 0x201: 'JPEGOffset', 0x202: 'JPEGLength', 0x828e: 'CFAPattern',
         0x8769: 'ExifIFD', 0x927c: 'MakerNote'}


def ifd(f, bo, off):
    n = struct.unpack_from(bo + 'H', f, off)[0]
    tags = {}
    for k in range(n):
        t, typ, cnt, val = struct.unpack_from(bo + 'HHII', f, off + 2 + 12 * k)
        if typ == 3 and cnt == 1:
            val &= 0xffff if bo == '<' else 0xffffffff
        tags[t] = (typ, cnt, val)
    return tags, struct.unpack_from(bo + 'I', f, off + 2 + 12 * n)[0]


def jpeg_size(f, off, length):
    """Return (w, h) from the first SOFn marker of the JPEG at f[off:off+length]."""
    j = f[off:off + length]
    if j[:2] != b'\xff\xd8':
        return None
    p = 2
    while p + 9 < len(j):
        if j[p] != 0xff:
            return None
        m = j[p + 1]
        seg = struct.unpack_from('>H', j, p + 2)[0]
        if 0xc0 <= m <= 0xcf and m not in (0xc4, 0xc8, 0xcc):
            h, w = struct.unpack_from('>HH', j, p + 5)
            return w, h
        p += 2 + seg
    return None


def show(path):
    f = open(path, 'rb').read()
    bo = {b'II': '<', b'MM': '>'}.get(f[:2])
    if not bo or struct.unpack_from(bo + 'H', f, 2)[0] != 42:
        print(f'{path}: not a TIFF file')
        return False
    print(f'{path}  ({len(f):,} bytes)')
    t0, nxt = ifd(f, bo, struct.unpack_from(bo + 'I', f, 4)[0])
    ifds = [('IFD0', t0)]
    if 0x14a in t0:
        _, cnt, val = t0[0x14a]
        offs = [val] if cnt == 1 else list(struct.unpack_from(bo + f'{cnt}I', f, val))
        ifds += [(f'SubIFD{k}', ifd(f, bo, o)[0]) for k, o in enumerate(offs)]
    ok = True
    for name, tags in ifds:
        brief = {NAMES.get(t, hex(t)): v[2] for t, v in tags.items() if t in NAMES and t not in (0x10f, 0x110, 0x131)}
        print(f'  {name}: {brief}')
        if 0x201 in tags and 0x202 in tags:
            wh = jpeg_size(f, tags[0x201][2], tags[0x202][2])
            print(f'      embedded JPEG at {tags[0x201][2]:#x}, {tags[0x202][2]:,} B, size {wh}')
            if wh is None:
                ok = False
    previews = [n for n, t in ifds if 0x201 in t and n != 'IFD0']
    print('  => thumbnail (IFD0 JPEG):', 'yes' if 0x201 in t0 else 'MISSING')
    print('  => full preview (SubIFD JPEG):', ', '.join(previews) if previews else 'MISSING')
    return ok and 0x201 in t0 and bool(previews)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    good = all([show(p) for p in sys.argv[1:]])
    sys.exit(0 if good else 1)
