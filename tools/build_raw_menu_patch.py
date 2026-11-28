#!/usr/bin/env python3
"""Build stage 3b: RAW (NRW) + Fine as the 2nd entry of the shooting menu's "Image quality".

Why not stage 3 (Fn popup page 0x0f)? It crashed on the camera: that popup's item icons
icon\\popup\\pu11_02..04.zbm are not in the P600 resource volume, and
fUIParts_DrawResourceFile_BMP draws the result of fRSC_SetCacheIcon without a NULL check.
Stage 3b starts again from STOCK (Fn popup untouched) and edits three data bytes of the
main-menu item "Normal" (gUI_MenuProperty_IMAGE_COMPRESSRATIO_Main_Item_1):
  * value  0xc32 = 2 (Normal) -> 5 (RAW+Fine)  fTHR_RECMENU_ExecuteAction sets (LID,value)
                                                from this HighlightCondition record
  * icon   0x197 me13_01.zbm -> 0x1c2 me18_03.zbm   (file present in RESOURCE_A icon\\menu\\rec)
  * label  0x2f4 "Normal"    -> 0x2f6 "RAW (NRW) + Fine" (record 0x2f6 in all 36 *.BST)
Every other screen that shows quality 5 was checked: live view / playback use the built-in
bitmaps g_RSC_th01_04 etc., the menu status icon is me18_03 (present), the image-mode list
draws nothing on no match, the Fn guide bounds-checks values < 8.

The three bytes live in fw5 chunk 240. Two are literals (code swap); the value byte is inside
a 15-byte match, which is split into match + literal + match using the chunk's own codes.
Usage (project root):  python3 tools/build_raw_menu_patch.py      (needs numpy)
"""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zrecode as zr                                   # noqa: E402
from build_raw_patch import (ROOT, STOCK, FW5_REF, FW5_FILE_OFF, FW5_COMP, FW5_EXP, FW5_VA,  # noqa: E402
                             load_exact_key, keystream, menu_checksum, check)

OUT_DIR = ROOT / 'patches/stage3b_raw_menu'
# (VA, expected context word VA, expected context word, old byte, new byte, note)
PATCHES = [
    (0x8525cd18, 0x8525cd14, 0x00000c32, 0x02, 0x05, 'Image quality item 2 value: Normal(2) -> RAW+Fine(5)'),
    (0x8525cd3c, 0x8525cd3c, 0x00000197, 0x97, 0xc2, 'item 2 icon: 0x197 me13_01 -> 0x1c2 me18_03'),
    (0x8525cd80, 0x8525cd80, 0x000002f4, 0xf4, 0xf6, 'item 2 label: 0x2f4 Normal -> 0x2f6 RAW (NRW) + Fine'),
]
FN_PATCH_OFF = 0x84fdaf74 - FW5_VA       # stage-3 byte; must stay stock (0x10)


