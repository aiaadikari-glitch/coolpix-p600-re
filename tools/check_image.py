#!/usr/bin/env python3
"""Pre-flash checker for P600 firmware.bin builds. RUN THIS BEFORE FLASHING ANYTHING.

Checks a built image against invariants of the official v1.2 image:
  * header rules of the menu updater (model "P600", 1 section, header length 0x50),
  * the updater's 32-bit byte sum (fFRM_FirmwareCheckSum),
  * burn-stage MD5 flag unchanged,
  * every compressed section: chunk framing, full decode, and the stock padding rule
        stored_payload_bytes * 8 == roundup(bits_used_through_EOB + 65, 1024)
    which holds for all 787 chunks of the official image. Stage 3e broke it in ONE chunk
    (fw5 #232) and the camera stopped booting (no screen, no charge mode, no USB).
  * section sizes / file length unchanged, bytes outside compressed payloads unchanged
    (except the 8-byte version label and the checksum word).

Usage:  python3 tools/check_image.py patches/<build>/firmware/firmware.bin [...]
Needs analysis/p600_key_exact.json and the official firmware (tools/setup_from_official.py).
Exit code 0 only if every image passes. Passing is necessary, NOT sufficient, for safety.
"""
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zrecode as zr                                    # noqa: E402
from build_raw_patch import STOCK, load_exact_key, keystream, menu_checksum  # noqa: E402

SECTIONS = {  # name: (file offset, stored size, expanded size)
    'fw2': (0x3C0364, 0x264140, 0x426C00), 'fw3': (0x6244F8, 0x25AA88, 0x458600),
    'fw4': (0x87EFD4, 0x0B39F0, 0x101500), 'fw6': (0x932A18, 0x004E44, 0x018280),
    'fw5': (0x9378D0, 0x34BA90, 0xBEC580), 'data': (0xC83360, 0x07112C, 0x0CD388),
}


def rule_ok(stored, bits):
    return stored * 8 == ((bits + 65 + 1023) // 1024) * 1024


def check_image(path, stock_dec, ks):
    enc = Path(path).read_bytes()
    problems, notes = [], []
    if len(enc) != len(stock_dec):
        return [f'file length {len(enc)} != official {len(stock_dec)}'], notes
    dec = (np.frombuffer(enc, np.uint8) ^ ks).tobytes()
    n, hl = struct.unpack_from('<II', dec, 0x20)
    if dec[:6] != b'P600\0\0' or n != 1 or hl != 0x50 or dec[0x28] != 0:
        problems.append('header rules (model/sections/header length) fail')
    s, st, pos = menu_checksum(dec)
    if s != st:
        problems.append(f'updater byte sum {s:#010x} != stored {st:#010x} (the camera would refuse it)')
    if struct.unpack_from('<HH', dec, 0x50 + 0x200000 + 0x3c) != (0, 0x55aa):
        problems.append('burn header MD5 flag changed')
    payload_ranges = []
    for name, (off, size, exp) in SECTIONS.items():
        sec, ref = dec[off:off + size], stock_dec[off:off + size]
        if sec == ref:
            continue
        try:
            chunks, end = zr.chunk_table(sec)
        except Exception as e:                           # noqa: BLE001
            problems.append(f'{name}: chunk framing broken ({e})')
            continue
        rchunks, _ = zr.chunk_table(ref)
        if end != size or [(c['pos'], c['stored'], c['exp']) for c in chunks] != \
                [(c['pos'], c['stored'], c['exp']) for c in rchunks]:
            problems.append(f'{name}: chunk headers/sizes differ from official')
            continue
        try:
            full, _ = zr.inf.decode_section(sec, exp)
        except ValueError as e:
            problems.append(f'{name}: does not decode ({e})')
            continue
        full = bytes(full)
        changed = 0
        for ci, c in enumerate(chunks):
            if sec[c['lit']:c['pay']] != ref[c['lit']:c['pay']]:
                problems.append(f'{name} chunk {ci}: Huffman table bytes changed')
            if sec[c['pay']:c['end']] == ref[c['pay']:c['end']]:
                continue
            changed += 1
            payload_ranges.append((off + c['pay'], off + c['end']))
            _, _, used = zr.decode_tokens(c, sec, full[max(0, c['out'] - 32768):c['out']])
            if not rule_ok(c['stored'], used):
                problems.append(f'{name} chunk {ci}: PADDING RULE BROKEN - {c["stored"] * 8 - used} bits of '
                                f'padding (stock range 65..1088). This is what bricked stage 3e.')
        diff_out = sum(1 for a, b in zip(full, zr.inf.decode_section(ref, exp)[0]) if a != b)
        notes.append(f'{name}: {changed} chunk(s) re-encoded, {diff_out} decompressed bytes differ from official')
    d = np.nonzero(np.frombuffer(dec, np.uint8) != np.frombuffer(stock_dec, np.uint8))[0]
    stray = [int(x) for x in d if not (0x10 <= x < 0x18 or pos <= x < pos + 4
                                       or any(a <= x < b for a, b in payload_ranges))]
    if stray:
        problems.append(f'{len(stray)} bytes changed outside compressed payloads, e.g. {stray[0]:#x} '
                        '(uncompressed code/data: review by hand)')
    return problems, notes


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    enc0 = STOCK.read_bytes()
    T1, T2, T3 = load_exact_key()
    ks = keystream(len(enc0), T1, T2, T3)
    stock_dec = (np.frombuffer(enc0, np.uint8) ^ ks).tobytes()
    bad = 0
    for p in sys.argv[1:]:
        problems, notes = check_image(p, stock_dec, ks)
        print(f'\n{p}: {"FAIL - DO NOT FLASH" if problems else "pass"}')
        for x in notes:
            print('   ', x)
        for x in problems:
            print('  !!', x)
        bad += bool(problems)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
