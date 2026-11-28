#!/usr/bin/env python3
"""Build stage 3: expose the hidden RAW options in the Fn-button "Image quality" popup.

!! TESTED ON THE CAMERA 2026-11-28: CRASHES (freeze + power off) when the popup opens.
!! The popup's icons pu11_02..04.zbm are not in the P600 resource volume. Use
!! tools/build_raw_menu_patch.py (stage 3b) instead. Kept for its helpers only.

What the patch does (one byte of code):
  fTHR_FUNCMENU_GetFirstPageID @0x84fdaf74 (fw5_libs) returns popup page 0x10
  (FN_IMAGE_COMPRESSRATIO_WITHOUT_RAW: Fine / Normal) when the Fn button is
  assigned to "Image quality". The firmware also contains popup page 0x0f
  (FN_IMAGE_COMPRESSRATIO_RAW: Fine / Normal / RAW+Fine / RAW+Normal / RAW,
  setting 0xc32 = 1/2/5/6/7) that nothing selects. The patch changes
      addiu $a0, $zero, 0x10   ->   addiu $a0, $zero, 0x0f
  i.e. decompressed fw5 byte 0x38c8f4: 0x10 -> 0x0f.

How the file is rebuilt (everything verified offline before writing):
  1. Decrypt with the camera's own scramble table (g_ucFRM_ScrambleTable,
     analysis/p600_key_exact.json). The older p600_key.json has 27 wrong T3
     entries; it decrypts code well enough but not byte-exactly.
  2. fw5 is DEFLATE-family compressed. The target byte is a single literal
     token in chunk 170 that no later match copies, and the chunk has spare
     padding bits, so the literal's Huffman code is swapped in place. Chunk
     and section sizes stay identical.
  3. Recompute the menu-updater checksum (fFRM_FirmwareCheckSum): 32-bit sum
     of decrypted bytes [hdrlen, hdrlen+section_size), stored as a u32 right
     after the payload.
  4. Re-encrypt, set the plaintext label to " Ver.1.3" (cosmetic; the updater
     only checks the 6-byte model name), write firmware.bin + md5.

Usage (from the project root):  python3 tools/build_raw_patch.py
Needs numpy. Never touches firmware/stock/.
"""
import hashlib
import importlib.util
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
STOCK = ROOT / 'firmware/stock/extracted/P600Update/firmware/firmware.bin'
KEY_EXACT = ROOT / 'analysis/p600_key_exact.json'
FW6 = ROOT / 'analysis/zcam_decoded/fw6_0x84c36380.bin'
FW5_REF = ROOT / 'analysis/zcam_decoded/fw5_0x84c4e680.bin'
OUT_DIR = ROOT / 'patches/stage3_raw_fn_CRASHES_do_not_flash'   # superseded: build_raw_menu_patch.py

STOCK_MD5 = None                    # filled in at runtime, printed for the log
FW6_BASE, SCRAMBLE_TABLE_VA = 0x84c36380, 0x84c4dcd8
FW5_FILE_OFF, FW5_COMP, FW5_EXP = 0x9378d0, 0x34ba90, 0xbec580
FW5_VA = 0x84c4e680
PATCH_VA = 0x84fdaf74
PATCH_OFF = PATCH_VA - FW5_VA       # 0x38c8f4 in decompressed fw5
OLD_WORD, NEW_WORD = 0x24040010, 0x2404000f   # addiu $a0,$zero,0x10 -> 0x0f
EXPECT_CHUNK = 170

# Reuse the verified decoder (inflater/p600_inflate.py).
_spec = importlib.util.spec_from_file_location(
    'p600_inflate', ROOT / 'inflater/p600_inflate.py')
inf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inf)


def check(cond, msg):
    if not cond:
        sys.exit('ABORT: ' + msg)
    print('  ok  ' + msg)


def load_exact_key():
    """Camera's own descramble tables (3 x 256 B), extracted from decoded fw6."""
    if KEY_EXACT.exists():
        k = json.loads(KEY_EXACT.read_text())
        return [np.frombuffer(bytes.fromhex(k[n]), np.uint8) for n in ('T1', 'T2', 'T3')]
    fw6 = FW6.read_bytes()
    off = SCRAMBLE_TABLE_VA - FW6_BASE
    raw = fw6[off:off + 0x300]
    k = {'scheme': 'out[i] = in[i] ^ T1[i&ff] ^ T2[(i>>8)&ff] ^ T3[(i>>16)&ff] for i>=0x20; '
                   'bytes 0..0x1f are a plaintext label',
         'source': 'g_ucFRM_ScrambleTable[0] @0x84c4dcd8 (fw6), used by '
                   'fFRM_FirmwareFileDeScrambleProc',
         'T1': raw[:256].hex(), 'T2': raw[256:512].hex(), 'T3': raw[512:].hex()}
    KEY_EXACT.write_text(json.dumps(k, indent=1))
    print(f'  wrote {KEY_EXACT.relative_to(ROOT)}')
    return [np.frombuffer(raw[i:i + 256], np.uint8) for i in (0, 256, 512)]


