#!/usr/bin/env python3
"""Render the 5-card GBK Playbook 02 // Kira visual deck (1600x1050 PNG).

Usage: python3 scripts/render_cards.py
Reads real results from results/verification.json and results/launch_card.png.
Requires Pillow only.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CARDS = ROOT / "cards"
PORTRAIT = Path("/workspace/ren-mascot/ren_concept_b_noir.png")
W, H = 1600, 1050
M = 88  # outer margin

BG = (0x08, 0x09, 0x0B)
WHITE = (0xF4, 0xF6, 0xF8)
CHROME = (0xA6, 0xB0, 0xBD)
SLATE = (0x1E, 0x23, 0x2B)
PANEL = (0x0D, 0x0F, 0x13)
MUTED = (0x7C, 0x86, 0x93)
DIM = (0x4A, 0x52, 0x5D)

G = "/usr/share/fonts/truetype/sand-box/google/"
F_DISPLAY = G + "Space Grotesk/SpaceGrotesk-VariableFont_wght.ttf"
F_BODY = G + "Inter/Inter-VariableFont_opsz,wght.ttf"
F_MONO = G + "JetBrains Mono/JetBrainsMono-VariableFont_wght.ttf"


def font(path, size, weight="Regular"):
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def disp(size, w="Bold"):
    return font(F_DISPLAY, size, w)


def body(size, w="Regular"):
    return font(F_BODY, size, w)


def mono(size, w="Regular"):
    return font(F_MONO, size, w)


def text_w(draw, s, f, tracking=0):
    if not tracking:
        return draw.textlength(s, font=f)
    return sum(draw.textlength(c, font=f) for c in s) + tracking * max(0, len(s) - 1)


def draw_tracked(draw, xy, s, f, fill, tracking=0, anchor_right=None):
    x, y = xy
    if anchor_right is not None:
        x = anchor_right - text_w(draw, s, f, tracking)
    for c in s:
        draw.text((x, y), c, font=f, fill=fill)
        x += draw.textlength(c, font=f) + tracking
    return x


def wrap(draw, s, f, max_w):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def base_canvas(grid=True):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    if grid:
        step = 50
        col = (0x0E, 0x10, 0x14)
        for x in range(0, W, step):
            d.line([(x, 0), (x, H)], fill=col, width=1)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=col, width=1)
    # frame
    d.rectangle([28, 28, W - 29, H - 29], outline=SLATE, width=2)
    for (cx, cy, sx, sy) in [(28, 28, 1, 1), (W - 29, 28, -1, 1), (28, H - 29, 1, -1), (W - 29, H - 29, -1, -1)]:
        d.line([(cx, cy), (cx + 26 * sx, cy)], fill=CHROME, width=3)
        d.line([(cx, cy), (cx, cy + 26 * sy)], fill=CHROME, width=3)
    return im, d


def header(d, right_label):
    f = mono(20, "Medium")
    draw_tracked(d, (M, 62), "GBK PLAYBOOK 02 // KIRA", f, CHROME, tracking=3)
    draw_tracked(d, (0, 62), right_label, f, MUTED, tracking=3, anchor_right=W - M)
    d.line([(M, 108), (W - M, 108)], fill=SLATE, width=2)


def footer(d, left="PROTOTYPE TO SHIPPED REPO  ·  MIT LICENSE", page=""):
    d.line([(M, H - 104), (W - M, H - 104)], fill=SLATE, width=2)
    f = mono(18, "Medium")
    draw_tracked(d, (M, H - 84), left, f, MUTED, tracking=2)
    draw_tracked(d, (0, H - 84), page or "GBK // KIRA", f, CHROME, tracking=2, anchor_right=W - M)


def portrait_layer(size):
    """Return (rgb, alpha) of the Kira portrait scaled to size, blacks matched to BG."""
    p = Image.open(PORTRAIT).convert("RGB").resize((size, size), Image.LANCZOS)
    a = np.asarray(p).astype(np.float32)
    lum = a.max(axis=2, keepdims=True)
    # lift the pure-black backdrop (#000000) to the card background (#08090B)
    lift = np.clip(1.0 - lum / 10.0, 0, 1)
    a = a + lift * (np.array(BG, dtype=np.float32) - a) * 0.0
    a = np.where(lift > 0.6, np.array(BG, dtype=np.float32), a)
    return a


def paste_portrait(im, size, x, y, fade_left=260, fade_bottom=160, fade_top=0, fade_right=0, opacity=1.0):
    a = portrait_layer(size)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    alpha = np.ones((size, size), dtype=np.float32)
    if fade_left:
        alpha *= np.clip(xx / fade_left, 0, 1) ** 1.3
    if fade_bottom:
        alpha *= np.clip((size - 1 - yy) / fade_bottom, 0, 1) ** 1.2
    if fade_top:
        alpha *= np.clip(yy / fade_top, 0, 1)
    if fade_right:
        alpha *= np.clip((size - 1 - xx) / fade_right, 0, 1)
    alpha *= opacity
    # clip to inside the frame
    base = np.asarray(im).astype(np.float32).copy()
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + size, W), min(y + size, H)
    sub_a = a[y0 - y:y1 - y, x0 - x:x1 - x]
    sub_m = alpha[y0 - y:y1 - y, x0 - x:x1 - x][..., None]
    base[y0:y1, x0:x1] = base[y0:y1, x0:x1] * (1 - sub_m) + sub_a * sub_m
    im.paste(Image.fromarray(base.clip(0, 255).astype(np.uint8)))


def rounded_panel(d, box, fill=PANEL, outline=SLATE, r=18, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def load_results():
    p = ROOT / "results" / "verification.json"
    return json.loads(p.read_text()) if p.exists() else {}


# --------------------------------------------------------------------------
def card_01():
    im, d = base_canvas()
    paste_portrait(im, 1000, W - 1000 + 10, 40, fade_left=330, fade_bottom=120, fade_top=30, fade_right=40)
    d = ImageDraw.Draw(im)
    # series pill
    f = mono(22, "Medium")
    label = "GBK PLAYBOOK 02 // KIRA"
    tw = text_w(d, label, f, 3)
    d.rounded_rectangle([M, 96, M + tw + 44, 146], radius=25, outline=CHROME, width=2)
    draw_tracked(d, (M + 22, 108), label, f, WHITE, tracking=3)

    d.text((M - 4, 236), "PROTOTYPE", font=disp(128, "Bold"), fill=WHITE)
    d.text((M - 4, 372), "TO SHIPPED", font=disp(128, "Bold"), fill=WHITE)
    # chrome-gradient feel on third line via chrome color
    d.text((M - 4, 508), "REPO", font=disp(128, "Bold"), fill=CHROME)

    d.line([(M, 690), (M + 120, 690)], fill=WHITE, width=4)
    sub = "Turn any local folder into a secret-scanned, CI-green, MIT GitHub release in one repeatable pass"
    fs = body(32, "Regular")
    y = 724
    for line in wrap(d, sub, fs, 760):
        d.text((M, y), line, font=fs, fill=CHROME)
        y += 46

    # bottom chips
    chips = ["5 PRE-SHIP GATES", "preship_audit.py", "DROP-IN GROK BOT SKILL", "MIT"]
    x = M
    fc = mono(19, "Medium")
    for c in chips:
        cw = d.textlength(c, font=fc)
        d.rounded_rectangle([x, 912, x + cw + 32, 954], radius=8, fill=PANEL, outline=SLATE, width=2)
        d.text((x + 16, 921), c, font=fc, fill=CHROME)
        x += cw + 32 + 14
    d.rectangle([28, 28, W - 29, H - 29], outline=SLATE, width=2)
    im.save(CARDS / "card_01_cover.png")


def section_title(d, num, title, y=140):
    d.text((M, y - 8), num, font=disp(64, "Bold"), fill=CHROME)
    nx = M + d.textlength(num, font=disp(64, "Bold")) + 28
    d.text((nx, y - 4), title, font=disp(60, "Bold"), fill=WHITE)
    return y + 92


def card_02():
    im, d = base_canvas()
    header(d, "PROTOTYPE → SHIPPED REPO")
    y0 = section_title(d, "01 /", "THE 5 PRE-SHIP GATES")
    gates = [
        ("Clean Tree & .gitignore Hygiene", "git repo initialized, working tree committed, and .env, caches, .venv, node_modules/ and build output ignored."),
        ("Zero-Secret History & Working-Tree Scan", "No xai-, sk-, ghp_, github_pat_, AWS or PEM keys, and no .env files, in files or in any past commit."),
        ("License & Reproducible Build/Tests", "MIT LICENSE present; the project's own build and test commands pass, with exact counts recorded."),
        ("Green CI Workflow First", ".github/workflows/*.yml checks out full history, runs the tests and the audit, and is green before launch."),
        ("Proof-Backed README & Launch Card", "Every number in the README and launch graphic is read from a results file produced by a real run."),
    ]
    top, bottom = y0 + 6, H - 128
    gap = 14
    rh = (bottom - top - gap * 4) / 5
    for i, (t, s) in enumerate(gates):
        y = top + i * (rh + gap)
        rounded_panel(d, [M, y, W - M, y + rh], r=14)
        # number block
        d.rounded_rectangle([M + 16, y + 14, M + 16 + rh - 28, y + rh - 14], radius=10, fill=SLATE)
        n = f"0{i+1}"
        fn = mono(36, "Bold")
        bw = M + 16 + rh - 28
        d.text(((M + 16 + bw) / 2, y + rh / 2), n, font=fn, fill=WHITE, anchor="mm")
        tx = bw + 34
        d.text((tx, y + 18), t, font=disp(32, "Bold"), fill=WHITE)
        d.text((tx, y + 64), s, font=body(23), fill=CHROME)
        # gate status glyph
        gx = W - M - 56
        d.ellipse([gx - 18, y + rh / 2 - 18, gx + 18, y + rh / 2 + 18], outline=CHROME, width=2)
        d.line([(gx - 8, y + rh / 2), (gx - 2, y + rh / 2 + 7), (gx + 10, y + rh / 2 - 7)], fill=WHITE, width=3)
    footer(d, page="02 / 05")
    im.save(CARDS / "card_02_gates.png")


def card_03():
    im, d = base_canvas()
    header(d, "PROTOTYPE → SHIPPED REPO")
    y0 = section_title(d, "02 /", "SECRET & ARTIFACT HYGIENE")
    top, bot = y0 + 4, H - 128
    midx = M + 560
    # left column: what leaks
    rounded_panel(d, [M, top, midx - 24, bot])
    d.text((M + 32, top + 26), "WHAT LEAKS MOST OFTEN", font=mono(20, "Bold"), fill=CHROME)
    leaks = [
        (".env files", "committed, or left untracked but not ignored"),
        ("API keys in source", "xai-  ·  sk-  ·  ghp_  ·  github_pat_"),
        ("Cloud & SSH keys", "AWS AKIA… IDs, PEM private keys"),
        ("Secrets in history", "deleted from HEAD, still in old commits"),
        ("Local toolchains", ".toolchains/, vendored compilers"),
        ("Build caches & envs", "target/, __pycache__/, .venv/, node_modules/"),
        ("Compiled binaries", "*.wasm, *.so, *.pyc, large files > 5 MiB"),
    ]
    y = top + 78
    step = (bot - 24 - y) / len(leaks)
    for i, (t, s) in enumerate(leaks):
        yy = y + i * step
        d.rectangle([M + 32, yy + 8, M + 44, yy + 20], fill=WHITE)
        d.text((M + 62, yy - 4), t, font=disp(27, "Bold"), fill=WHITE)
        d.text((M + 62, yy + 32), s, font=body(21), fill=CHROME)

    # right column: terminal
    rounded_panel(d, [midx, top, W - M, bot], fill=(0x0A, 0x0B, 0x0E))
    d.rounded_rectangle([midx, top, W - M, top + 50], radius=18, fill=SLATE)
    d.rectangle([midx, top + 30, W - M, top + 50], fill=SLATE)
    for k in range(3):
        cx = midx + 28 + k * 24
        d.ellipse([cx - 7, top + 18, cx + 7, top + 32], outline=CHROME, width=2)
    d.text(((midx + W - M) / 2, top + 25), "preship_audit.py — dirty demo repo", font=mono(18, "Medium"), fill=CHROME, anchor="mm")

    demo = ROOT / "results" / "demo_dirty_audit.txt"
    lines = demo.read_text().rstrip("\n").splitlines() if demo.exists() else []
    fm = mono(17)
    y = top + 72
    lh = 25
    for ln in lines:
        col = CHROME
        s = ln
        if ln.startswith("[PASS]"):
            d.text((midx + 28, y), "[PASS]", font=mono(17, "Bold"), fill=WHITE)
            d.text((midx + 28 + d.textlength("[PASS] ", font=fm), y), ln[7:], font=fm, fill=CHROME)
        elif ln.startswith("[FAIL]"):
            d.text((midx + 28, y), "[FAIL]", font=mono(17, "Bold"), fill=BG)
            fw = d.textlength("[FAIL]", font=mono(17, "Bold"))
            d.rectangle([midx + 24, y - 2, midx + 32 + fw, y + 22], fill=WHITE)
            d.text((midx + 28, y), "[FAIL]", font=mono(17, "Bold"), fill=BG)
            d.text((midx + 28 + d.textlength("[FAIL] ", font=fm), y), ln[7:], font=fm, fill=WHITE)
        elif ln.startswith("[WARN]"):
            d.text((midx + 28, y), ln, font=fm, fill=MUTED)
        elif ln.strip().startswith("FAIL"):
            d.text((midx + 28, y), ln, font=fm, fill=WHITE)
        elif ln.startswith("RESULT"):
            d.text((midx + 28, y), ln, font=mono(17, "Bold"), fill=WHITE)
        elif ln.startswith("PRE-SHIP"):
            d.text((midx + 28, y), "$ python3 scripts/preship_audit.py ./demo-dirty", font=mono(17, "Bold"), fill=WHITE)
        else:
            d.text((midx + 28, y), ln, font=fm, fill=MUTED if ln.startswith("git repo") else DIM)
        y += lh
    footer(d, page="03 / 05")
    im.save(CARDS / "card_03_secrets.png")


def card_04():
    im, d = base_canvas()
    header(d, "PROTOTYPE → SHIPPED REPO")
    y0 = section_title(d, "03 /", "GREEN CI + REAL NUMBERS")
    top, bot = y0 + 4, H - 128
    left_w = 640
    # left: CI template excerpt
    rounded_panel(d, [M, top, M + left_w, bot], fill=(0x0A, 0x0B, 0x0E))
    d.text((M + 28, top + 22), "templates/ci-minimal.yml", font=mono(19, "Bold"), fill=CHROME)
    d.line([(M + 28, top + 58), (M + left_w - 28, top + 58)], fill=SLATE, width=2)
    ci = (ROOT / "templates" / "ci-minimal.yml").read_text().splitlines()
    keep = [l for l in ci if l.strip() and not l.strip().startswith("- name: Check") and "fetch-depth" not in l
            and not l.strip().startswith("with:") and "upload-artifact" not in l and "path:" not in l
            and not l.strip().startswith("if:") and "name: preship" not in l and "name: Upload" not in l]
    fm = mono(18)
    y = top + 74
    for ln in keep[:22]:
        indent = len(ln) - len(ln.lstrip(" "))
        col = WHITE if indent <= 2 and not ln.strip().startswith("-") else CHROME
        if ln.strip().startswith("#"):
            col = DIM
        d.text((M + 28, y), ln.replace("  ", "  "), font=fm, fill=col)
        y += 25
    # steps under code
    y += 10
    d.line([(M + 28, y), (M + left_w - 28, y)], fill=SLATE, width=2)
    y += 16
    for s in ["Deterministic capture: tests, audit and", "benchmarks write JSON; nothing hand-typed."]:
        d.text((M + 28, y), s, font=body(21), fill=CHROME)
        y += 30

    # right: launch card rendered from JSON
    rx = M + left_w + 28
    d.text((rx, top - 2), "LAUNCH CARD ← results/verification.json", font=mono(19, "Bold"), fill=CHROME)
    lc = ROOT / "results" / "launch_card.png"
    if lc.exists():
        img = Image.open(lc).convert("RGB")
        tw = W - M - rx
        th = int(img.height * tw / img.width)
        img = img.resize((tw, th), Image.LANCZOS)
        avail = bot - (top + 36)
        if th > avail:
            th2 = avail
            tw2 = int(img.width * th2 / th)
            img = Image.open(lc).convert("RGB").resize((tw2, th2), Image.LANCZOS)
            rx2 = rx + (tw - tw2) // 2
        else:
            rx2 = rx
        yy = top + 36
        im.paste(img, (int(rx2), int(yy)))
        d.rectangle([rx2, yy, rx2 + img.width - 1, yy + img.height - 1], outline=SLATE, width=2)
    footer(d, page="04 / 05")
    im.save(CARDS / "card_04_ci_bench.png")


def card_05():
    im, d = base_canvas()
    header(d, "PROTOTYPE → SHIPPED REPO")
    y0 = section_title(d, "04 /", "DROP-IN GROK BOT SKILL")
    top = y0 + 4
    # terminal block
    rounded_panel(d, [M, top, W - M, top + 372], fill=(0x0A, 0x0B, 0x0E))
    d.text((M + 30, top + 22), "RUN THE PRE-SHIP AUDIT ON ANY REPO", font=mono(19, "Bold"), fill=CHROME)
    cmds = [
        ("$ ", "git clone <repo-url> prototype-to-shipped-repo"),
        ("$ ", "python3 prototype-to-shipped-repo/scripts/preship_audit.py /path/to/your-repo"),
        ("$ ", "python3 prototype-to-shipped-repo/scripts/preship_audit.py . --json"),
        ("# ", "exit 0 = clean   ·   exit 1 = findings   ·   exit 2 = bad target"),
        ("$ ", "python3 -m unittest discover -s prototype-to-shipped-repo/tests -v"),
    ]
    fm = mono(23)
    y = top + 70
    for p, c in cmds:
        d.text((M + 30, y), p, font=mono(23, "Bold"), fill=WHITE if p == "$ " else DIM)
        d.text((M + 30 + d.textlength("$ ", font=fm), y), c, font=fm, fill=CHROME if p == "# " else WHITE)
        y += 58

    # install steps
    y2 = top + 400
    steps = [
        ("01", "Install the skill", "Copy skill/SKILL.md into your Grok Bot skills folder as prototype-to-shipped-repo/SKILL.md."),
        ("02", "Invoke it", "Ask Grok Bot: “Ship /path/to/folder using the prototype-to-shipped-repo skill.”"),
        ("03", "Approve publishing", "It builds, tests and scans locally, then hands you the push and post for approval."),
    ]
    cw = (W - 2 * M - 2 * 22) / 3
    for i, (n, t, s) in enumerate(steps):
        x = M + i * (cw + 22)
        rounded_panel(d, [x, y2, x + cw, H - 128])
        d.text((x + 26, y2 + 18), n, font=mono(22, "Bold"), fill=CHROME)
        d.text((x + 26, y2 + 52), t, font=disp(30, "Bold"), fill=WHITE)
        yy = y2 + 104
        for line in wrap(d, s, body(21), cw - 52):
            d.text((x + 26, yy), line, font=body(21), fill=CHROME)
            yy += 30
    footer(d, left="MIT LICENSE  ·  ZERO-DEPENDENCY PYTHON 3  ·  FULL GIT HISTORY SCAN", page="GBK // KIRA   05 / 05")
    im.save(CARDS / "card_05_quickstart.png")


if __name__ == "__main__":
    CARDS.mkdir(exist_ok=True)
    card_01()
    card_02()
    card_03()
    card_04()
    card_05()
    for p in sorted(CARDS.glob("card_*.png")):
        print(p, Image.open(p).size)