def main():
    print('[1] decrypt stock with the camera scramble table')
    enc = STOCK.read_bytes()
    T1, T2, T3 = load_exact_key()
    ks = keystream(len(enc), T1, T2, T3)
    dec = bytearray((np.frombuffer(enc, np.uint8) ^ ks).tobytes())
    s, stored, _ = menu_checksum(dec)
    check(s == stored, f'stock menu checksum reproduces ({s:#010x})')

    print('[2] locate patch bytes in compressed fw5')
    ref = FW5_REF.read_bytes()
    check(ref[FN_PATCH_OFF] == 0x10, 'Fn popup selector byte is stock (0x10, no stage-3 change)')
    edits = {}
    for va, cva, cword, old, new, note in PATCHES:
        off = va - FW5_VA
        check(struct.unpack_from('<I', ref, cva - FW5_VA)[0] == cword and ref[off] == old,
              f'{va:#x} holds {old:#04x} ({note})')
        edits[off] = new
    sec = bytes(dec[FW5_FILE_OFF:FW5_FILE_OFF + FW5_COMP])
    chunks, end = zr.chunk_table(sec)
    check(end == len(sec) and sum(c['exp'] for c in chunks) == FW5_EXP, f'fw5 framing: {len(chunks)} chunks')
    cis = {next(i for i, c in enumerate(chunks) if c['out'] <= o < c['out'] + c['exp']) for o in edits}
    check(len(cis) == 1, f'all edits in one chunk ({sorted(cis)})')
    ci = cis.pop()
    c = chunks[ci]

    print(f'[3] re-encode chunk {ci}')
    hist = ref[max(0, c['out'] - 32768):c['out']]
    out, toks, used = zr.decode_tokens(c, sec, hist)
    check(out == ref[c['out']:c['out'] + c['exp']], 'chunk decodes to the reference bytes')
    orig_bits = ''.join(format(b, '08b') for b in sec[c['pay']:c['end']])
    check(zr.encode_tokens(c, sec, toks) == orig_bits[:used], 're-encoding the stock tokens is bit-identical')
    # nothing later may copy an edited byte
    later = bytearray(ref[:c['out'] + c['exp']])
    j, copies = ci + 1, []
    while j < len(chunks) and chunks[j]['out'] <= max(edits) + 32768:
        oj, tj, _ = zr.decode_tokens(chunks[j], sec, bytes(later[-32768:]))
        later.extend(oj)
        copies += [t for t in tj if t[0] == 'match' and any(t[1] - t[3] + (k % t[3]) in edits for k in range(t[2]))]
        j += 1
    copies += [t for t in toks if t[0] == 'match' and not any(t[1] <= o < t[1] + t[2] for o in edits)
               and any(t[1] - t[3] + (k % t[3]) in edits for k in range(t[2]))]
    check(not copies, 'no back-reference copies an edited byte')
    coder = zr.Coder(c, sec)
    check(all(coder.can_lit(v) for v in edits.values()), 'chunk has literal codes for every new byte')
    marked, min_len = zr.split_for_edits(c, sec, toks, edits)
    new_toks = zr.materialize(marked, hist + out, len(hist), c, edits, coder, min_len)
    new_bits = zr.encode_tokens(c, sec, new_toks)
    cap = c['stored'] * 8
    check(len(new_bits) <= cap, f'fits: {len(new_bits)} bits of {cap} (was {used})')
    new_payload = bytes(int(new_bits.ljust(cap, '0')[k:k + 8], 2) for k in range(0, cap, 8))
    sec2 = bytearray(sec)
    sec2[c['pay']:c['end']] = new_payload
    sec2 = bytes(sec2)
    want = bytearray(ref)
    for o, v in edits.items():
        want[o] = v
    h = bytearray(ref[:c['out']])
    for k in range(ci, min(len(chunks), ci + 4)):
        o2, _, _ = zr.decode_tokens(chunks[k], sec2, bytes(h[-32768:]))
        check(o2 == bytes(want[chunks[k]['out']:chunks[k]['out'] + chunks[k]['exp']]),
              f'patched chunk {k} decodes to expected bytes')
        h.extend(o2)

    print('[4] write back, label, checksum, re-encrypt')
    dec[FW5_FILE_OFF:FW5_FILE_OFF + FW5_COMP] = sec2
    dec[0x10:0x18] = b' Ver.1.3'
    s, _, pos = menu_checksum(dec)
    struct.pack_into('<I', dec, pos, s)
    out_file = (np.frombuffer(bytes(dec), np.uint8) ^ ks).tobytes()
    check(len(out_file) == len(enc), 'file length unchanged')

    print('[5] independent re-check of the output')
    red = (np.frombuffer(out_file, np.uint8) ^ ks).tobytes()
    s3, st3, _ = menu_checksum(red)
    check(s3 == st3, f'output passes fFRM_FirmwareCheckSum ({s3:#010x})')
    n, hl = struct.unpack_from('<II', red, 0x20)
    check(red[:6] == b'P600\0\0' and n == 1 and hl == 0x50 and red[0x28] == 0, 'header rules pass')
    check(struct.unpack_from('<HH', red, 0x50 + 0x200000 + 0x3c) == (0, 0x55aa), 'burn MD5 flag still 0')
    full, nch = zr.inf.decode_section(red[FW5_FILE_OFF:FW5_FILE_OFF + FW5_COMP], FW5_EXP)
    diffs = [k for k in range(len(ref)) if full[k] != ref[k]]
    check(sorted(diffs) == sorted(edits) and all(full[o] == v for o, v in edits.items()),
          f'full fw5 decode ({nch} chunks) differs from stock only at the {len(edits)} edited bytes')
    for i, (st, sz, ex, _) in enumerate(zr.inf.SECTIONS, 1):
        o3, _ = zr.inf.decode_section(red[st:st + sz], ex)
        check(bytes(o3) == (ROOT / f'analysis/zcam_decoded/zcam_section_{i}.bin').read_bytes(),
              f'zcam section {i} decodes identical')
    diff = np.nonzero(np.frombuffer(out_file, np.uint8) != np.frombuffer(enc, np.uint8))[0]
    lo, hi = FW5_FILE_OFF + c['pay'], FW5_FILE_OFF + c['end']
    stray = [int(x) for x in diff if not (lo <= x < hi or x == 0x17 or pos <= x < pos + 4)]
    check(not stray, f'{len(diff)} file bytes differ, all in chunk {ci} payload / label / checksum')

    (OUT_DIR / 'firmware').mkdir(parents=True, exist_ok=True)
    fw = OUT_DIR / 'firmware/firmware.bin'
    fw.write_bytes(out_file)
    md5 = hashlib.md5(out_file).hexdigest()
    (OUT_DIR / 'firmware.bin.md5').write_text(md5 + '  firmware/firmware.bin\n')
    print(f'\nwrote {fw.relative_to(ROOT)}  md5 {md5}')


if __name__ == '__main__':
    main()
