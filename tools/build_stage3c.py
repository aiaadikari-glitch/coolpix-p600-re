#!/usr/bin/env python3
"""Build stage 3c from STOCK: RAW menus + correct CFA tag in the RAW file.

1. RAW file colour layout (fw2 / zcam_section_1, ApsDngCreate):
   the TIFF CFAPattern tag (33422) is built from constants  pattern = {2,1,1,0}  (BGGR),
   but the sensor data is RGGB. Swap which store writes the 2:
     0x8456a020  sb $t6,0($v0) -> sb $zero,0($v0)      (pattern[0] = 0 = Red)
     0x8456a02c  sb $zero,3($v0) -> sb $t6,3($v0)      (pattern[3] = 2 = Blue)
   Only the tag in the .NRW changes; the JPEG pipeline does not read it.
2. Fn popup "Image quality" with all five choices (fw5 data):
   popup page 0x10 (used by GetFirstPageID, the Fn function list and every per-page switch)
   is pointed at the dormant FN_IMAGE_COMPRESSRATIO_RAW structures (Fine / Normal /
   RAW+Fine / RAW+Normal / RAW / Fn menu). Its three missing item icons
   (pu11_02..04.zbm, not on the camera -> the stage-3 crash) are replaced by the built-in
   72x36 live-view bitmaps th01_04 / th01_05 / th01_03 (icon IDs 0x3f0 / 0x3f1 / 0x3ef).
3. Shooting menu "Image quality" item 2 = RAW (NRW) + Fine (same 3 bytes as stage 3b).

Usage (project root):  python3 tools/build_stage3c.py      (needs numpy)
"""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zrecode as zr                                   # noqa: E402
from build_raw_patch import ROOT, STOCK, load_exact_key, keystream, menu_checksum, check  # noqa: E402

OUT_DIR = ROOT / 'patches/stage3c_raw_full'
# compressed sections: name -> (file offset, stored size, expanded size, load VA, reference file)
SECTIONS = {
    'fw2': (0x3C0364, 0x264140, 0x426C00, 0x842B5B00, 'analysis/zcam_decoded/zcam_section_1.bin'),
    'fw3': (0x6244F8, 0x25AA88, 0x458600, 0x846DC780, 'analysis/zcam_decoded/zcam_section_2.bin'),
    'fw4': (0x87EFD4, 0x0B39F0, 0x101500, 0x84B34E00, 'analysis/zcam_decoded/zcam_section_3.bin'),
    'fw5': (0x9378D0, 0x34BA90, 0xBEC580, 0x84C4E680, 'analysis/zcam_decoded/fw5_0x84c4e680.bin'),
}
# (VA, old bytes, new bytes, note)
PATCHES = [
    (0x8456a020, bytes.fromhex('00004ea0'), bytes.fromhex('000040a0'), 'CFAPattern[0]: sb $t6 -> sb $zero (R)'),
    (0x8456a02c, bytes.fromhex('030040a0'), bytes.fromhex('03004ea0'), 'CFAPattern[3]: sb $zero -> sb $t6 (B)'),
    (0x851405e8, bytes.fromhex('342a15c5'), bytes.fromhex('c43015c5'), 'popup page 0x10 Title -> RAW title'),
    (0x851405ec, bytes.fromhex('2c2615c5'), bytes.fromhex('e82a15c5'), 'popup page 0x10 Main  -> RAW main'),
    (0x851405f0, bytes.fromhex('1c2615c5'), bytes.fromhex('d82a15c5'), 'popup page 0x10 Other -> RAW other'),
    (0x85152fc0, bytes.fromhex('5a060000'), bytes.fromhex('f0030000'), 'RAW+Fine icon pu11_03 -> th01_04 (built-in)'),
    (0x85152f60, bytes.fromhex('5b060000'), bytes.fromhex('f1030000'), 'RAW+Normal icon pu11_04 -> th01_05 (built-in)'),
    (0x85152f00, bytes.fromhex('59060000'), bytes.fromhex('ef030000'), 'RAW icon pu11_02 -> th01_03 (built-in)'),
    (0x8525cd18, bytes.fromhex('02'), bytes.fromhex('05'), 'menu Image quality item 2 value Normal -> RAW+Fine'),
    (0x8525cd3c, bytes.fromhex('97'), bytes.fromhex('c2'), 'menu item 2 icon me13_01 -> me18_03'),
    (0x8525cd80, bytes.fromhex('f4'), bytes.fromhex('f6'), 'menu item 2 label Normal -> RAW (NRW) + Fine'),
]


def section_of(va):
    for name, (_, _, exp, base, _) in SECTIONS.items():
        if base <= va < base + exp:
            return name
    sys.exit(f'ABORT: {va:#x} not in a compressed section')


