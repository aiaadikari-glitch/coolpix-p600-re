#!/usr/bin/env python3
"""Rebuild every derived file from Nikon's official COOLPIX P600 v1.2 update.

This repository ships NO Nikon data. Download the official update yourself
(F-P600-V12M.dmg, "COOLPIX P600 Firmware Ver.1.2", from Nikon's download center) and run:

    python3 tools/setup_from_official.py path/to/F-P600-V12M.dmg      (or .../firmware/firmware.bin)

Steps (each one checked against a known SHA-256, so you know you got exactly our result):
  1. extract firmware/firmware.bin from the DMG (tools/dmg_extract.py, read-only HFS+ reader)
  2. recover an APPROXIMATE XOR key from the image's own constant padding (decrypt_v2 method)
  3. unpack section fw6 with that key; p600_inflate.normalize_section fixes the leftover
     per-64KiB XOR automatically from the chunk headers
  4. read the camera's own descramble table g_ucFRM_ScrambleTable out of fw6 -> EXACT key
  5. decrypt exactly, check the menu-updater byte sum, unpack every compressed section
  6. extract the nm-style linker map from the RESOURCE_A volume -> analysis/symbols.json
  7. (optional, --db) build analysis/functions.json with tools/build_db.py

Outputs (all git-ignored): firmware/stock/extracted/P600Update/firmware/firmware.bin,
analysis/p600_key_exact.json, analysis/p600_decrypted.bin, analysis/zcam_decoded/*.bin,
analysis/symbols.json [, analysis/functions.json]. Needs numpy.
"""
import argparse
import collections
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('p600_inflate', ROOT / 'inflater/p600_inflate.py')
inf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inf)

SHA = {
    'firmware.bin': '9e0f2f2d4916bc468d4e5b08b2efd003040e19970401c12ca27a64fb981a53a6',
    'key_table': '5e2ed18bdba92ab597ae989eaa19a70c71d9a897de1c54fcd3d398859e69a28d',
    'decrypted': 'fd263d7b4b412501792cb09e9cd4b1b9e3793a94531a7dfdc5b7acb11d89d891',
    'fw1_0x84100000.bin': '18f872c7b94f5cc93afbbb50c4b6bbea8a2a542461eb2771e8a0c547ae7952f8',
    'zcam_section_1.bin': '736ffee7b482e34524d34792099efd0c4a8398c1e12ea43b9bd1e5be878f1f40',
    'zcam_section_2.bin': 'b986d0c22166eb939e8aa8416f45d22ee03817f961e55e7b6bbcf91b5f738966',
    'zcam_section_3.bin': '2767c56b47928df45dab3d32fb0d02a2cf545f78704b2e01a1787a0066143121',
    'fw6_0x84c36380.bin': 'ddefe2bd0a29552989ba1db66fc2c6d0961fd0882195a79cf52599bd0acf430a',
    'fw5_0x84c4e680.bin': 'c45051fc2a398c3893b0ea85cb4ae9813e79f25bc7f2bf52a3a960255468aaf7',
    'fwdata_0x8583ac00.bin': 'c3126bd20c3d4626bee0272a9eefdbe2df2eb9ed56e5b808f0bdd4f08e2cccd5',
}
# file offset, stored size, expanded size, output name  (file offsets include the 32-byte label)
COMPRESSED = [
    (0x3C0364, 0x264140, 0x426C00, 'zcam_section_1.bin'),     # fw2 -> 0x842b5b00 display
    (0x6244F8, 0x25AA88, 0x458600, 'zcam_section_2.bin'),     # fw3 -> 0x846dc780 Hce app
    (0x87EFD4, 0x0B39F0, 0x101500, 'zcam_section_3.bin'),     # fw4 -> 0x84b34e00 MakerNote/Exif
    (0x932A18, 0x004E44, 0x018280, 'fw6_0x84c36380.bin'),     # fw6 -> 0x84c36380 params + updater
    (0x9378D0, 0x34BA90, 0xBEC580, 'fw5_0x84c4e680.bin'),     # fw5 -> 0x84c4e680 libs + UI data
    (0xC83360, 0x07112C, 0x0CD388, 'fwdata_0x8583ac00.bin'),  # data -> 0x8583ac00
]
FW1 = (0x205EF8, 0x1B5A44, 'fw1_0x84100000.bin')             # uncompressed Zboot/base
SCRAMBLE_TABLE_OFF = 0x84C4DCD8 - 0x84C36380                 # g_ucFRM_ScrambleTable in fw6
MAP_RANGE = (0x2000000, 0x2600000)                             # RESOURCE_A volume region holding the map


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check(cond, msg):
    if not cond:
        sys.exit('ABORT: ' + msg)
    print('  ok  ' + msg)


