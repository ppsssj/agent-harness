#!/usr/bin/env python3
"""Side-by-side Before | After images and the After zoom GIF from the screenshots of ui_states.mjs. Usage: compose.py BEFORE_SHOTS AFTER_SHOTS OUT_DIR"""
import glob
import os
import sys

from PIL import Image, ImageDraw

before, after, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)


def find(d, prefix):
    hits = sorted(glob.glob(os.path.join(d, prefix + "*.png")))
    return hits[0] if hits else None


def pair(prefix, name):
    a, b = find(before, prefix), find(after, prefix)
    if not (a and b):
        return None
    ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    w, h = ia.size
    canvas = Image.new("RGB", (w * 2 + 12, h + 34), (24, 24, 27))
    d = ImageDraw.Draw(canvas)
    d.text((10, 10), "BEFORE  " + os.path.basename(a), fill=(220, 220, 220))
    d.text((w + 22, 10), "AFTER   " + os.path.basename(b), fill=(220, 220, 220))
    canvas.paste(ia, (0, 34)); canvas.paste(ib, (w + 12, 34))
    p = os.path.join(out, name + ".png")
    canvas.save(p)
    return p


made = []
for prefix, name in [("seq-00", "01-zoomed-out-labels-hidden"), ("seq-14", "02-zoom-1.03-just-below-threshold"), ("seq-16", "03-zoom-1.15-first-visible"), ("seq-20", "04-zoomed-in-1.44"), ("seq-28", "05-zoomed-in-2.2"),
                     ("closeup-card", "06-closeup-card-label"), ("closeup-button", "07-closeup-button-label"), ("closeup-badge", "08-closeup-badge-label"),
                     ("alt-zoom", "09-alt-zoom"), ("ctrl-zoom", "10-ctrl-zoom"), ("pinned-folder", "11-pinned-folder-zoomed"), ("pinned-file", "12-pinned-file-zoomed"),
                     ("pinned-symbol", "13-pinned-symbol-zoomed"), ("inspector-app", "14-inspector-app-relations"), ("focus-detail", "15-focus-detail-card")]:
    made.append(pair(prefix, name))
frames = sorted(glob.glob(os.path.join(after, "seq-*.png")))
if frames:
    ims = [Image.open(f).convert("RGB").resize((960, 505)) for f in frames]
    gif = os.path.join(out, "16-zoom-in-sequence-after.gif")
    ims[0].save(gif, save_all=True, append_images=ims[1:], duration=600, loop=0, optimize=True)
    made.append(gif)
print("\n".join(m for m in made if m))