def patch_section(name, dec, edits):
    off, size, exp, base, reff = SECTIONS[name]
    ref = (ROOT / reff).read_bytes()
    sec = bytearray(dec[off:off + size])
    chunks, end = zr.chunk_table(bytes(sec))
    check(end == len(sec) and sum(c['exp'] for c in chunks) == exp, f'{name}: framing, {len(chunks)} chunks')
    want = bytearray(ref)
    for o, v in edits.items():
        want[o] = v
    first = min(i for i, c in enumerate(chunks) if c['out'] <= min(edits) < c['out'] + c['exp'])
    touched = []
    for ci in range(first, len(chunks)):
        c = chunks[ci]
        if c['out'] > max(edits) + 32768:
            break                                   # beyond the LZ window of every edit
        stock_hist = ref[max(0, c['out'] - 32768):c['out']]
        new_hist = bytes(want[max(0, c['out'] - 32768):c['out']])
        target = bytes(want[c['out']:c['out'] + c['exp']])
        out, toks, used = zr.decode_tokens(c, bytes(sec), stock_hist)
        check(out == ref[c['out']:c['out'] + c['exp']], f'{name} chunk {ci}: decodes to reference')
        if zr.decode_tokens(c, bytes(sec), new_hist)[0] == target:
            continue                                # unaffected by the edits
        bits = ''.join(format(b, '08b') for b in sec[c['pay']:c['end']])
        check(zr.encode_tokens(c, bytes(sec), toks) == bits[:used], f'{name} chunk {ci}: stock re-encode bit-identical')
        try:
            new_toks = zr.reencode_to_target(c, bytes(sec), toks, new_hist, target)
        except ValueError as e:
            sys.exit(f'ABORT: {name} chunk {ci}: {e}')
        nb = zr.encode_tokens(c, bytes(sec), new_toks)
        cap = c['stored'] * 8
        n_ed = sum(1 for o in edits if c['out'] <= o < c['out'] + c['exp'])
        check(len(nb) <= cap, f'{name} chunk {ci}: {n_ed} edits + copies fixed ({len(nb)}/{cap} bits, was {used})')
        sec[c['pay']:c['end']] = bytes(int(nb.ljust(cap, '0')[k:k + 8], 2) for k in range(0, cap, 8))
        check(zr.decode_tokens(c, bytes(sec), new_hist)[0] == target, f'{name} chunk {ci}: decodes to target')
        touched.append(ci)
    # whole-section proof: only the intended bytes change, nothing else (also catches copies)
    full, _ = zr.inf.decode_section(bytes(sec), exp)
    diffs = [k for k in range(exp) if full[k] != want[k]]
    check(not diffs, f'{name}: full decode == stock + {len(edits)} edited bytes (chunks {touched})')
    dec[off:off + size] = sec
    return [(off + chunks[ci]['pay'], off + chunks[ci]['end']) for ci in touched]


def main():
    print('[1] decrypt stock')
    enc = STOCK.read_bytes()
    T1, T2, T3 = load_exact_key()
    ks = keystream(len(enc), T1, T2, T3)
    dec = bytearray((np.frombuffer(enc, np.uint8) ^ ks).tobytes())
    s, st, _ = menu_checksum(dec)
    check(s == st, 'stock checksum reproduces')

    print('[2] collect edits')
    per_sec = {}
    for va, old, new, note in PATCHES:
        name = section_of(va)
        off, _, _, base, reff = SECTIONS[name]
        ref = (ROOT / reff).read_bytes()
        o = va - base
        check(ref[o:o + len(old)] == old, f'{va:#x} [{name}] {note}')
        for k, (a, b) in enumerate(zip(old, new)):
            if a != b:
                per_sec.setdefault(name, {})[o + k] = b

    print('[3] re-encode affected chunks')
    ranges = []
    for name, edits in sorted(per_sec.items()):
        ranges += patch_section(name, dec, edits)

    print('[4] label, checksum, encrypt, re-verify')
    dec[0x10:0x18] = b' Ver.1.3'
    s, _, pos = menu_checksum(dec)
    struct.pack_into('<I', dec, pos, s)
    out = (np.frombuffer(bytes(dec), np.uint8) ^ ks).tobytes()
    red = (np.frombuffer(out, np.uint8) ^ ks).tobytes()
    s2, st2, _ = menu_checksum(red)
    check(s2 == st2 and len(out) == len(enc), f'output checksum {s2:#010x}, length unchanged')
    n, hl = struct.unpack_from('<II', red, 0x20)
    check(red[:6] == b'P600\0\0' and n == 1 and hl == 0x50 and red[0x28] == 0, 'header rules pass')
    check(struct.unpack_from('<HH', red, 0x50 + 0x200000 + 0x3c) == (0, 0x55aa), 'burn MD5 flag still 0')
    for name, (off, size, exp, _, reff) in SECTIONS.items():
        if name in per_sec:
            continue
        o2, _ = zr.inf.decode_section(red[off:off + size], exp)
        check(bytes(o2) == (ROOT / reff).read_bytes(), f'{name}: untouched section decodes identical')
    diff = np.nonzero(np.frombuffer(out, np.uint8) != np.frombuffer(enc, np.uint8))[0]
    stray = [int(x) for x in diff if not (any(a <= x < b for a, b in ranges) or x == 0x17 or pos <= x < pos + 4)]
    check(not stray, f'{len(diff)} file bytes differ, all in re-encoded chunks / label / checksum')

    (OUT_DIR / 'firmware').mkdir(parents=True, exist_ok=True)
    fw = OUT_DIR / 'firmware/firmware.bin'
    fw.write_bytes(out)
    md5 = hashlib.md5(out).hexdigest()
    (OUT_DIR / 'firmware.bin.md5').write_text(md5 + '  firmware/firmware.bin\n')
    print(f'\nwrote {fw.relative_to(ROOT)}  md5 {md5}')


if __name__ == '__main__':
    main()
