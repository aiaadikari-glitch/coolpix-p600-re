#!/usr/bin/env python3
"""Offline Nikon COOLPIX P600 v1.2 Zcam Inflater. Python 3, standard library only."""

import argparse
import hashlib
import struct
from pathlib import Path

# Compressed file offset, stored length, expanded length, load address.
SECTIONS = (
    (0x3C0364, 0x264140, 0x426C00, 0x842B5B00),
    (0x6244F8, 0x25AA88, 0x458600, 0x846DC780),
    (0x87EFD4, 0x0B39F0, 0x101500, 0x84B34E00),
)
HEADER = struct.Struct("<IIIHH")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def split_header(header):
    kind, expanded, stored, lit_size, dist_size = HEADER.unpack(header)
    require(kind == 2, "expected type 2")
    require(expanded > 0 and stored > 0, "empty chunk")
    for size in (lit_size, dist_size):
        require(0 < size <= 2048 and size % 4 == 0, "invalid table size")
    return expanded, stored, lit_size, dist_size


def normalize_section(image, start, size):
    """Undo any residual per-64-KiB XOR in the project's decrypted input."""
    end = start + size
    require(end <= len(image), "section extends beyond firmware")
    masks = {}
    pos = start
    while pos < end:
        require(pos + HEADER.size <= end, "truncated header")
        block = pos >> 16
        # All headers in the supported v1.2 image fit within a cipher block.
        require((pos + HEADER.size - 1) >> 16 == block, "header crosses XOR boundary")
        mask = image[pos] ^ 2
        require(masks.setdefault(block, mask) == mask, "inconsistent block XOR")
        header = bytes(b ^ mask for b in image[pos:pos + HEADER.size])
        _, stored, lit_size, dist_size = split_header(header)
        pos += HEADER.size + lit_size + dist_size + stored
    require(pos == end, "chunk framing overshoots section")
    result = bytearray(image[start:end])
    for block in range(start >> 16, ((end - 1) >> 16) + 1):
        require(block in masks, "no chunk header to establish block XOR")
        mask = masks[block]
        if mask:
            lo = max(start, block << 16) - start
            hi = min(end, (block + 1) << 16) - start
            result[lo:hi] = bytes(b ^ mask for b in result[lo:hi])
    return result, masks


def codebook(table_bytes):
    """Expand the accelerator's lookup records into (prefix string -> leaf)."""
    table = [word for (word,) in struct.iter_unpack("<I", table_bytes)]
    result = {}

    def visit(index, prefix):
        require(index < len(table) and len(prefix) <= 15, "invalid lookup path")
        word = table[index]
        tag = word & 3
        value = (word >> 2) & 511
        width = (word >> 11) & 15
        high = word >> 15
        if tag == 3:
            require(prefix and prefix not in result, "duplicate or empty code")
            result[prefix] = (value, width)
        elif tag == 1:
            # Two runs, ordered short to long. At the cap there is no terminator.
            require(0 < width <= 15 and 0 < high <= 15, "invalid run cap")
            for n in range(1, width + 1):
                visit(value + n, prefix + "0" * n + ("1" if n < width else ""))
            for n in range(1, high + 1):
                visit(value + width + n, prefix + "1" * n + ("0" if n < high else ""))
        elif tag == 0:
            require(0 < high <= width and value + (1 << width) <= len(table),
                    "invalid indexed subtable")
            k = 0
            while k < 1 << width:
                child = table[value + k]
                used = width
                if child & 3 == 3:
                    extra = (child >> 12) & 7
                    used = high + (child >> 15) - extra
                require(0 < used <= width, "invalid leaf consumption")
                copies = 1 << (width - used)
                require(k % copies == 0 and
                        all(table[value + j] == child for j in range(k, k + copies)),
                        "invalid replicated lookup slots")
                visit(value + k, prefix + format(k, f"0{width}b")[:used])
                k += copies
        else:
            raise ValueError("unknown lookup record tag 2")

    visit(0, "")
    return result


