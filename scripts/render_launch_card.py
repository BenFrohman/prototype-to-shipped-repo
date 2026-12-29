#!/usr/bin/env python3
"""Render a monochrome launch card straight from a verification results JSON.

Usage:
  python3 scripts/render_launch_card.py results/verification.json results/launch_card.png

The JSON is produced by scripts/collect_results.py from real runs. Every number
on the card is read from the JSON; nothing is typed into the image by hand.
Requires Pillow only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (0x08, 0x09, 0x0B)
WHITE = (0xF4, 0xF6, 0xF8)
CHROME = (0xA6, 0xB0, 0xBD)
EMERALD_HI = (0x34, 0xD3, 0x99)
SLATE = (0x1E, 0x23, 0x2B)
PANEL = (0x0E, 0x10, 0x14)
MUTED = (0x7C, 0x86, 0x93)

G = "/usr/share/fonts/truetype/sand-box/google/"


def font(path, size, weight):
    f = ImageFont.truetype(G + path, size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def render(data: dict, out: Path, w=1200, h=760):
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([16, 16, w - 17, h - 17], outline=SLATE, width=2)
    for (cx, cy, sx, sy) in [(16, 16, 1, 1), (w - 17, 16, -1, 1), (16, h - 17, 1, -1), (w - 17, h - 17, -1, -1)]:
        d.line([(cx, cy), (cx + 26 * sx, cy)], fill=EMERALD_HI, width=3)
        d.line([(cx, cy), (cx, cy + 26 * sy)], fill=EMERALD_HI, width=3)
    fm = font("JetBrains Mono/JetBrainsMono-VariableFont_wght.ttf", 20, "Medium")
    d.text((56, 48), data.get("series", "GBS PLAYBOOK 02 // SVEN"), font=fm, fill=CHROME)
    tag = "LAUNCH CARD"
    d.text((w - 56 - d.textlength(tag, font=fm), 48), tag, font=fm, fill=MUTED)
    d.line([(56, 90), (w - 56, 90)], fill=SLATE, width=2)

    d.text((52, 112), data["project"].upper(), font=font("Space Grotesk/SpaceGrotesk-VariableFont_wght.ttf", 64, "Bold"), fill=WHITE)
    d.text((56, 196), data.get("tagline", ""), font=font("Inter/Inter-VariableFont_opsz,wght.ttf", 26, "Regular"), fill=CHROME)

    metrics = data["metrics"]
    n = len(metrics)
    gap = 20
    bw = (w - 112 - gap * (n - 1)) / n
    top, bh = 268, 250
    for i, m in enumerate(metrics):
        x = 56 + i * (bw + gap)
        d.rounded_rectangle([x, top, x + bw, top + bh], radius=16, fill=PANEL, outline=SLATE, width=2)
        val = str(m["value"])
        size = 84 if len(val) <= 5 else 64
        d.text((x + bw / 2, top + 100), val, font=font("Space Grotesk/SpaceGrotesk-VariableFont_wght.ttf", size, "Bold"),
               fill=WHITE, anchor="mm")
        d.text((x + bw / 2, top + 180), m["label"].upper(), font=fm, fill=CHROME, anchor="mm")
        if m.get("detail"):
            size_detail = 17
            detail_font = font("JetBrains Mono/JetBrainsMono-VariableFont_wght.ttf", size_detail, "Regular")
            while size_detail > 10 and d.textlength(m["detail"], font=detail_font) > bw - 20:
                size_detail -= 1
                detail_font = font("JetBrains Mono/JetBrainsMono-VariableFont_wght.ttf", size_detail, "Regular")
            d.text((x + bw / 2, top + 214), m["detail"], font=detail_font,
                   fill=MUTED, anchor="mm")

    y = top + bh + 44
    fs = font("JetBrains Mono/JetBrainsMono-VariableFont_wght.ttf", 19, "Regular")
    for line in data.get("footnotes", []):
        d.text((56, y), line, font=fs, fill=MUTED)
        y += 30
    d.line([(56, h - 78), (w - 56, h - 78)], fill=SLATE, width=2)
    d.text((56, h - 60), data.get("license", "MIT License"), font=fm, fill=CHROME)
    right = "GBS // SVEN"
    d.text((w - 56 - d.textlength(right, font=fm), h - 60), right, font=fm, fill=CHROME)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    print(f"wrote {out} ({w}x{h}) from {len(metrics)} metrics")


if __name__ == "__main__":
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "results/verification.json")
    dst = Path(sys.argv[2] if len(sys.argv) > 2 else "results/launch_card.png")
    render(json.loads(src.read_text()), dst)
