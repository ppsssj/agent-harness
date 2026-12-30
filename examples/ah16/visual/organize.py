#!/usr/bin/env python3
"""Evidence for the owner's review (AH-16). From the Before/After captures of ui_states_v2.mjs and large_states.mjs it makes:
  originals/        every capture at its original resolution, named <state>-before.png and <state>-after.png
  compare-full/     Before above After at the ORIGINAL width (text stays readable; nothing is shrunk)
  compare-crops/    the regions that CHANGED (found by pixel difference), cut out of both captures at original scale (x2 when small) and put side by side
  design-change/    the AH-15 label design against the AH-16 design, same camera, cropped the same way
  INDEX.md          what each image shows and why, in the order the owner should look at them, with absolute paths
Usage: organize.py CAPTURE_DIR AH15_STATES_AFTER_SHOTS OUT_DIR"""
import json
import os
import shutil
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFont

cap, ah15_shots, out = sys.argv[1:4]
for d in ("originals", "compare-full", "compare-crops", "design-change"):
    os.makedirs(os.path.join(out, d), exist_ok=True)
try:
    FONT = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 22)
except Exception:
    FONT = ImageFont.load_default()


def shots(side, kind):
    return os.path.join(cap, f"{kind}-{side}", "shots")


def find(folder, stem):
    for n in sorted(os.listdir(folder)):
        if n.startswith(stem) and n.endswith(".png"):
            return os.path.join(folder, n)
    return None


def regions(a, b, pad=36, min_area=900, max_regions=3):
    """Bounding boxes of the places where two same-size screenshots differ (labels are small and sparse)."""
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 28 else 0)
    cell = 10
    w, h = d.size[0] // cell + 1, d.size[1] // cell + 1
    small = d.resize((w, h), Image.BOX).point(lambda v: 255 if v > 0 else 0)
    px = small.load()
    seen, boxes = set(), []
    for y in range(h):
        for x in range(w):
            if px[x, y] and (x, y) not in seen:
                stack, comp = [(x, y)], []
                seen.add((x, y))
                while stack:
                    cx, cy = stack.pop(); comp.append((cx, cy))
                    for dx in range(-3, 4):
                        for dy in range(-3, 4):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < w and 0 <= ny < h and px[nx, ny] and (nx, ny) not in seen:
                                seen.add((nx, ny)); stack.append((nx, ny))
                xs, ys = [c[0] for c in comp], [c[1] for c in comp]
                box = (min(xs) * cell - pad, min(ys) * cell - pad, (max(xs) + 1) * cell + pad, (max(ys) + 1) * cell + pad)
                if (box[2] - box[0]) * (box[3] - box[1]) >= min_area:
                    boxes.append(box)
    boxes.sort(key=lambda r: -(r[2] - r[0]) * (r[3] - r[1]))
    return [(max(0, r[0]), max(0, r[1]), min(a.size[0], r[2]), min(a.size[1], r[3])) for r in boxes[:max_regions]]


def caption(img, left, right=None, right_x=None):
    d = ImageDraw.Draw(img)
    d.text((10, 8), left, fill=(235, 235, 235), font=FONT)
    if right:
        d.text((right_x, 8), right, fill=(235, 235, 235), font=FONT)


def side_by_side(a, b, la, lb, path, scale=1):
    if scale != 1:
        a = a.resize((a.size[0] * scale, a.size[1] * scale), Image.LANCZOS); b = b.resize((b.size[0] * scale, b.size[1] * scale), Image.LANCZOS)
    gap, top = 16, 40
    c = Image.new("RGB", (a.size[0] + b.size[0] + gap, max(a.size[1], b.size[1]) + top), (24, 24, 27))
    c.paste(a, (0, top)); c.paste(b, (a.size[0] + gap, top))
    caption(c, la, lb, a.size[0] + gap + 10)
    c.save(path, optimize=True)


def stacked(a, b, la, lb, path):
    gap, top = 16, 36
    c = Image.new("RGB", (a.size[0], a.size[1] * 2 + gap + 2 * top), (24, 24, 27))
    c.paste(a, (0, top)); c.paste(b, (0, a.size[1] + top * 2 + gap))
    d = ImageDraw.Draw(c); d.text((10, 6), la, fill=(235, 235, 235), font=FONT); d.text((10, a.size[1] + top + gap + 6), lb, fill=(235, 235, 235), font=FONT)
    c.save(path, optimize=True)


