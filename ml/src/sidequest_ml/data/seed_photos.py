# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Placeholder photos for the mock seed content.

The mockup draws photos as CSS gradients (`SCENES` in design/mockup/Ticket.dc.html). This writes
one 512×512 PNG per scene, using each scene's base colors, to supabase/seed/scenes/seed/<name>.png.
config.toml uploads that folder to the quest-photos and log-photos buckets, so seed rows can point
at `seed/<name>.png`. Pure standard library (zlib), no Pillow needed.

    python -m sidequest_ml.data.seed_photos"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from ..config import SEED_DIR

OUT = SEED_DIR / "scenes" / "seed"
SIZE = 512

# kind "v" = vertical gradient through the stops; "d" = diagonal; "s" = vertical stripes.
SCENES: dict[str, tuple[str, list[str]]] = {
    "trail": ("v", ["#CFE3F5", "#93C47D", "#5E9A55"]),
    "murals": ("s", ["#E85D75", "#F6C94C", "#4FA3D9", "#7B5CC4", "#3FB58E"]),
    "studio": ("d", ["#9B7462", "#3F2E3B"]),
    "hwachae": ("v", ["#FDE7EA", "#F5B6C0"]),
    "sunset": ("v", ["#F7B26F", "#C0618C", "#6A4A9E"]),
    "plaque": ("v", ["#A0613F", "#6B3A27"]),
    "tacos": ("v", ["#F4E3C8", "#E2C79E"]),
    "pottery": ("v", ["#D9D2C7", "#B8AFA2"]),
    "film": ("d", ["#7B5CC4", "#E85D75"]),
    "books": ("s", ["#7B5CC4", "#E85D75", "#F6C94C", "#3FB58E", "#4FA3D9", "#C98A63", "#4E387E"]),
    "bleachers": ("v", ["#F6A86B", "#B35C8C"]),
    "gardens": ("v", ["#F7C08A", "#E9A0B3", "#6FA85C"]),
    "popsicle": ("v", ["#CDEBF5", "#9FD3E6"]),
    "bike": ("v", ["#D8ECF7", "#BFE0C8", "#7FB36A"]),
}


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _lerp_stops(stops: list[tuple[int, int, int]], t: float) -> tuple[int, int, int]:
    if len(stops) == 1:
        return stops[0]
    x = t * (len(stops) - 1)
    i = min(int(x), len(stops) - 2)
    f = x - i
    a, b = stops[i], stops[i + 1]
    return tuple(round(a[k] + (b[k] - a[k]) * f) for k in range(3))


def render(kind: str, colors: list[str], size: int = SIZE) -> bytes:
    stops = [_rgb(c) for c in colors]
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG filter type: none
        for x in range(size):
            if kind == "s":
                c = stops[min(x * len(stops) // size, len(stops) - 1)]
            elif kind == "d":
                c = _lerp_stops(stops, (x + y) / (2 * (size - 1)))
            else:
                c = _lerp_stops(stops, y / (size - 1))
            rows += bytes(c)
    return _png(size, size, bytes(rows))


def _png(w: int, h: int, raw: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit RGB
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def main(out: Path = OUT) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, (kind, colors) in SCENES.items():
        (out / f"{name}.png").write_bytes(render(kind, colors))
    print(f"wrote {len(SCENES)} scenes to {out}")


if __name__ == "__main__":
    main()