def keystream(n, T1, T2, T3):
    i = np.arange(n, dtype=np.uint64)
    ks = T1[(i & 0xff).astype(int)] ^ T2[((i >> 8) & 0xff).astype(int)] ^ T3[((i >> 16) & 0xff).astype(int)]
    ks[:0x20] = 0
    return ks.astype(np.uint8)


def menu_checksum(dec):
    """Replicates fFRM_FirmwareCheckSum. Returns (computed, stored, store_offset)."""
    n, hl = struct.unpack_from('<II', dec, 0x20)
    total = sum(struct.unpack_from('<I', dec, 0x30 + k * 0x20 + 0x14)[0] for k in range(n))
    s = int(np.frombuffer(dec, np.uint8)[hl:hl + total].sum(dtype=np.uint64)) & 0xffffffff
    pos = (hl + total) & ~3
    return s, struct.unpack_from('<I', dec, pos)[0], pos


def chunk_table(sec):
    out, pos, o = [], 0, 0
    while pos < len(sec):
        exp, stored, ls, ds = inf.split_header(sec[pos:pos + 16])
        out.append(dict(pos=pos, out=o, exp=exp, stored=stored, ls=ls, ds=ds,
                        lit=pos + 16, dist=pos + 16 + ls, pay=pos + 16 + ls + ds,
                        end=pos + 16 + ls + ds + stored))
        pos += 16 + ls + ds + stored
        o += exp
    return out, pos


