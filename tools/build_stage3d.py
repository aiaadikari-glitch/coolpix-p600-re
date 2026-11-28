#!/usr/bin/env python3
"""Build stage 3d from STOCK: stage 3c + a full 5-entry shooting-menu "Image quality".

Stage 3c gave the Fn popup all five qualities but the shooting menu only two entries,
and its 2nd entry had been turned from "Normal" into "RAW (NRW) + Fine" (stage 3b), so
Normal was missing there. Stage 3d makes both menus offer the same list, same order:
    Fine (1) / Normal (2) / RAW (NRW) + Fine (5) / RAW (NRW) + Normal (6) / RAW (NRW) (7)

Shooting-menu layout (fw5, all records found in the stock image):
  gUI_MenuMain_IMAGE_COMPRESSRATIO_0 @0x8525cbc0: +0 -> item array, +0x18 = item count
  (count field verified: equals the item count in 215 of 217 menus).
  item array entry (0x1c B) = {Property*, 1, 0, 0, 0, -1, -1}
  Property (0x60) {Label*, 0, Icon*, 0, HighlightCondition*, -1, -1, itemID, ...}
  HighlightCondition (0x24) {LID 0xc32, value, ...}; Icon (0x28) {IconColor*, iconID, 4, ...};
  Label (0xc) {textID, 0, 0}.
  fTHR_RECMENU_MenuSettingChange_Exec applies (LID, value) from the HighlightCondition of the
  chosen item, so new items need no code.

Where the new records go: the 2-entry Fn popup block FN_IMAGE_COMPRESSRATIO_WITHOUT_RAW
(0x8515261c..0x85152ad8, 1212 B) is referenced ONLY by gUI_PopupPage[0x10] Title/Main/Other,
which stage 3c points at the RAW popup. With that edit it is dead, and the new 5-entry item
array + 3 property clusters (0x2b4 B) are written over its start. Icons are the camera's own
status icons for those values (gUI_MenuIcon_STATUS_REC_IMAGE_COMPRESSRATIO: 5->0x1c2 me18_03,
6->0x1c3 me18_04, 7->0x1c4 me18_05, all present in icon\\menu\\rec). Labels 0x2f6/0x2f7/0x2f8.
The shared IconColor record of the stock "Normal" item is reused.

Compression: chunks touched by small edits are re-encoded with zrecode (token surgery, the
3b/3c method). A chunk where that does not fit (the one holding the new records) is
re-tokenised by zopt (minimum-bit parse) - still only with codes from that chunk's own
Huffman tables, so table bytes, chunk headers and every size stay identical to stock.
Every touched section is fully decoded afterwards and compared byte-for-byte with the target.

Stage 3e = stage 3d + RAW (NRW) playback (EXPERIMENTAL, needs a camera test):
  Playback rejects NRW files because fSTO_OnPreParseImage sends file type 0x200 to
  fSTO_GetPreImageInfoRaw, an empty stub in the P600 build (log + return -1). The drawing
  side already supports these files: ApsLoadObject -> ApsDngLoad (used by BrowseImageMain,
  IndexDrawObject and Nikon's RAW-development preview) opens the TIFF, takes the JPEG from
  the IFD's 0x201/0x202 tags (IFD0 = 160x120 thumbnail, SubIFD0 = 4000x3000 preview - exactly
  what the camera's NRW writer stores) and decodes it.
  Patch: (1) the dispatcher calls fSTO_GetPreImageInfoImg for type 0x200 too; (2) in that
  function the "JPG or MPO path?" test jumps to a 24-word trampoline in the freed popup block:
  JPEG/MPO continue exactly as before; for type 0x200 it clears stSTO_ExifInfo (no stale data
  from the previous photo), sets the image size to 4000x3000 and joins the function's normal
  "fill info" tail with result 0. fSTO_CheckFileType already maps 0x200 to RAW codes 0x1a/0x1b.
  The JPEG Exif read is skipped for NRW (its own Exif block is unreliable), so the shooting-info
  overlay for an NRW is blank.

Usage (project root):  python3 tools/build_stage3d.py      (needs numpy; writes 3d and 3e)
"""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zopt                                            # noqa: E402
import zrecode as zr                                   # noqa: E402
from build_raw_patch import ROOT, STOCK, load_exact_key, keystream, menu_checksum, check  # noqa: E402
from build_stage3c import SECTIONS                     # noqa: E402