def get_firmware(src):
    if src.suffix.lower() != '.dmg':
        return src.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, str(ROOT / 'tools/dmg_extract.py'), str(src), tmp], check=True,
                       stdout=subprocess.DEVNULL)
        hits = list(Path(tmp).rglob('firmware.bin'))
        check(len(hits) == 1, f'DMG contains one firmware.bin ({len(hits)} found)')
        return hits[0].read_bytes()


def approximate_decrypt(raw):
    """decrypt_v2 method: T1/T2 from repeated padding sectors, T3 per 64 KiB block by majority."""
    SEC = 256
    n = len(raw) // SEC
    sec = np.frombuffer(raw[:n * SEC], np.uint8).reshape(n, SEC)
    vals = [sec[i].tobytes() for i in range(n)]
    rep = [s for s, c in collections.Counter(vals).items() if c > 1]
    g = collections.Counter(bytes(b ^ s[0] for b in s) for s in rep)
    t1n = np.frombuffer(g.most_common(1)[0][0], np.uint8)
    x = sec ^ t1n
    r = np.nonzero((x == x[:, :1]).all(axis=1))[0]
    cell = collections.defaultdict(collections.Counter)
    for aa, bb, vv in zip((r & 0xff).tolist(), ((r >> 8) & 0xff).tolist(), x[r, 0].tolist()):
        cell[(aa, bb)][vv] += 1
    obs = {k: c.most_common(1)[0][0] for k, c in cell.items()}
    by_a, by_b = collections.defaultdict(list), collections.defaultdict(list)
    for (aa, bb), val in obs.items():
        by_a[aa].append((bb, val))
        by_b[bb].append((aa, val))
    t2, t3 = {0: 0}, {}
    for _ in range(200):
        before = (dict(t2), dict(t3))
        for bb, ps in by_b.items():
            s = [val ^ t2[aa] for aa, val in ps if aa in t2]
            if s:
                t3[bb] = collections.Counter(s).most_common(1)[0][0]
        for aa, ps in by_a.items():
            s = [val ^ t3[bb] for bb, val in ps if bb in t3]
            if s:
                t2[aa] = collections.Counter(s).most_common(1)[0][0]
        if (t2, t3) == before:
            break
    T2 = np.array([t2.get(i, 0) for i in range(256)], np.uint8)
    a_all, b_all = np.arange(n) & 0xff, (np.arange(n) >> 8) & 0xff
    resid = sec ^ t1n[None, :] ^ T2[a_all][:, None]
    effT3 = np.zeros(256, np.uint8)
    for bb in range(256):
        rows = resid[b_all == bb]
        if rows.size:
            effT3[bb] = np.bincount(rows.ravel(), minlength=256).argmax()
    plain = (resid ^ effT3[b_all][:, None]).reshape(-1).copy()
    plain ^= np.uint8(np.bincount(plain, minlength=256).argmax())
    return raw[:32] + plain.tobytes()[32:] + raw[n * SEC:]


def keystream(n, T1, T2, T3):
    i = np.arange(n, dtype=np.uint64)
    ks = T1[(i & 0xff).astype(int)] ^ T2[((i >> 8) & 0xff).astype(int)] ^ T3[((i >> 16) & 0xff).astype(int)]
    ks[:0x20] = 0
    return ks.astype(np.uint8)


def menu_checksum(dec):
    n, hl = struct.unpack_from('<II', dec, 0x20)
    total = sum(struct.unpack_from('<I', dec, 0x30 + k * 0x20 + 0x14)[0] for k in range(n))
    s = int(np.frombuffer(dec, np.uint8)[hl:hl + total].sum(dtype=np.uint64)) & 0xffffffff
    return s, struct.unpack_from('<I', dec, (hl + total) & ~3)[0]


