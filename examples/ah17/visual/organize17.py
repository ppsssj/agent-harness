#!/usr/bin/env python3
"""AH-17 evidence for the owner's review. Builds, from the captures of ui_states_rf.mjs, aggregate_check/aggregate_rf, dense_states and gif_states:
  originals/        every capture at its original resolution (<item>-<renderer>-before.png / -after.png)
  compare-full/     Before above After at the ORIGINAL width (text is never shrunk)
  compare-crops/    the regions that CHANGED (pixel difference), cut out of both captures at original scale (x2 when small), side by side
  renderer-compare/ the same label on React Flow and on WebGL (After builds), cropped around the changed region, x2
  gif/              the real zoom transition of each renderer (original 1900x1000 frames)
  INDEX.md          what each image shows, in the order to look at them, with absolute paths
Usage: organize17.py EVIDENCE_DIR OUT_DIR   (EVIDENCE_DIR = C:/dev/harness-runs/ah17-evidence)"""
import json
import os
import shutil
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFont

ev, out = sys.argv[1:3]
for d in ("originals", "compare-full", "compare-crops", "renderer-compare", "gif"):
    os.makedirs(os.path.join(out, d), exist_ok=True)
try:
    FONT = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 22)
except Exception:
    FONT = ImageFont.load_default()
ST = os.path.join(ev, "queue2", "states")


def shot(folder, stem):
    d = os.path.join(folder, "shots")
    if not os.path.isdir(d):
        return None
    for n in sorted(os.listdir(d)):
        if n.startswith(stem) and n.endswith(".png"):
            return os.path.join(d, n)
    return None


def regions(a, b, pad=36, min_area=900, max_regions=3):
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 28 else 0)
    cell = 10
    w, h = d.size[0] // cell + 1, d.size[1] // cell + 1
    px = d.resize((w, h), Image.BOX).point(lambda v: 255 if v > 0 else 0).load()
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


def side_by_side(a, b, la, lb, path, scale=1):
    if scale != 1:
        a = a.resize((a.size[0] * scale, a.size[1] * scale), Image.LANCZOS); b = b.resize((b.size[0] * scale, b.size[1] * scale), Image.LANCZOS)
    gap, top = 16, 40
    c = Image.new("RGB", (a.size[0] + b.size[0] + gap, max(a.size[1], b.size[1]) + top), (24, 24, 27))
    c.paste(a, (0, top)); c.paste(b, (a.size[0] + gap, top))
    d = ImageDraw.Draw(c); d.text((10, 8), la, fill=(235, 235, 235), font=FONT); d.text((a.size[0] + gap + 10, 8), lb, fill=(235, 235, 235), font=FONT)
    c.save(path, optimize=True)


def stacked(a, b, la, lb, path):
    gap, top = 16, 36
    c = Image.new("RGB", (a.size[0], a.size[1] * 2 + gap + 2 * top), (24, 24, 27))
    c.paste(a, (0, top)); c.paste(b, (0, a.size[1] + top * 2 + gap))
    d = ImageDraw.Draw(c); d.text((10, 6), la, fill=(235, 235, 235), font=FONT); d.text((10, a.size[1] + top + gap + 6), lb, fill=(235, 235, 235), font=FONT)
    c.save(path, optimize=True)