class Lookup:
    def __init__(self, table_bytes):
        entries = codebook(table_bytes)
        self.width = max(map(len, entries))
        self.slots = [None] * (1 << self.width)
        for prefix, (value, field) in entries.items():
            length = len(prefix)
            count = 1 << (self.width - length)
            base = int(prefix, 2) * count
            require(self.slots[base:base + count] == [None] * count, "overlapping codes")
            self.slots[base:base + count] = [(value, field, length)] * count
        require(None not in self.slots, "incomplete codebook")


class Bits:
    def __init__(self, payload):
        self.end = len(payload) * 8
        # Sentinel bytes enable lookahead. Actual consumption is bounded by end.
        self.data = bytes(payload) + b"\0\0\0"
        self.pos = 0

    def peek(self, n):
        i, skip = divmod(self.pos, 8)
        word = (self.data[i] << 16) | (self.data[i + 1] << 8) | self.data[i + 2]
        return (word >> (24 - skip - n)) & ((1 << n) - 1)

    def consume(self, n):
        self.pos += n
        require(self.pos <= self.end, "truncated payload")

    def take(self, n):
        value = self.peek(n)
        self.consume(n)
        return value

    def symbol(self, lookup):
        value, field, length = lookup.slots[self.peek(lookup.width)]
        self.consume(length)
        return value, field


def decode_payload(payload, lit_table, dist_table, expected, history=b""):
    literals = Lookup(lit_table)
    distances = Lookup(dist_table)
    bits = Bits(payload)
    out = bytearray(history)
    limit = len(history) + expected
    while True:
        value, field = bits.symbol(literals)
        if field == 0:
            if value == 256:
                break
            require(value < 256 and len(out) < limit, "literal exceeds bounds")
            out.append(value)
            continue
        require(field in (1, 3, 5, 7, 9, 11) and 3 <= value <= 258, "invalid length")
        length = value + bits.take(field >> 1)
        dist_code, field = bits.symbol(distances)
        require(field == 0 and (dist_code < 4 or (dist_code <= 55 and dist_code % 4 >= 2)),
                "invalid distance class")
        extra = dist_code >> 2
        base = dist_code + 1 if dist_code < 2 else 1 + ((2 + (dist_code & 1)) << extra)
        distance = base + bits.take(extra)
        require(distance <= len(out) and len(out) + length <= limit, "match exceeds bounds")
        # Repeating the seed implements overlapping backwards copies.
        begin = len(out) - distance
        seed = out[begin:begin + min(length, distance)]
        out.extend((seed * ((length + len(seed) - 1) // len(seed)))[:length])
    require(len(out) == limit, "end symbol at incorrect output size")
    return out[len(history):], bits.pos


def decode_section(section, expected):
    """Decode an unmasked PT_LOAD blob. Return the bytes and chunk count."""
    pos = 0
    count = 0
    result = bytearray()
    while pos < len(section):
        try:
            expanded, stored, lit_size, dist_size = split_header(section[pos:pos + HEADER.size])
            lit = pos + HEADER.size
            dist = lit + lit_size
            payload = dist + dist_size
            end = payload + stored
            require(end <= len(section) and len(result) + expanded <= expected,
                    "declared chunk exceeds section")
            output, _ = decode_payload(section[payload:end], section[lit:dist],
                                       section[dist:payload], expanded, result[-32768:])
        except (ValueError, struct.error) as error:
            raise ValueError(f"chunk {count} at section offset {pos:#x}: {error}") from error
        result.extend(output)
        count += 1
        pos = end
    require(len(result) == expected, "incorrect section output size")
    return result, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path, help="project's decrypted P600 v1.2 firmware")
    parser.add_argument("output_dir", type=Path, help="destination for three flat binary images")
    args = parser.parse_args()
    image = args.firmware.read_bytes()
    outputs = {}
    for i, (start, size, expected, va) in enumerate(SECTIONS, 1):
        section, masks = normalize_section(image, start, size)
        output, chunks = decode_section(section, expected)
        name = f"zcam_section_{i}.bin"
        outputs[name] = output
        print(f"{name}  VA {va:#x}  {chunks} chunks  {len(output):#x} bytes  "
              f"sha256 {hashlib.sha256(output).hexdigest()}")
        for block, mask in masks.items():
            if mask:
                print(f"  input block {block << 16:#08x}  XOR {mask:#04x}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, output in outputs.items():
        (args.output_dir / name).write_bytes(output)


if __name__ == "__main__":
    main()
