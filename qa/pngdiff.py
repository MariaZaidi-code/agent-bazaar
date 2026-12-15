"""Compare two PNG screenshots without third-party libraries (PNG: 8-bit RGBA/RGB)."""

from __future__ import annotations

import struct
import sys
import zlib


def decode(path: str) -> tuple[int, int, int, bytes]:
    raw = open(path, "rb").read()
    pos = 8
    width = height = depth = color = 0
    idat = b""
    while pos < len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        kind = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", data[:10])
        elif kind == b"IDAT":
            idat += data
        elif kind == b"IEND":
            break
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color]
    stride = width * channels
    pixels = zlib.decompress(idat)
    out = bytearray(stride * height)
    prev = bytearray(stride)
    offset = 0
    for row in range(height):
        filt = pixels[offset]
        offset += 1
        line = bytearray(pixels[offset : offset + stride])
        offset += stride
        if filt == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        out[row * stride : (row + 1) * stride] = line
        prev = line
    return width, height, channels, bytes(out)


def compare(first: str, second: str, threshold: int = 12) -> dict[str, object]:
    w1, h1, c1, a = decode(first)
    w2, h2, c2, b = decode(second)
    if (w1, h1) != (w2, h2) or c1 != c2:
        return {"error": "size mismatch", "first": (w1, h1, c1), "second": (w2, h2, c2)}
    changed = 0
    min_x, min_y, max_x, max_y = w1, h1, -1, -1
    step = c1
    for y in range(h1):
        row = y * w1 * step
        for x in range(w1):
            i = row + x * step
            if max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])) > threshold:
                changed += 1
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    total = w1 * h1
    return {
        "size": (w1, h1),
        "changed_pixels": changed,
        "changed_percent": round(100 * changed / total, 3),
        "bbox": None if max_x < 0 else (min_x, min_y, max_x, max_y),
    }


if __name__ == "__main__":
    print(compare(sys.argv[1], sys.argv[2]))