RN = {"webgl": "WebGL", "reactflow": "React Flow"}
# (key, state stem, title, text) in the order the owner should look at them
ITEMS = [
    ("closeup-card", "closeup-card", "여러 사용처 · 서로 다른 값 (App → Card)", "`2 sites`, `count`/`title`은 `2 values`, 생략된 prop은 `+2 more props`. 글자 크기·색·여백은 AH-16 확정 디자인 그대로입니다."),
    ("closeup-button", "closeup-button", "Spread 라벨 (Toolbar → Button)", "`label: 2 values`, `onClick={onSave}`, 마지막 줄 `2 sites · + spread`."),
    ("closeup-badge", "closeup-badge", "단일 사용처 라벨 (App → Badge)", "사용처가 하나면 `1 site` 줄 없이 props만 표시합니다."),
    ("seq-22", "seq-22", "확대 상태: 여러 라벨이 동시에 표시", "같은 카메라에서 JSX 관계 라벨 5개가 한 화면에 나타납니다. 노드·경로·다른 라벨은 변경 없음."),
    ("seq-16", "seq-16", "라벨 표시 시점 (줌 1.1516)", "WebGL과 React Flow 모두 같은 줌 단계에서 처음 표시됩니다."),
    ("seq-14", "seq-14", "표시 직전 (줌 1.0307)", "아직 숨김. Before와 동일."),
    ("seq-00", "seq-00", "축소 상태 / 전체 그래프", "라벨 없음. Before와 동일."),
    ("inspector-app-relations", "inspector-app-relations", "Inspector: App의 관계 3개", "Inspector는 변경 없음(라벨은 이 상세의 요약)."),
    ("inspector-toolbar-relations", "inspector-toolbar-relations", "Inspector: Toolbar의 관계 2개", "변경 없음."),
    ("focus-card", "focus-card", "Focus (Card 선택)", "선택 후 화면 상태. 레이어와 줌은 Before와 동일."),
]
index = []
for key, stem, title, text in ITEMS:
    entry = {"key": key, "title": title, "text": text, "files": []}
    after_crops = {}
    for r in ("reactflow", "webgl"):
        fb, fa = shot(os.path.join(ST, f"{r}-before"), stem), shot(os.path.join(ST, f"{r}-after"), stem)
        if not (fb and fa):
            entry["files"].append((RN[r], None, None, "NOT_RUN: 이 렌더러의 Before 또는 After 촬영 없음"))
            continue
        a, b = Image.open(fb).convert("RGB"), Image.open(fa).convert("RGB")
        base = f"{key}-{r}"
        shutil.copyfile(fb, os.path.join(out, "originals", base + "-before.png")); shutil.copyfile(fa, os.path.join(out, "originals", base + "-after.png"))
        stacked(a, b, f"{RN[r]} BEFORE  {title}", f"{RN[r]} AFTER   {title}", os.path.join(out, "compare-full", base + ".png"))
        crops = []
        for i, rg in enumerate(regions(a, b) if a.size == b.size else []):
            sc = 2 if rg[2] - rg[0] < 520 else 1
            p = os.path.join(out, "compare-crops", f"{base}-crop{i + 1}.png")
            side_by_side(a.crop(rg), b.crop(rg), f"{RN[r]} BEFORE", f"{RN[r]} AFTER", p, scale=sc); crops.append(p)
            if i == 0:
                after_crops[r] = b.crop(rg)
        entry["files"].append((RN[r], crops, os.path.join(out, "compare-full", base + ".png"), None))
    if len(after_crops) == 2:
        p = os.path.join(out, "renderer-compare", key + ".png")
        a, b = after_crops["reactflow"], after_crops["webgl"]
        side_by_side(a, b, "React Flow (After)", "WebGL (After)", p, scale=2)
        entry["renderer"] = p
    index.append(entry)


def pair_item(key, title, text, pairs):
    entry = {"key": key, "title": title, "text": text, "files": []}
    for label, fb, fa in pairs:
        if not (fb and fa and os.path.exists(fb) and os.path.exists(fa)):
            entry["files"].append((label, None, None, "NOT_RUN: 촬영 없음"))
            continue
        a, b = Image.open(fb).convert("RGB"), Image.open(fa).convert("RGB")
        base = f"{key}-{label.replace(' ', '').lower()}"
        shutil.copyfile(fb, os.path.join(out, "originals", base + "-before.png")); shutil.copyfile(fa, os.path.join(out, "originals", base + "-after.png"))
        stacked(a, b, f"{label} BEFORE  {title}", f"{label} AFTER   {title}", os.path.join(out, "compare-full", base + ".png"))
        crops = []
        for i, rg in enumerate(regions(a, b) if a.size == b.size else []):
            p = os.path.join(out, "compare-crops", f"{base}-crop{i + 1}.png")
            side_by_side(a.crop(rg), b.crop(rg), f"{label} BEFORE", f"{label} AFTER", p, scale=2 if rg[2] - rg[0] < 520 else 1); crops.append(p)
        entry["files"].append((label, crops, os.path.join(out, "compare-full", base + ".png"), None))
    return entry