# (key, side folder kind, file stem, title, what it shows, priority)
ITEMS = [
    ("closeup-card", "fixture", "closeup-card", "Card: several use sites, different values, five props", "The relation App to Card. Two use sites, so the last line counts them (`2 sites`); `count` and `title` are written with different values at the two sites, so they say `2 values` and never show one of them; `onSelect` has one value and is shown as written; three rows is the limit and `+2 more props` counts the props that are not drawn. Font, colours and padding are unchanged.", 1),
    ("closeup-button", "fixture", "closeup-button", "Button: a spread of unknown content", "The relation Toolbar to Button. `label: 2 values`, `onClick={onSave}`, and `+ spread` in the last line for the `{...extra}` whose props cannot be known statically (the Inspector lists it).", 2),
    ("closeup-badge", "fixture", "closeup-badge", "Single use site: no `1 site` line", "Relations with one use site show only the props, for example `label=\"live\"` and `label=\"beta\"`. The box is smaller than in the first design.", 3),
    ("seq-20", "fixture", "seq-20", "Zoomed in (zoom 1.44)", "The same camera before and after. Before: plain edges. After: the labels on the JSX edges; nodes, routes and every other label are unchanged.", 4),
    ("seq-16", "fixture", "seq-16", "Labels first visible (zoom 1.15)", "The first zoom step at which the readability rule (text size 10 px x zoom reaches the 11 px target of the Adaptive policy) shows the labels.", 5),
    ("L04-zoomed-in-z1.4", "large", "L04-zoomed-in-z1.4", "Real React project, zoomed in (zoom 1.4)", "The owner's portfolio app (52 TS/TSX files): many components and JSX relations. Labels on the edges in view; see the metrics for density and overlap.", 6),
    ("L03-first-visible-z1.15", "large", "L03-first-visible-z1.15", "Real React project, labels first visible (zoom 1.15)", "Same camera path as the fixture rule: nothing is drawn below it.", 7),
    ("inspector-app-relations", "fixture", "inspector-app-relations", "Inspector: App's relations", "The Inspector is unchanged. Its per-site lists are the full detail the graph label summarises (parity check in `parity-v2.json`).", 8),
    ("inspector-toolbar-relations", "fixture", "inspector-toolbar-relations", "Inspector: Toolbar's relations", "Toolbar's two JSX relations (Button with its spread, Badge). Unchanged.", 9),
    ("seq-14", "fixture", "seq-14", "Just before the labels (zoom 1.03)", "Still hidden: 10 px x 1.03 is below the 11 px target. Identical to Before.", 10),
    ("seq-00", "fixture", "seq-00", "Whole graph, zoomed out (zoom 0.47)", "Nothing is drawn at this size; identical to Before.", 11),
    ("L01-fit-zoomed-out", "large", "L01-fit-zoomed-out", "Real React project, whole graph", "Identical to Before: no label at this zoom.", 12),
    ("focus-detail-card", "fixture", "focus-detail-card", "Focus Detail (Card)", "Unchanged: the card grows, its signature and the Focus bar.", 13),
    ("alt-zoom", "fixture", "alt-zoom", "Alt zoom", "Same layer and zoom as Before.", 14),
    ("ctrl-zoom", "fixture", "ctrl-zoom", "Ctrl + wheel", "Same layer and zoom as Before (on Windows Ctrl+wheel is a plain wheel).", 15),
    ("pinned-symbol-zoomed", "fixture", "pinned-symbol-zoomed", "Pinned Symbol layer", "Same as Before at this zoom (below the label size).", 16),
    ("pinned-file-zoomed", "fixture", "pinned-file-zoomed", "Pinned File layer", "No label at the File layer, as before.", 17),
    ("pinned-folder-zoomed", "fixture", "pinned-folder-zoomed", "Pinned Folder layer", "No label at the Folder layer, as before.", 18),
    ("L05-zoomed-in-z2.0", "large", "L05-zoomed-in-z2.0", "Real React project, zoomed in (zoom 2.0)", "Closer view of the same project.", 19),
    ("L02-before-threshold-z1.0", "large", "L02-before-threshold-z1.0", "Real React project, just before the labels (zoom 1.0)", "Still hidden; identical to Before.", 20),
]
index, made = [], 0
for key, kind, stem, title, text, prio in ITEMS:
    fb, fa = find(shots("before", kind), stem), find(shots("after", kind), stem)
    if not (fb and fa):
        continue
    name = f"{prio:02d}-{key}"
    a, b = Image.open(fb).convert("RGB"), Image.open(fa).convert("RGB")
    shutil.copyfile(fb, os.path.join(out, "originals", name + "-before.png")); shutil.copyfile(fa, os.path.join(out, "originals", name + "-after.png"))
    stacked(a, b, "BEFORE  " + title, "AFTER   " + title, os.path.join(out, "compare-full", name + ".png"))
    crops = []
    for i, r in enumerate(regions(a, b) if a.size == b.size else []):
        w = r[2] - r[0]
        scale = 2 if w < 520 else 1
        p = os.path.join(out, "compare-crops", f"{name}-crop{i + 1}.png")
        side_by_side(a.crop(r), b.crop(r), "BEFORE", "AFTER", p, scale=scale); crops.append((p, r, scale))
    index.append((prio, name, title, text, crops))
    made += 1

# the AH-15 design against the AH-16 design, same camera
for key in ("closeup-card", "closeup-button", "closeup-badge", "seq-20"):
    f15 = find(ah15_shots, key)
    f16 = find(shots("after", "fixture"), key)
    if f15 and f16:
        a, b = Image.open(f15).convert("RGB"), Image.open(f16).convert("RGB")
        for i, r in enumerate(regions(a, b) if a.size == b.size else []):
            side_by_side(a.crop(r), b.crop(r), "AH-15 design", "AH-16 design (owner's)", os.path.join(out, "design-change", f"{key}-crop{i + 1}.png"), scale=2 if (r[2] - r[0]) < 520 else 1)

with open(os.path.join(out, "INDEX.md"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write("# Evidence index (AH-16): look at these in this order\n\n")
    fh.write("Folder: `%s`. Each entry: the changed regions side by side at original scale (`compare-crops`, the quickest to read), the whole window Before above After at the original width (`compare-full`), and the two originals.\n\n" % out.replace("/", "\\"))
    for prio, name, title, text, crops in sorted(index):
        fh.write(f"## {prio}. {title}\n\n{text}\n\n")
        for p, r, s in crops:
            fh.write(f"- changed region {r} (x{s}): `{os.path.abspath(p)}`\n")
        fh.write(f"- whole window, Before above After: `{os.path.abspath(os.path.join(out, 'compare-full', name + '.png'))}`\n")
        fh.write(f"- originals: `{os.path.abspath(os.path.join(out, 'originals', name + '-before.png'))}` and `{os.path.abspath(os.path.join(out, 'originals', name + '-after.png'))}`\n\n")
print("items", made, "crops", sum(len(i[4]) for i in index))
