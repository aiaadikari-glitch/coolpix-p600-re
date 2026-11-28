"""Token-level editing of P600 Zoran-DEFLATE chunks, reusing each chunk's own Huffman tables.

decode_tokens(chunk, sec, history) -> (output, tokens, bits_used)
encode_tokens(chunk, sec, tokens)  -> bit string (no padding)
patch_chunk(chunk, sec, history, edits, later_chunks) -> new payload bytes

A token is ('lit', out_off, byte) or ('match', out_off, length, distance).
Re-encoding uses the code each symbol already has in that chunk's tables, so an
unchanged token list re-encodes to the identical bitstream (checked by callers).
Edits must fit in the chunk's existing padding; table and section sizes never change.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('p600_inflate', ROOT / 'inflater/p600_inflate.py')
inf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inf)


def chunk_table(sec):
    out, pos, o = [], 0, 0
    while pos < len(sec):
        exp, stored, ls, ds = inf.split_header(sec[pos:pos + 16])
        out.append(dict(pos=pos, out=o, exp=exp, stored=stored, lit=pos + 16, dist=pos + 16 + ls,
                        pay=pos + 16 + ls + ds, end=pos + 16 + ls + ds + stored))
        pos += 16 + ls + ds + stored
        o += exp
    return out, pos


def _dist_base(code):
    extra = code >> 2
    return (code + 1 if code < 2 else 1 + ((2 + (code & 1)) << extra)), extra


def decode_tokens(c, sec, history):
    lits, dists = inf.Lookup(sec[c['lit']:c['dist']]), inf.Lookup(sec[c['dist']:c['pay']])
    payload = sec[c['pay']:c['end']]
    bits = inf.Bits(payload)
    allbits = ''.join(format(b, '08b') for b in payload)
    out = bytearray(history)
    toks = []
    while True:
        b0 = bits.pos
        value, field = bits.symbol(lits)
        here = c['out'] + len(out) - len(history)
        if field == 0:
            if value == 256:
                break
            toks.append(('lit', here, value, allbits[b0:bits.pos]))
            out.append(value)
            continue
        length = value + bits.take(field >> 1)
        dcode, _ = bits.symbol(dists)
        base, extra = _dist_base(dcode)
        dist = base + bits.take(extra)
        toks.append(('match', here, length, dist, allbits[b0:bits.pos]))
        seed = out[len(out) - dist:len(out) - dist + min(length, dist)]
        out.extend((seed * ((length + len(seed) - 1) // len(seed)))[:length])
    return bytes(out[len(history):]), toks, bits.pos


class Coder:
    def __init__(self, c, sec):
        self.lit = {}
        self.lens = []
        for prefix, (value, field) in inf.codebook(sec[c['lit']:c['dist']]).items():
            if field == 0:
                self.lit[value] = prefix
            else:
                self.lens.append((value, field >> 1, prefix))
        self.dist = []
        for prefix, (code, _) in inf.codebook(sec[c['dist']:c['pay']]).items():
            base, extra = _dist_base(code)
            self.dist.append((base, extra, prefix))

    def can_lit(self, b):
        return b in self.lit

    def _find(self, table, v):
        for base, extra, prefix in table:
            if base <= v < base + (1 << extra):
                return prefix + (format(v - base, f'0{extra}b') if extra else '')
        return None

    def can_match(self, length, dist):
        return self._find(self.lens, length) is not None and self._find(self.dist, dist) is not None

    def encode(self, tok):
        # tokens carried over unchanged keep their original bits (some lengths/distances
        # have several valid codes; reusing them keeps untouched data bit-identical)
        if tok[0] == 'lit':
            return tok[3] if len(tok) > 3 else self.lit[tok[2]]
        if len(tok) > 4:
            return tok[4]
        return self._find(self.lens, tok[2]) + self._find(self.dist, tok[3])

    def eob(self):
        return self.lit[256]


def encode_tokens(c, sec, toks):
    k = Coder(c, sec)
    return ''.join(k.encode(t) for t in toks) + k.eob()


def split_for_edits(c, sec, toks, edits):
    """Rewrite tokens so every edited output offset is a literal with its new value.

    edits: {out_offset: new_byte}. A match covering an edited byte is split into
    [match before][literal][match after]; pieces shorter than the shortest length
    the chunk can code become literals (copied from the decoded output).
    """
    k = Coder(c, sec)
    min_len = min(b for b, _, _ in k.lens)
    out = []
    for t in toks:
        if t[0] == 'lit':
            out.append(t if t[1] not in edits else ('lit', t[1], edits[t[1]]))
            continue
        _, start, length, dist = t[:4]
        hit = [o for o in edits if start <= o < start + length]
        if not hit:
            out.append(t)
            continue
        out.append(('expand', start, length, dist))
    return out, min_len


def reencode_to_target(c, sec, toks, new_hist, want):
    """Rewrite one chunk's tokens so that, decoded after `new_hist`, it yields `want`.

    Walks the original tokens with the *new* output buffer: literals take the wanted byte;
    a match is kept if it reproduces `want` from the new buffer, otherwise it is split into
    sub-matches (same distance, runs that still copy correctly) and literals. This covers
    both edited bytes and later back-references that would copy an edited byte.
    Returns the new token list, or raises ValueError if a needed code is missing.
    """
    coder = Coder(c, sec)
    min_len = min(b for b, _, _ in coder.lens)
    buf = bytearray(new_hist)
    h = len(new_hist)
    res = []

    def lit(p):
        b = want[p - c['out']]
        if not coder.can_lit(b):
            raise ValueError(f'no literal code for {b:#04x} at {p:#x}')
        res.append(('lit', p, b))
        buf.append(b)

    for t in toks:
        if t[0] == 'lit':
            if want[t[1] - c['out']] == t[2]:
                res.append(t)
                buf.append(t[2])
            else:
                lit(t[1])
            continue
        _, start, length, dist = t[:4]
        mark = len(buf)
        for _ in range(length):                         # simulate the whole match as the decoder would
            buf.append(buf[len(buf) - dist])
        if bytes(buf[mark:]) == bytes(want[start - c['out']:start - c['out'] + length]):
            res.append(t)                               # still correct: keep its original bits
            continue
        del buf[mark:]
        k = 0
        while k < length:
            p = start + k
            # longest run from here that copies correctly with this distance (buf grows as
            # we go, which also models overlapping copies exactly like the decoder)
            run = 0
            while k + run < length and buf[len(buf) - dist] == want[p + run - c['out']]:
                buf.append(buf[len(buf) - dist])
                run += 1
            if run == 0:
                lit(p)
                k += 1
                continue
            if run >= min_len and coder.can_match(run, dist):
                res.append(('match', p, run, dist))
            else:
                for q in range(run):            # bytes already in buf and equal to want
                    b = want[p + q - c['out']]
                    if not coder.can_lit(b):
                        raise ValueError(f'no literal code for {b:#04x} at {p + q:#x}')
                    res.append(('lit', p + q, b))
            k += run
    if bytes(buf[h:]) != bytes(want):
        raise ValueError('re-encode did not reproduce target')
    return res


def materialize(toks, output_with_history, hist_len, c, edits, coder, min_len):
    """Turn 'expand' markers into literal/match pieces; needs the decoded bytes."""
    base = c['out'] - hist_len
    res = []
    for t in toks:
        if t[0] != 'expand':
            res.append(t)
            continue
        _, start, length, dist = t[:4]
        i = start
        end = start + length
        while i < end:
            if i in edits:
                res.append(('lit', i, edits[i]))
                i += 1
                continue
            j = i
            while j < end and j not in edits:
                j += 1
            run = j - i
            if run >= min_len and coder.can_match(run, dist):
                res.append(('match', i, run, dist))
            else:
                for p in range(i, j):
                    res.append(('lit', p, output_with_history[p - base]))
            i = j
    return res