g = lambda d, n: shot(os.path.join(ev, d), n)
index.append(pair_item("aggregate-webgl-rf", "집계 엣지 (Page.tsx를 접은 상태)", "집계 엣지 `calls ×2`에는 props 라벨이 없고, 일반 JSX 엣지(`App → Badge`)의 라벨은 유지됩니다. Inspector는 두 관계와 사용 위치를 그대로 나열합니다(Before와 텍스트 동일).",
                       [("WebGL 집계", g("agg-before", "agg-2-collapsed"), g("agg-after", "agg-2-collapsed")), ("React Flow 집계", g("agg-rf-before", "agg-rf-2-collapsed"), g("agg-rf-after", "agg-rf-2-collapsed"))]))
index.append(pair_item("aggregate-inspector", "집계 엣지의 Inspector", "집계 관계 목록. Before와 동일한 텍스트(정보 손실 없음). 이 목록에는 props 줄이 원래 없습니다(U4 후보).",
                       [("WebGL 집계 Inspector", g("agg-before", "agg-3-inspector"), g("agg-after", "agg-3-inspector")), ("React Flow 집계 Inspector", g("agg-rf-before", "agg-rf-3-inspector"), g("agg-rf-after", "agg-rf-3-inspector"))]))
index.append(pair_item("dense-real-project", "실제 프로젝트(Cogic webview-ui) 밀집 화면 (WebGL)", "프로젝트 전체 props 라벨 42개 중 한 화면에 최대 3개. 이 결과를 대규모 밀집 검증으로 일반화하지 않습니다. React Flow의 같은 프로젝트 촬영은 NOT_RUN입니다.",
                       [("WebGL 줌1.15", g("dense-before", "D-z1.15"), g("dense-after", "D-z1.15")), ("WebGL 줌1.4", g("dense-before", "D-z1.4"), g("dense-after", "D-z1.4"))]))

# real zoom transition GIFs, original resolution
gifs = []
for r in ("reactflow", "webgl"):
    d = os.path.join(ev, "queue2", "gif", r)
    try:
        fr = json.load(open(os.path.join(d, "gif-frames.json"), encoding="utf-8"))
    except Exception:
        continue
    imgs = [Image.open(f["file"]).convert("RGB") for f in fr if os.path.exists(f["file"])]
    if imgs:
        p = os.path.join(out, "gif", f"zoom-transition-{r}.gif")
        imgs[0].save(p, save_all=True, append_images=imgs[1:], duration=450, loop=0, optimize=True)
        gifs.append((RN[r], p, [f["props"] for f in fr]))

with open(os.path.join(out, "INDEX.md"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write("# AH-17 화면 증거 (검토 순서)\n\n폴더: `%s`\n\n- `compare-crops`: 변경된 영역만 원본 배율(작으면 2배)로 Before/After 나란히. 가장 빨리 읽을 수 있습니다.\n- `compare-full`: 전체 창을 Before(위) / After(아래), 원본 너비(글자 축소 없음).\n- `renderer-compare`: React Flow와 WebGL의 같은 라벨(After) 비교.\n- `originals`: 원본 해상도 개별 이미지.\n- `gif`: 실제 줌 전환.\n\n" % out.replace("/", "\\"))
    for n, e in enumerate(index, 1):
        fh.write(f"## {n}. {e['title']}\n\n{e['text']}\n\n")
        if e.get("renderer"):
            fh.write(f"- 렌더러 비교(React Flow | WebGL): `{os.path.abspath(e['renderer'])}`\n")
        for label, crops, full, note in e["files"]:
            if note:
                fh.write(f"- {label}: {note}\n"); continue
            for c in crops:
                fh.write(f"- {label} 변경 영역: `{os.path.abspath(c)}`\n")
            fh.write(f"- {label} 전체 화면: `{os.path.abspath(full)}`\n")
        fh.write("\n")
    fh.write("## 줌 전환 GIF\n\n")
    for label, p, props in gifs:
        fh.write(f"- {label}: `{os.path.abspath(p)}` (프레임별 화면 내 props 라벨 수: {props})\n")
print("items", len(index), "crops", sum(len(f[1] or []) for e in index for f in e["files"]), "gifs", len(gifs))