def decode_tokens(c, sec, history):
    """Decode one chunk, recording (kind, out_offset, a, b, bit_start, bit_len)."""
    lits, dists = inf.Lookup(sec[c['lit']:c['dist']]), inf.Lookup(sec[c['dist']:c['pay']])
    bits = inf.Bits(sec[c['pay']:c['end']])
    out = bytearray(history)
    toks = []
    while True:
        b0 = bits.pos
        value, field = bits.symbol(lits)
        here = c['out'] + len(out) - len(history)
        if field == 0:
            if value == 256:
                break
            toks.append(('lit', here, value, 0, b0, bits.pos - b0))
            out.append(value)
            continue
        length = value + bits.take(field >> 1)
        dcode, _ = bits.symbol(dists)
        extra = dcode >> 2
        base = dcode + 1 if dcode < 2 else 1 + ((2 + (dcode & 1)) << extra)
        dist = base + bits.take(extra)
        toks.append(('match', here, length, dist, b0, bits.pos - b0))
        seed = out[len(out) - dist:len(out) - dist + min(length, dist)]
        out.extend((seed * ((length + len(seed) - 1) // len(seed)))[:length])
    return bytes(out[len(history):]), toks, bits.pos


def main():
    print('[1] decrypt stock with the camera scramble table')
    enc = STOCK.read_bytes()
    T1, T2, T3 = load_exact_key()
    ks = keystream(len(enc), T1, T2, T3)
    dec = bytearray((np.frombuffer(enc, np.uint8) ^ ks).tobytes())
    s, stored, cks_pos = menu_checksum(dec)
    check(s == stored, f'stock menu checksum reproduces ({s:#010x} @ {cks_pos:#x})')
    check(dec[0:4] == b'P600' and dec[0x10:0x18] == b' Ver.1.2', 'stock label is P600 Ver.1.2')

    print('[2] locate the target literal in compressed fw5')
    sec = bytes(dec[FW5_FILE_OFF:FW5_FILE_OFF + FW5_COMP])
    chunks, end = chunk_table(sec)
    check(end == len(sec) and sum(c['exp'] for c in chunks) == FW5_EXP, f'fw5 framing: {len(chunks)} chunks')
    ref = FW5_REF.read_bytes()
    check(struct.unpack_from('<I', ref, PATCH_OFF)[0] == OLD_WORD,
          f'decompressed fw5 has addiu $a0,$zero,0x10 at {PATCH_VA:#x}')
    ci = next(i for i, c in enumerate(chunks) if c['out'] <= PATCH_OFF < c['out'] + c['exp'])
    check(ci == EXPECT_CHUNK, f'target byte lives in chunk {ci}')
    c = chunks[ci]
    out170, toks, used = decode_tokens(c, sec, ref[max(0, c['out'] - 32768):c['out']])
    check(out170 == ref[c['out']:c['out'] + c['exp']], 'chunk decodes to the reference bytes')
    tok = [t for t in toks if t[1] == PATCH_OFF]
    check(len(tok) == 1 and tok[0][0] == 'lit' and tok[0][2] == 0x10, 'target byte is a literal 0x10 token')
    _, _, _, _, bstart, blen = tok[0]

    # Any later match (this chunk or the next ones within 32 KiB) copying the byte?
    hist = bytearray(ref[:c['out'] + c['exp']])
    copies = [t for t in toks if t[0] == 'match' and any(t[1] - t[3] + (k % t[3]) == PATCH_OFF for k in range(t[2]))]
    j = ci + 1
    while j < len(chunks) and chunks[j]['out'] <= PATCH_OFF + 32768:
        o, tj, _ = decode_tokens(chunks[j], sec, hist[-32768:])
        hist.extend(o)
        copies += [t for t in tj if t[0] == 'match' and any(t[1] - t[3] + (k % t[3]) == PATCH_OFF for k in range(t[2]))]
        j += 1
    check(not copies, 'no later back-reference copies the target byte')

    print('[3] re-encode the literal with the chunk\'s own Huffman code for 0x0f')
    book = inf.codebook(sec[c['lit']:c['dist']])
    codes = [p for p, (v, f) in book.items() if v == 0x0f and f == 0]
    check(len(codes) == 1, 'literal 0x0f has a code in this chunk')
    new_code = codes[0]
    payload = sec[c['pay']:c['end']]
    bitstr = ''.join(format(b, '08b') for b in payload)
    old_code = [p for p, (v, f) in book.items() if v == 0x10 and f == 0][0]
    check(bitstr[bstart:bstart + blen] == old_code, f'old code for 0x10 is {old_code} at bit {bstart}')
    new_bits = bitstr[:bstart] + new_code + bitstr[bstart + blen:used]
    cap = c['stored'] * 8
    check(len(new_bits) <= cap, f'fits: {len(new_bits)} bits used of {cap} (was {used})')
    new_bits = new_bits.ljust(cap, '0')
    new_payload = bytes(int(new_bits[k:k + 8], 2) for k in range(0, cap, 8))

    sec2 = bytearray(sec)
    sec2[c['pay']:c['end']] = new_payload
    sec2 = bytes(sec2)
    want = bytearray(ref)
    struct.pack_into('<I', want, PATCH_OFF, NEW_WORD)
    hist = bytearray(ref[:c['out']])
    for j in range(ci, min(len(chunks), ci + 4)):
        o, _, _ = decode_tokens(chunks[j], sec2, hist[-32768:])
        check(o == bytes(want[chunks[j]['out']:chunks[j]['out'] + chunks[j]['exp']]),
              f'patched chunk {j} decodes to expected bytes')
        hist.extend(o)

    print('[4] write back, fix the menu checksum, re-encrypt')
    dec[FW5_FILE_OFF:FW5_FILE_OFF + FW5_COMP] = sec2
    dec[0x10:0x18] = b' Ver.1.3'
    s, _, pos = menu_checksum(dec)
    struct.pack_into('<I', dec, pos, s)
    s2, stored2, _ = menu_checksum(dec)
    check(s2 == stored2, f'new menu checksum {s2:#010x} stored at {pos:#x}')
    out = (np.frombuffer(bytes(dec), np.uint8) ^ ks).tobytes()
    check(len(out) == len(enc), 'file length unchanged')

    print('[5] independent re-check of the output file')
    redec = (np.frombuffer(out, np.uint8) ^ ks).tobytes()
    s3, stored3, _ = menu_checksum(redec)
    check(s3 == stored3, 'output passes fFRM_FirmwareCheckSum')
    n, hl = struct.unpack_from('<II', redec, 0x20)
    check(redec[:6] == b'P600\0\0' and n == 1 and hl == 0x50 and redec[0x28] == 0,
          'output passes fFRM_FirmwareFileCheck header rules')
    burn = redec[0x50 + 0x200000:0x50 + 0x200040]
    check(struct.unpack_from('<HH', burn, 0x3c) == (0, 0x55aa), 'burn header: MD5 check still disabled (flag 0)')
    diff = np.nonzero(np.frombuffer(out, np.uint8) != np.frombuffer(enc, np.uint8))[0]
    lo, hi = FW5_FILE_OFF + c['pay'], FW5_FILE_OFF + c['end']
    stray = [int(x) for x in diff if not (lo <= x < hi or x == 0x17 or pos <= x < pos + 4)]
    check(not stray, f'{len(diff)} bytes differ from stock, all in chunk {ci} payload / label / checksum')

    OUT_DIR.joinpath('firmware').mkdir(parents=True, exist_ok=True)
    fw = OUT_DIR / 'firmware/firmware.bin'
    fw.write_bytes(out)
    md5 = hashlib.md5(out).hexdigest()
    (OUT_DIR / 'firmware.bin.md5').write_text(md5 + '  firmware/firmware.bin\n')
    print(f'\nwrote {fw.relative_to(ROOT)}  md5 {md5}')
    print(f'stock md5 {hashlib.md5(enc).hexdigest()}')


if __name__ == '__main__':
    main()
