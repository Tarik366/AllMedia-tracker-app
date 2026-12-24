# -*- coding: utf-8 -*-
"""Sıfır dış bağımlılıkla Medya Günlüğü için çok çözünürlüklü Windows .ico üreticisi."""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_rgba_png(size: int, rgba_rows: list[bytes]) -> bytes:
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=9))
        + _png_chunk(b"IEND", b"")
    )


def _point_in_triangle(px: float, py: float, ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> bool:
    v0x, v0y = cx - ax, cy - ay
    v1x, v1y = bx - ax, by - ay
    v2x, v2y = px - ax, py - ay
    dot00 = v0x * v0x + v0y * v0y
    dot01 = v0x * v1x + v0y * v1y
    dot02 = v0x * v2x + v0y * v2y
    dot11 = v1x * v1x + v1y * v1y
    dot12 = v1x * v2x + v1y * v2y
    denom = dot00 * dot11 - dot01 * dot01
    if abs(denom) < 1e-9:
        return False
    u = (dot11 * dot02 - dot01 * dot12) / denom
    v = (dot00 * dot12 - dot01 * dot02) / denom
    return u >= 0.0 and v >= 0.0 and (u + v) <= 1.0


def _render_icon_png(size: int) -> bytes:
    rows: list[bytes] = []
    half = size / 2.0
    pad = size * 0.06
    rad = size * 0.24
    bx = half - pad - rad

    for y in range(size):
        row = bytearray(size * 4)
        ny = (y + 0.5) / size
        dy_c = abs((y + 0.5) - half) - bx
        for x in range(size):
            nx = (x + 0.5) / size
            dx_c = abs((x + 0.5) - half) - bx
            qx = max(dx_c, 0.0)
            qy = max(dy_c, 0.0)
            dist = math.hypot(qx, qy) + min(max(dx_c, dy_c), 0.0) - rad

            if dist > 1.0:
                continue

            alpha = max(0.0, min(1.0, 0.5 - dist))
            # Rich dark-studio indigo background with diagonal cyan->purple glow
            t = (nx * 0.65 + ny * 0.35)
            bg_r = 12 + 26 * t
            bg_g = 18 + 20 * (1.0 - t)
            bg_b = 34 + 44 * t

            # Glossy gradient border ring
            if -size * 0.075 < dist <= 0.6:
                ring_t = max(0.0, min(1.0, (nx + ny) * 0.5))
                r = 56 * (1.0 - ring_t) + 168 * ring_t
                g = 189 * (1.0 - ring_t) + 85 * ring_t
                b = 248 * (1.0 - ring_t) + 247 * ring_t
            else:
                r, g, b = bg_r, bg_g, bg_b
                # Subtle top specular sheen
                if ny < 0.45:
                    sheen = (0.45 - ny) * 0.35
                    r += 90 * sheen
                    g += 130 * sheen
                    b += 190 * sheen

            # Crisp central gradient play emblem + accent star dot
            in_play = _point_in_triangle(nx, ny, 0.36, 0.28, 0.36, 0.72, 0.73, 0.50)
            star_dist = math.hypot(nx - 0.72, ny - 0.28)
            if in_play:
                pt = max(0.0, min(1.0, (ny - 0.28) / 0.44))
                r = 248 * (1.0 - 0.12 * pt)
                g = 250 * (1.0 - 0.05 * pt)
                b = 255
            elif star_dist < 0.075:
                st = max(0.0, min(1.0, (0.075 - star_dist) / 0.02))
                r = r * (1.0 - st) + 250 * st
                g = g * (1.0 - st) + 204 * st
                b = b * (1.0 - st) + 21 * st

            idx = x * 4
            row[idx] = max(0, min(255, int(r)))
            row[idx + 1] = max(0, min(255, int(g)))
            row[idx + 2] = max(0, min(255, int(b)))
            row[idx + 3] = max(0, min(255, int(alpha * 255)))
        rows.append(bytes(row))
    return _encode_rgba_png(size, rows)


def generate_ico(output_path: Path) -> Path:
    sizes = [16, 32, 48, 64, 128, 256]
    pngs = [_render_icon_png(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = []
    for s, blob in zip(sizes, pngs):
        w_byte = 0 if s >= 256 else s
        h_byte = 0 if s >= 256 else s
        entries.append(struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(header + b"".join(entries) + b"".join(pngs))
    return output_path


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "MedyaGunlugu.ico"
    generate_ico(out)
    print(f"Icon generated: {out} ({out.stat().st_size} bytes)")