def extract_symbols(dec):
    """Every nm-style line 'xxxxxxxx T name' of the embedded linker map, in file order, de-duplicated."""
    seg = dec[MAP_RANGE[0]:MAP_RANGE[1]]
    rx = re.compile(rb'^([0-9a-f]{8}) ([A-Za-z]) ([^\r\n]+?)\r?$', re.M)
    seen, out = set(), []
    for m in rx.finditer(seg):
        e = (int(m.group(1), 16), m.group(3).decode('latin1'))
        if e not in seen:
            seen.add(e)
            out.append(list(e))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source', type=Path, help='F-P600-V12M.dmg or its firmware/firmware.bin')
    ap.add_argument('--db', action='store_true', help='also build analysis/functions.json (slow)')
    args = ap.parse_args()

    print('[1] official firmware')
    raw = get_firmware(args.source)
    check(sha(raw) == SHA['firmware.bin'], 'firmware.bin is the official P600 v1.2 image')
    fw_out = ROOT / 'firmware/stock/extracted/P600Update/firmware/firmware.bin'
    fw_out.parent.mkdir(parents=True, exist_ok=True)
    fw_out.write_bytes(raw)

    print('[2] approximate key from padding')
    approx = approximate_decrypt(raw)
    check(approx.count(b'Nikon') > 100, 'approximate decrypt shows plaintext')

    print('[3] unpack fw6 with the approximate key (leftover block XOR fixed from chunk headers)')
    off, size, exp, _ = COMPRESSED[3]
    sec, masks = inf.normalize_section(approx, off, size)
    fw6, _ = inf.decode_section(sec, exp)
    check(sha(bytes(fw6)) == SHA['fw6_0x84c36380.bin'], f'fw6 decodes (block masks {dict((hex(k << 16), hex(v)) for k, v in masks.items() if v)})')

    print('[4] exact key = the camera\'s own g_ucFRM_ScrambleTable')
    table = bytes(fw6[SCRAMBLE_TABLE_OFF:SCRAMBLE_TABLE_OFF + 0x300])
    check(sha(table) == SHA['key_table'], 'scramble table matches the published hash')
    key = {'scheme': 'out[i] = in[i] ^ T1[i&ff] ^ T2[(i>>8)&ff] ^ T3[(i>>16)&ff] for i>=0x20; '
                     'bytes 0..0x1f are a plaintext label',
           'source': 'g_ucFRM_ScrambleTable[0] @0x84c4dcd8 (fw6), used by fFRM_FirmwareFileDeScrambleProc',
           'T1': table[:256].hex(), 'T2': table[256:512].hex(), 'T3': table[512:].hex()}
    (ROOT / 'analysis').mkdir(exist_ok=True)
    (ROOT / 'analysis/p600_key_exact.json').write_text(json.dumps(key, indent=1))

    print('[5] exact decrypt + unpack all sections')
    T = [np.frombuffer(table[k:k + 256], np.uint8) for k in (0, 256, 512)]
    dec = (np.frombuffer(raw, np.uint8) ^ keystream(len(raw), *T)).tobytes()
    s, st = menu_checksum(dec)
    check(s == st, f'menu-updater byte sum reproduces ({s:#010x})')
    check(sha(dec) == SHA['decrypted'], 'exact decrypt matches the published hash')
    (ROOT / 'analysis/p600_decrypted.bin').write_bytes(dec)
    out_dir = ROOT / 'analysis/zcam_decoded'
    out_dir.mkdir(parents=True, exist_ok=True)
    fo, fs, fname = FW1
    (out_dir / fname).write_bytes(dec[fo:fo + fs])
    check(sha(dec[fo:fo + fs]) == SHA[fname], f'{fname} (uncompressed)')
    for off, size, exp, name in COMPRESSED:
        out, chunks = inf.decode_section(dec[off:off + size], exp)
        out = bytes(out)
        check(sha(out) == SHA[name], f'{name}: {chunks} chunks, {exp:#x} bytes')
        (out_dir / name).write_bytes(out)

    print('[6] linker map -> analysis/symbols.json')
    syms = extract_symbols(dec)
    check(len(syms) > 100000, f'{len(syms)} symbols')
    (ROOT / 'analysis/symbols.json').write_text(json.dumps(syms))

    if args.db:
        print('[7] function database (tools/build_db.py)')
        subprocess.run([sys.executable, str(ROOT / 'tools/build_db.py')], cwd=ROOT, check=True)
    print('\nDone. Run tools from the repository root, e.g.  python3 tools/disz.py fSTO_OnPreParseImage')


if __name__ == '__main__':
    main()
