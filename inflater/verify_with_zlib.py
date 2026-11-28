#!/usr/bin/env python3
"""Reframe P600 chunks as RFC 1951 dynamic blocks and verify with stock zlib."""

import argparse
import zlib
from pathlib import Path

from p600_inflate import HEADER, SECTIONS, codebook, normalize_section, require, split_header


LENGTH_BASES = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
                35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258)
REVERSE_BYTE = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def little_bits(value, width):
    return format(value, f"0{width}b")[::-1]


def canonical_lengths(book, size, distance=False):
    """Independently check that ordinary DEFLATE canonical ordering fits the recovered prefixes."""
    lengths = [0] * size
    entries = []
    for prefix, (value, field) in book.items():
        if distance:
            symbol = 2 * (value >> 2) + (value & 3)
        else:
            symbol = 257 + LENGTH_BASES.index(value) if field else value
        require(lengths[symbol] == 0, "duplicate symbol")
        lengths[symbol] = len(prefix)
        entries.append((len(prefix), symbol, prefix))
    next_code = previous_width = 0
    for width, _, prefix in sorted(entries):
        next_code <<= width - previous_width
        require(int(prefix, 2) == next_code, "codes are not DEFLATE canonical")
        next_code += 1
        previous_width = width
    return lengths


def raw_block(payload, lit_table, dist_table):
    literals = codebook(lit_table)
    distances = codebook(dist_table)
    lengths = canonical_lengths(literals, 286) + canonical_lengths(distances, 30, True)
    # BFINAL=1, dynamic block, full lit/dist alphabets, 19 code-length entries.
    # Code-length symbols 0..15 have four-bit codes. No repeats are needed.
    order = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
    header = ("101" + little_bits(286 - 257, 5) + little_bits(30 - 1, 5) +
              little_bits(19 - 4, 4) + "".join(little_bits(4 if n <= 15 else 0, 3) for n in order) +
              "".join(format(n, "04b") for n in lengths))
    # Retain the existing literal/distance Huffman bits; reverse each numerical
    # extra field for RFC 1951. Stock zlib will perform all LZ window copies.
    source = "".join(format(b, "08b") for b in payload)
    parts = [header]
    pos = 0

    def symbol(book):
        nonlocal pos
        for width in range(1, 16):
            code = source[pos:pos + width]
            if len(code) == width and code in book:
                parts.append(code)
                pos += width
                return book[code]
        raise ValueError("missing prefix")

    def extra(width):
        nonlocal pos
        require(pos + width <= len(source), "truncated extra field")
        parts.append(source[pos:pos + width][::-1])
        pos += width

    while True:
        value, field = symbol(literals)
        if field:
            extra(field >> 1)
            value, _ = symbol(distances)
            extra(value >> 2)
        elif value == 256:
            break
    bit_string = "".join(parts)
    bit_string += "0" * (-len(bit_string) % 8)
    return int(bit_string, 2).to_bytes(len(bit_string) // 8, "big").translate(REVERSE_BYTE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("decoded_dir", type=Path, help="directory containing zcam_section_*.bin")
    args = parser.parse_args()
    image = args.firmware.read_bytes()
    for i, (start, size, expected, _) in enumerate(SECTIONS, 1):
        reference = (args.decoded_dir / f"zcam_section_{i}.bin").read_bytes()
        require(len(reference) == expected, "incorrect reference file size")
        section, _ = normalize_section(image, start, size)
        pos = offset = count = 0
        history = b""
        while pos < size:
            expanded, stored, lit_size, dist_size = split_header(section[pos:pos + HEADER.size])
            lit = pos + HEADER.size
            dist = lit + lit_size
            payload = dist + dist_size
            pos = payload + stored
            block = raw_block(section[payload:pos], section[lit:dist], section[dist:payload])
            decoder = zlib.decompressobj(wbits=-15, zdict=history)
            output = decoder.decompress(block) + decoder.flush()
            require(decoder.eof and not decoder.unused_data and len(output) == expanded,
                    f"section {i}, chunk {count}: zlib end or size mismatch")
            require(output == reference[offset:offset + expanded],
                    f"section {i}, chunk {count}: byte mismatch")
            history = (history + output)[-32768:]
            offset += expanded
            count += 1
        require(offset == expected, "section length mismatch")
        print(f"section {i}: zlib matched {count} chunks, {offset:#x} bytes")


if __name__ == "__main__":
    main()
