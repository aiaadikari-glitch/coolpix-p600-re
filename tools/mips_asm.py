"""Tiny MIPS32 (little-endian) encoder for the handful of instructions the patches need.

asm(lines, origin) -> bytes.  Labels end with ':'.  Branch/jump targets may be labels or
absolute addresses (0x...).  Every branch/jump is followed by its delay slot as written:
nothing is reordered or inserted.  Supported: nop move lui addiu andi ori lw sw lh lhu sh
lb lbu sb beq bne beqz bnez j jal jr.
"""
import re
import struct

REGS = {n: i for i, n in enumerate(
    'zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra'.split())}
MEM = {'lw': 0x23, 'sw': 0x2b, 'lh': 0x21, 'lhu': 0x25, 'sh': 0x29, 'lb': 0x20, 'lbu': 0x24, 'sb': 0x28}
IMM = {'addiu': 0x09, 'andi': 0x0c, 'ori': 0x0d}


def _r(tok):
    tok = tok.strip().lstrip('$')
    if tok not in REGS:
        raise ValueError(f'bad register {tok!r}')
    return REGS[tok]


def _i(tok):
    return int(tok.strip(), 0)


def _split(line):
    line = line.split('#')[0].strip()
    if not line:
        return None, []
    op, _, rest = line.partition(' ')
    return op.lower(), [a.strip() for a in rest.split(',')] if rest.strip() else []


def asm(lines, origin):
    lines = [l for l in (x.split('#')[0].strip() for x in lines) if l]
    labels, pc = {}, origin
    for l in lines:
        if l.endswith(':'):
            labels[l[:-1]] = pc
        else:
            pc += 4
    out, pc = [], origin

    def target(t):
        return labels[t] if t in labels else _i(t)

    for l in lines:
        if l.endswith(':'):
            continue
        op, a = _split(l)
        if op == 'nop':
            w = 0
        elif op == 'move':
            w = (_r(a[1]) << 21) | (_r(a[0]) << 11) | 0x21          # addu rd, rs, $zero
        elif op == 'lui':
            w = (0x0f << 26) | (_r(a[0]) << 16) | (_i(a[1]) & 0xffff)
        elif op in IMM:
            v = _i(a[2])
            if op == 'addiu' and not -0x8000 <= v < 0x8000:
                raise ValueError(f'immediate out of range: {l}')
            if op != 'addiu' and not 0 <= v < 0x10000:
                raise ValueError(f'immediate out of range: {l}')
            w = (IMM[op] << 26) | (_r(a[1]) << 21) | (_r(a[0]) << 16) | (v & 0xffff)
        elif op in MEM:
            m = re.fullmatch(r'(-?\w+)\((\$?\w+)\)', a[1].replace(' ', ''))
            off = _i(m.group(1))
            if not -0x8000 <= off < 0x8000:
                raise ValueError(f'offset out of range: {l}')
            w = (MEM[op] << 26) | (_r(m.group(2)) << 21) | (_r(a[0]) << 16) | (off & 0xffff)
        elif op in ('beq', 'bne', 'beqz', 'bnez'):
            rs = _r(a[0])
            rt = _r(a[1]) if op in ('beq', 'bne') else 0
            t = target(a[-1])
            d = (t - (pc + 4)) >> 2
            if not -0x8000 <= d < 0x8000 or (t - (pc + 4)) & 3:
                raise ValueError(f'branch out of range: {l}')
            code = 4 if op in ('beq', 'beqz') else 5
            w = (code << 26) | (rs << 21) | (rt << 16) | (d & 0xffff)
        elif op in ('j', 'jal'):
            t = target(a[0])
            if (t & 0xf0000000) != ((pc + 4) & 0xf0000000) or t & 3:
                raise ValueError(f'jump out of segment: {l}')
            w = ((2 if op == 'j' else 3) << 26) | ((t >> 2) & 0x3ffffff)
        elif op == 'jr':
            w = (_r(a[0]) << 21) | 0x08
        else:
            raise ValueError(f'unsupported instruction: {l}')
        out.append(w)
        pc += 4
    return b''.join(struct.pack('<I', w) for w in out)


def _selftest():
    known = [   # (address, source, word) - words read from the stock v1.2 firmware (fw4)
        (0x84b88404, 'andi $t4, $s4, 0x400', 0x328c0400),
        (0x84b88408, 'beqz $t4, 0x84b884e0', 0x11800035),
        (0x84b8840c, 'addiu $a1, $t5, 0x7d78', 0x25a57d78),
        (0x84b88544, 'lui $a0, 0xc4a0', 0x3c04c4a0),
        (0x84b88550, 'addiu $a2, $zero, 0x9ec', 0x240609ec),
        (0x84b88554, 'move $a1, $zero', 0x00002821),
        (0x84b88558, 'jal 0x841f459c', 0x0d07d167),
        (0x84b88470, 'addiu $s0, $zero, -5', 0x2410fffb),
        (0x84b88bc8, 'jal 0x84b83d94', 0x0d2e0f65),
        (0x84000000, 'jr $ra', 0x03e00008),
    ]
    for va, src, want in known:
        got = struct.unpack('<I', asm([src], va))[0]
        assert got == want, f'{src}: {got:#010x} != {want:#010x}'


_selftest()