import mips_asm                                        # noqa: E402

# !! 2026-11-28: stage 3e BRICKED the camera (no boot, no charge mode, no USB). Its fw5 chunk 232
# (re-parsed by zopt) broke the stock stored-size rule  stored*8 == roundup(bits_used + 65, 1024)
# that holds for 787/787 stock chunks - 2257 bits of padding instead of 65..1088. 3d has the same
# chunk. Builds now abort on any chunk that breaks the rule (see padding_rule_ok). Outputs are
# written to *_UNTESTED folders; do not flash anything from here until the cause is confirmed.
OUT_3D = ROOT / 'patches/stage3d_raw_menus_UNTESTED'
OUT_3E = ROOT / 'patches/stage3e_raw_playback_UNTESTED'
ALIAS = 0x40000000


def padding_rule_ok(stored_bytes, bits_used):
    """Stock encoder invariant (787/787 chunks): stored*8 == roundup(bits_used + 65, 1024)."""
    return stored_bytes * 8 == ((bits_used + 65 + 1023) // 1024) * 1024

# ---- stage 3e: RAW playback --------------------------------------------------------------
DISPATCH_RAW_CALL = 0x84b88bc8        # fSTO_OnPreParseImage: jal fSTO_GetPreImageInfoRaw
GET_INFO_IMG = 0x84b88234             # fSTO_GetPreImageInfoImg
GET_INFO_RAW = 0x84b83d94             # the stub
PATH_TEST = 0x84b88404                # andi $t4,$s4,0x400 ; beqz $t4,0x84b884e0 (JPG vs MPO path)
MEMSET = 0x841f459c
TRAMPOLINE_SRC = [
    'andi  $t4, $s4, 0x200',          # file type 0x200 = RAW (NRW)?
    'bnez  $t4, raw',
    'andi  $t4, $s4, 0x400',          # delay slot: the original test
    'beqz  $t4, jpg',
    'addiu $a1, $t5, 0x7d78',         # delay slot: original "...%8.8s.MPO" format (t5 = 0xc49f)
    'j     0x84b88410',               # MPO: continue as stock
    'nop',
    'jpg:',
    'j     0x84b884e0',               # JPEG: original branch target (selects "...%8.8s.JPG")
    'nop',
    'raw:',
    'lui   $a1, 0xc4a0',
    'lw    $a0, -0x7094($a1)',        # a0 = *(0xc49f8f6c) = stSTO_ExifInfo
    'move  $a1, $zero',
    'jal   0x841f459c',               # memset(stSTO_ExifInfo, 0, 0x9ec) - same call stock makes
    'addiu $a2, $zero, 0x9ec',
    'lui   $a2, 0xc5d3',
    'addiu $a2, $a2, -0x6e88',        # a2 = stSTO_ExifInfo (0xc5d29178)
    'addiu $t0, $zero, 4000',
    'sh    $t0, 0xa4($a2)',           # image width  -> info+8
    'addiu $t0, $zero, 3000',
    'sh    $t0, 0xa6($a2)',           # image height -> info+0xa
    'lhu   $t1, 0x6a($sp)',           # thumbnail w/h (still 0) as the tail at 0x84b88324 expects
    'lhu   $t0, 0x68($sp)',
    'j     0x84b88324',               # common "fill info" tail of fSTO_GetPreImageInfoImg
    'move  $s0, $zero',               # delay slot: result 0 = success
]

# ---- stage 3c edits, minus its overwrite of the shooting-menu "Normal" item ----------------
PATCHES = [
    (0x8456a020, bytes.fromhex('00004ea0'), bytes.fromhex('000040a0'), 'CFAPattern[0]: sb $t6 -> sb $zero (R)'),
    (0x8456a02c, bytes.fromhex('030040a0'), bytes.fromhex('03004ea0'), 'CFAPattern[3]: sb $zero -> sb $t6 (B)'),
    (0x851405e8, bytes.fromhex('342a15c5'), bytes.fromhex('c43015c5'), 'popup page 0x10 Title -> RAW title'),
    (0x851405ec, bytes.fromhex('2c2615c5'), bytes.fromhex('e82a15c5'), 'popup page 0x10 Main  -> RAW main'),
    (0x851405f0, bytes.fromhex('1c2615c5'), bytes.fromhex('d82a15c5'), 'popup page 0x10 Other -> RAW other'),
    (0x85152fc0, bytes.fromhex('5a060000'), bytes.fromhex('f0030000'), 'RAW+Fine icon pu11_03 -> th01_04 (built-in)'),
    (0x85152f60, bytes.fromhex('5b060000'), bytes.fromhex('f1030000'), 'RAW+Normal icon pu11_04 -> th01_05 (built-in)'),
    (0x85152f00, bytes.fromhex('59060000'), bytes.fromhex('ef030000'), 'RAW icon pu11_02 -> th01_03 (built-in)'),
]

MENU_MAIN = 0x8525cbc0
STOCK_ITEMS = 0x8525cc7c
PROP0, PROP1 = 0x8525cd8c, 0x8525ccb4            # stock Fine / Normal properties
HC1, ICON1, ICONCOL1, LABEL1 = 0x8525cd14, 0x8525cd38, 0x8525cd60, 0x8525cd80
FREE_LO, FREE_HI = 0x8515261c, 0x85152ad8        # dead WITHOUT_RAW popup block (after 3c)
NEW_ITEMS = [  # (value, iconID, textID, itemID, note)
    (5, 0x1c2, 0x2f6, 0xbf, 'RAW (NRW) + Fine'),
    (6, 0x1c3, 0x2f7, 0xc0, 'RAW (NRW) + Normal'),
    (7, 0x1c4, 0x2f8, 0xbf, 'RAW (NRW)'),
]


def ref_bytes(va, n):
    for name, (_, _, exp, base, reff) in SECTIONS.items():
        if base <= va < base + exp:
            return (ROOT / reff).read_bytes()[va - base:va - base + n]
    sys.exit(f'ABORT: {va:#x} not in a section')


def u32(b, o=0):
    return struct.unpack_from('<I', b, o)[0]


def build_menu_records():
    """Return (bytes placed at FREE_LO, list of (va, old, new) small edits in the menu main)."""
    prop1, hc1 = ref_bytes(PROP1, 0x60), ref_bytes(HC1, 0x24)
    icon1, label1 = ref_bytes(ICON1, 0x28), ref_bytes(LABEL1, 0xc)
    check(u32(prop1, 0) == LABEL1 + ALIAS and u32(prop1, 8) == ICON1 + ALIAS and u32(prop1, 0x10) == HC1 + ALIAS,
          'stock Normal property links Label/Icon/HighlightCondition as mapped')
    check(u32(hc1) == 0xc32 and u32(hc1, 4) == 2 and u32(hc1, 0x10) == 2, 'stock Normal HighlightCondition {0xc32, 2, .., 2}')
    check(u32(icon1) == ICONCOL1 + ALIAS and u32(icon1, 4) == 0x197, 'stock Normal icon record {IconColor*, 0x197}')
    check(u32(label1) == 0x2f4, 'stock Normal label 0x2f4')
    stock_items = ref_bytes(STOCK_ITEMS, 0x38)
    check(u32(stock_items, 0) == PROP0 + ALIAS and u32(stock_items, 0x1c) == PROP1 + ALIAS, 'stock item array = {Fine, Normal}')
    main = ref_bytes(MENU_MAIN, 0x1c)
    check(u32(main, 0) == STOCK_ITEMS + ALIAS and u32(main, 0x18) == 2, 'menu main: items ptr + count 2')

    n = len(NEW_ITEMS)
    arr_len = 0x1c * (2 + n)
    cl_len = 0x60 + 0x24 + 0x28 + 0xc
    blob = bytearray(arr_len + cl_len * n)
    entry = bytearray(stock_items[0x1c:0x38])           # {Prop*, 1, 0, 0, 0, -1, -1}
    props = [PROP0, PROP1]
    for k, (value, icon, text, item_id, _) in enumerate(NEW_ITEMS):
        base = FREE_LO + arr_len + k * cl_len
        p_va, hc_va, ic_va, lb_va = base, base + 0x60, base + 0x84, base + 0xac
        prop = bytearray(prop1)
        struct.pack_into('<I', prop, 0, lb_va + ALIAS)
        struct.pack_into('<I', prop, 8, ic_va + ALIAS)
        struct.pack_into('<I', prop, 0x10, hc_va + ALIAS)
        struct.pack_into('<I', prop, 0x1c, item_id)
        hc = bytearray(hc1)
        struct.pack_into('<I', hc, 4, value)
        ic = bytearray(icon1)
        struct.pack_into('<I', ic, 4, icon)              # IconColor* stays the stock shared record
        lb = bytearray(label1)
        struct.pack_into('<I', lb, 0, text)
        off = p_va - FREE_LO
        blob[off:off + cl_len] = prop + hc + ic + lb
        props.append(p_va)
    for k, p in enumerate(props):
        e = bytearray(entry)
        struct.pack_into('<I', e, 0, p + ALIAS)
        blob[k * 0x1c:(k + 1) * 0x1c] = e
    check(FREE_LO + len(blob) <= FREE_HI, f'new records fit the freed block ({len(blob):#x} of {FREE_HI - FREE_LO:#x} B)')
    edits = [
        (MENU_MAIN, main[0:4], struct.pack('<I', FREE_LO + ALIAS), 'menu main items ptr -> new 5-entry array'),
        (MENU_MAIN + 0x18, main[0x18:0x1c], struct.pack('<I', 2 + n), f'menu main item count 2 -> {2 + n}'),
    ]
    return bytes(blob), edits


def section_of(va):
    for name, (_, _, exp, base, _) in SECTIONS.items():
        if base <= va < base + exp:
            return name
    sys.exit(f'ABORT: {va:#x} not in a compressed section')


def patch_section(name, dec, edits):
    """Re-encode every chunk whose output changes; returns the touched file ranges."""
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
            break
        stock_hist = ref[max(0, c['out'] - 32768):c['out']]
        new_hist = bytes(want[max(0, c['out'] - 32768):c['out']])
        target = bytes(want[c['out']:c['out'] + c['exp']])
        out, toks, used = zr.decode_tokens(c, bytes(sec), stock_hist)
        check(out == ref[c['out']:c['out'] + c['exp']], f'{name} chunk {ci}: decodes to reference')
        if zr.decode_tokens(c, bytes(sec), new_hist)[0] == target:
            continue
        cap = c['stored'] * 8
        n_ed = sum(1 for o in edits if c['out'] <= o < c['out'] + c['exp'])
        nb, how = None, ''
        try:
            nt = zr.reencode_to_target(c, bytes(sec), toks, new_hist, target)
            b = zr.encode_tokens(c, bytes(sec), nt)
            if len(b) <= cap:
                nb, how = b, 'token surgery'
        except ValueError:
            pass
        if nb is None:
            nt, _ = zopt.optimal_tokens(c, bytes(sec), new_hist, target, hints=toks)
            nb, how = zr.encode_tokens(c, bytes(sec), nt), 'optimal re-parse'
        check(len(nb) <= cap, f'{name} chunk {ci}: {n_ed} edited bytes, {how} ({len(nb)}/{cap} bits, was {used})')
        check(padding_rule_ok(c['stored'], len(nb)),
              f'{name} chunk {ci}: stock padding rule (stored*8 == roundup(bits+65, 1024)); '
              f'padding {cap - len(nb)} bits, allowed 65..1088')
        sec[c['pay']:c['end']] = bytes(int(nb.ljust(cap, '0')[k:k + 8], 2) for k in range(0, cap, 8))
        check(zr.decode_tokens(c, bytes(sec), new_hist)[0] == target, f'{name} chunk {ci}: decodes to target')
        touched.append(ci)
    full, _ = zr.inf.decode_section(bytes(sec), exp)
    diffs = [k for k in range(exp) if full[k] != want[k]]
    check(not diffs, f'{name}: full decode == stock + {len(edits)} edited bytes (chunks {touched})')
    dec[off:off + size] = sec
    return [(off + chunks[ci]['pay'], off + chunks[ci]['end']) for ci in touched]


def playback_patches(tramp_va):
    code = mips_asm.asm(TRAMPOLINE_SRC, tramp_va)
    check(tramp_va + len(code) <= FREE_HI, f'RAW playback trampoline {len(code)} B at {tramp_va:#x} fits the freed block')
    check(ref_bytes(PATH_TEST, 8) == mips_asm.asm(['andi $t4, $s4, 0x400', 'beqz $t4, 0x84b884e0'], PATH_TEST),
          'fSTO_GetPreImageInfoImg path test is the expected stock code')
    check(ref_bytes(0x84b88410, 4) == bytes.fromhex('7000a427'), '0x84b88410 = addiu $a0,$sp,0x70 (MPO/JPG join)')
    check(ref_bytes(0x84b884e0, 12) == mips_asm.asm(['lui $t6, 0xc49f', 'b0:', 'beq $zero, $zero, 0x84b88410',
                                                     'addiu $a1, $t6, 0x7bb0'], 0x84b884e0),
          '0x84b884e0 selects the .JPG path format and joins 0x84b88410')
    check(ref_bytes(0x84b88324, 4) == mips_asm.asm(['lui $t8, 0xc5d3'], 0x84b88324), '0x84b88324 = fill-info tail')
    old_call = mips_asm.asm([f'jal {GET_INFO_RAW:#x}'], DISPATCH_RAW_CALL)
    return [
        (DISPATCH_RAW_CALL, old_call, mips_asm.asm([f'jal {GET_INFO_IMG:#x}'], DISPATCH_RAW_CALL),
         'pre-parse: type 0x200 -> fSTO_GetPreImageInfoImg (was the empty RAW stub)'),
        (PATH_TEST, ref_bytes(PATH_TEST, 8), mips_asm.asm([f'j {tramp_va:#x}', 'nop'], PATH_TEST),
         'GetPreImageInfoImg: JPG/MPO path test -> trampoline'),
        (tramp_va, ref_bytes(tramp_va, len(code)), code, 'RAW pre-parse trampoline (24 words)'),
    ]


def main(playback):
    out_dir = OUT_3E if playback else OUT_3D
    print(f'=== building {out_dir.name} ===')
    print('[1] decrypt stock')
    enc = STOCK.read_bytes()
    T1, T2, T3 = load_exact_key()
    ks = keystream(len(enc), T1, T2, T3)
    dec = bytearray((np.frombuffer(enc, np.uint8) ^ ks).tobytes())
    s, st, _ = menu_checksum(dec)
    check(s == st, 'stock checksum reproduces')

    print('[2] build the 5-entry shooting-menu records')
    blob, menu_edits = build_menu_records()
    patches = list(PATCHES) + menu_edits
    patches.append((FREE_LO, ref_bytes(FREE_LO, len(blob)), blob, f'new item array + {len(NEW_ITEMS)} item records'))
    if playback:
        patches += playback_patches((FREE_LO + len(blob) + 15) & ~15)

    print('[3] collect edits')
    per_sec = {}
    for va, old, new, note in patches:
        name = section_of(va)
        o = va - SECTIONS[name][3]
        check(ref_bytes(va, len(old)) == old, f'{va:#x} [{name}] {note}')
        for k, (a, b) in enumerate(zip(old, new)):
            if a != b:
                per_sec.setdefault(name, {})[o + k] = b

    print('[4] re-encode affected chunks')
    ranges = []
    for name, edits in sorted(per_sec.items()):
        ranges += patch_section(name, dec, edits)

    print('[5] label, checksum, encrypt, re-verify')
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
    check(not stray, f'{len(diff)} file bytes differ, all in re-encoded chunk payloads / label / checksum')

    (out_dir / 'firmware').mkdir(parents=True, exist_ok=True)
    fw = out_dir / 'firmware/firmware.bin'
    fw.write_bytes(out)
    md5 = hashlib.md5(out).hexdigest()
    (out_dir / 'firmware.bin.md5').write_text(md5 + '  firmware/firmware.bin\n')
    print(f'\nwrote {fw.relative_to(ROOT)}  md5 {md5}\n')


if __name__ == '__main__':
    main(playback=False)
    main(playback=True)
