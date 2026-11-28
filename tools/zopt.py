"""!! DANGER: this encoder bricked a camera (stage 3e). A whole-chunk re-parse made fw5 chunk 232
~2 kbit shorter than stock while its stored size stayed the same. Most likely cause (see
docs/POSTMORTEM_stage3e_brick.md): the boot-time inflater expects
    stored_payload_bytes*8 == roundup(bits_used + 65, 1024)
(holds for all 787 stock chunks). Any output of this module MUST satisfy that rule
(tools/check_image.py checks it). Kept for the record and as a building block, not for use as-is.

Optimal-parse re-encoder for P600 Zoran-DEFLATE chunks, using the chunk's OWN Huffman tables.

zrecode.py edits a chunk by local token surgery, which only works for a few changed bytes.
This module re-tokenises a whole chunk from scratch (any target bytes) with a minimum-bit
parse, still emitting only codes that already exist in that chunk's literal/length and
distance tables. Table bytes, chunk header, stored size and section layout never change, so
the hardware sees exactly the same table data it already decodes on the camera; only the
payload bit string differs.

    toks, nbits = optimal_tokens(chunk, sec, history, target, hints=stock_tokens)
    bits = zr.encode_tokens(chunk, sec, toks)        # same bit writer as zrecode

Rules kept deliberately conservative:
  * length 258 is only ever sent with a code whose range ends at 258 (never "227 + 31"),
  * matches never reach before the 32 KiB window or before the start of the history.
"""
import zrecode as zr

WINDOW = 32768
MAXLEN = 258
CHAIN = 96            # candidate positions examined per input position


def _cost_tables(coder):
    lit = {v: len(p) for v, p in coder.lit.items()}
    lcost, lcode = [None] * (MAXLEN + 1), [None] * (MAXLEN + 1)
    for base, extra, prefix in coder.lens:
        top = base + (1 << extra) - 1
        if base <= 227 and top >= 258 and extra:
            top = 257                                    # avoid the non-standard 227+31 form
        for L in range(base, min(top, MAXLEN) + 1):
            c = len(prefix) + extra
            if lcost[L] is None or c < lcost[L]:
                lcost[L] = c
                lcode[L] = prefix + (format(L - base, f'0{extra}b') if extra else '')
    dcost, dcode = [None] * (WINDOW + 1), [None] * (WINDOW + 1)
    for base, extra, prefix in coder.dist:
        for d in range(base, min(base + (1 << extra) - 1, WINDOW) + 1):
            c = len(prefix) + extra
            if dcost[d] is None or c < dcost[d]:
                dcost[d] = c
                dcode[d] = prefix + (format(d - base, f'0{extra}b') if extra else '')
    return lit, lcost, lcode, dcost, dcode


def _match_len(buf, i, j, limit):
    """Length of the common prefix of buf[i:] and buf[j:] (j < i), capped at limit."""
    if buf[i:i + limit] == buf[j:j + limit]:
        return limit
    lo, hi = 0, limit                                   # binary search on slice equality
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if buf[i:i + mid] == buf[j:j + mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


def optimal_tokens(c, sec, history, target, hints=()):
    """hints: tokens of the chunk's original stream (zr.decode_tokens). Every original match
    that still copies correctly in the new buffer is offered as an extra edge, so the result
    is never larger than the original parse when the content is unchanged."""
    coder = zr.Coder(c, sec)
    lit, lcost, lcode, dcost, dcode = _cost_tables(coder)
    minlen = min(L for L in range(MAXLEN + 1) if lcost[L] is not None)
    for b in set(target):
        if b not in lit:
            raise ValueError(f'chunk has no literal code for {b:#04x}')
    history = bytes(history[-WINDOW:])
    buf = history + bytes(target)
    H, n = len(history), len(target)
    head = {}
    prev = [-1] * len(buf)

    def insert(k):
        if k + 3 <= len(buf):
            key = buf[k:k + 3]
            prev[k] = head.get(key, -1)
            head[key] = k

    for k in range(H):
        insert(k)
    hint_at = {}
    for t in hints:
        if t[0] == 'match':
            hint_at.setdefault(t[1] - c['out'], []).append((t[2], t[3]))
    INF = float('inf')
    best = [INF] * (n + 1)
    best[0] = 0
    back = [None] * (n + 1)
    for p in range(n):
        i = H + p
        bp = best[p]
        # literal edge
        cst = bp + lit[buf[i]]
        if cst < best[p + 1]:
            best[p + 1] = cst
            back[p + 1] = ('lit', p)
        # match edges: nearest candidate achieving each length
        limit = min(MAXLEN, n - p)
        if limit >= minlen:
            j = head.get(buf[i:i + 3], -1)
            got = minlen - 1
            steps = 0
            while j >= 0 and i - j <= WINDOW and steps < CHAIN:
                steps += 1
                L = _match_len(buf, i, j, limit)
                if L > got:
                    d = i - j
                    dc = dcost[d]
                    if dc is not None:
                        for LL in range(got + 1, L + 1):
                            lc = lcost[LL]
                            if lc is None:
                                continue
                            cst = bp + lc + dc
                            if cst < best[p + LL]:
                                best[p + LL] = cst
                                back[p + LL] = ('match', p, LL, d)
                        got = L
                        if L == limit:
                            break
                j = prev[j]
            for L0, d in hint_at.get(p, ()):
                if d > i or dcost[d] is None:
                    continue
                L = _match_len(buf, i, i - d, min(L0, limit))
                for LL in range(minlen, L + 1):
                    lc = lcost[LL]
                    if lc is None:
                        continue
                    cst = bp + lc + dcost[d]
                    if cst < best[p + LL]:
                        best[p + LL] = cst
                        back[p + LL] = ('match', p, LL, d)
        insert(i)
    toks, q = [], n
    while q > 0:
        t = back[q]
        if t[0] == 'lit':
            toks.append(('lit', c['out'] + t[1], buf[H + t[1]], coder.lit[buf[H + t[1]]]))
            q = t[1]
        else:
            _, p, L, d = t
            toks.append(('match', c['out'] + p, L, d, lcode[L] + dcode[d]))
            q = p
    toks.reverse()
    return toks, best[n] + len(coder.eob())
