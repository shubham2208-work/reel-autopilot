"""Code-only visuals: every frame is drawn with Pillow/numpy and piped into ffmpeg (no stock or AI images)."""
import colorsys
import hashlib
import math
import os
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
PAD_X, PAD_Y = 160, 300          # extra canvas for the slow camera drift
LEAD, TAIL = 0.25, 0.45          # silence before / after each part's narration
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "assets", "fonts", "Anton-Regular.ttf")
YELLOW = (255, 214, 10)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def palette(seed: str) -> list[tuple]:
    """Deterministic, topic-specific dark palette."""
    h = int(hashlib.md5(seed.encode()).hexdigest()[:6], 16) / 0xFFFFFF
    out = []
    for dh, s, v in ((0, 0.65, 0.16), (0.08, 0.55, 0.30), (0.5, 0.6, 0.55), (0.92, 0.7, 0.75)):
        r, g, b = colorsys.hsv_to_rgb((h + dh) % 1, s, v)
        out.append((int(r * 255), int(g * 255), int(b * 255)))
    return out


def background(seed: str, idx: int) -> np.ndarray:
    """Gradient + glowing blobs + line motif + giant part number + grain + vignette."""
    rng = np.random.default_rng(int(hashlib.md5(f"{seed}{idx}".encode()).hexdigest()[:8], 16))
    pal = palette(seed)
    bw, bh = W + PAD_X, H + PAD_Y
    yy, xx = np.mgrid[0:bh, 0:bw].astype(np.float32)
    ang = rng.uniform(0, math.pi)
    g = ((xx * math.cos(ang) + yy * math.sin(ang)) / (bw + bh))[..., None]
    img = np.array(pal[0], np.float32) * (1 - g) + np.array(pal[1], np.float32) * g
    for _ in range(4):  # soft light blobs
        cx, cy = rng.uniform(0, bw), rng.uniform(0, bh)
        r = rng.uniform(300, 700)
        col = np.array(pal[rng.integers(2, 4)], np.float32)
        a = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r)))[..., None] * rng.uniform(0.25, 0.45)
        img = img * (1 - a) + col * a

    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    motif = idx % 3
    cx, cy = rng.uniform(bw * .2, bw * .8), rng.uniform(bh * .3, bh * .7)
    if motif == 0:      # concentric rings
        for k in range(1, 14):
            rr = k * 90
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(255, 255, 255, 22), width=3)
    elif motif == 1:    # diagonal lines
        for k in range(-bh, bw, 70):
            d.line([(k, 0), (k + bh, bh)], fill=(255, 255, 255, 14), width=2)
    else:               # dot grid
        for x in range(40, bw, 80):
            for y in range(40, bh, 80):
                d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 255, 255, 30))
    num = f"0{idx + 1}"
    d.text((bw - 60, bh * 0.62), num, font=font(900), fill=(255, 255, 255, 18), anchor="rm")
    layer = layer.filter(ImageFilter.GaussianBlur(1.2))
    a = np.asarray(layer, np.float32)[..., 3:4] / 255
    img = img * (1 - a) + np.asarray(layer, np.float32)[..., :3] * a

    img += rng.normal(0, 6, (bh, bw, 1)).astype(np.float32)               # film grain
    v = ((xx / bw - .5) ** 2 + (yy / bh - .5) ** 2)[..., None]
    img *= np.clip(1.15 - v * 1.6, 0.35, 1)                                # vignette
    return np.clip(img, 0, 255).astype(np.uint8)


def wrap(draw, text, fnt, max_w):
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def static_overlay(story_title, heading, idx, total):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    pal = palette(story_title)
    # "PART 2 / 5" pill
    label, f = f"PART {idx + 1} / {total}", font(46)
    tw = d.textlength(label, font=f)
    d.rounded_rectangle([80, 190, 80 + tw + 56, 270], 40, fill=pal[3] + (255,))
    d.text((80 + 28, 230), label, font=f, fill=(15, 15, 15), anchor="lm")
    y = 310
    if idx == 0:
        for line in wrap(d, story_title.upper(), font(64), W - 160):
            d.text((80, y), line, font=font(64), fill=(255, 255, 255, 200))
            y += 78
        y += 10
    for line in wrap(d, heading.upper(), font(104), W - 160):
        d.text((80, y), line, font=font(104), fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 140))
        y += 120
    d.text((W // 2, H - 150), "Source: Wikipedia", font=font(34), fill=(255, 255, 255, 150), anchor="mm")
    return ov


def chunks(words, max_words=3):
    """Group timed words into on-screen caption chunks, breaking at punctuation."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if len(cur) >= max_words or re.search(r"[.,!?;:]$", w["word"]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def caption_img(words, idxs, active):
    f = font(118)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    sp = tmp.textlength(" ", font=f)
    lines, cur, cur_w = [], [], 0.0   # each line = list of (word index, text, width)
    for i in idxs:
        tok = words[i]["word"].upper()
        tw = tmp.textlength(tok, font=f)
        if cur and cur_w + sp + tw > W - 140:
            lines.append(cur)
            cur, cur_w = [], 0.0
        cur_w += (sp if cur else 0) + tw
        cur.append((i, tok, tw))
    lines.append(cur)
    img = Image.new("RGBA", (W, 150 * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for li, line in enumerate(lines):
        x = (W - (sum(t[2] for t in line) + sp * (len(line) - 1))) / 2
        for i, tok, tw in line:
            col = YELLOW if i == active else (255, 255, 255)
            d.text((x, 20 + li * 150), tok, font=f, fill=col, stroke_width=8, stroke_fill=(0, 0, 0))
            x += tw + sp
    return img


def scene_lengths(parts):
    return [p["duration"] + LEAD + TAIL for p in parts]


def render_video(story: dict, parts: list[dict], out_mp4: str):
    """parts[i] = {"duration", "words"} from audio.speak; writes a silent H.264 video."""
    durs = scene_lengths(parts)
    total = sum(durs)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4], stdin=subprocess.PIPE)
    t_global = 0.0
    n_parts = len(parts)
    for i, (part, dur) in enumerate(zip(parts, durs)):
        bg = background(story["title"], i)
        ov = static_overlay(story["title"], story["parts"][i]["heading"], i, n_parts)
        ov_box = ov.getbbox()
        ov_crop = ov.crop(ov_box)
        words = part["words"]
        groups = chunks(words)
        cache = {}
        n = int(round(dur * FPS))
        for f in range(n):
            t = f / FPS
            p = t / dur
            ox = int(PAD_X / 2 + PAD_X / 2 * math.sin(p * math.pi * 0.9 + i))
            oy = int(PAD_Y * (p if i % 2 == 0 else 1 - p))
            frame = Image.fromarray(np.ascontiguousarray(bg[oy:oy + H, ox:ox + W]))
            frame.paste(ov_crop, ov_box[:2], ov_crop)

            ts = t - LEAD   # time inside the narration
            active = next((k for k, w in enumerate(words) if w["start"] <= ts < w["end"] + 0.12), None)
            if active is None:
                active = next((k for k in range(len(words) - 1, -1, -1) if words[k]["start"] <= ts), None)
            if active is not None:
                g = next(g for g in groups if active in g)
                key = (tuple(g), active)
                if key not in cache:
                    cache[key] = caption_img(words, g, active)
                cap = cache[key]
                frame.paste(cap, (0, 1080 - cap.height // 2), cap)

            # segmented progress bar
            d = ImageDraw.Draw(frame)
            seg_w = (W - 160 - (n_parts - 1) * 14) / n_parts
            for s in range(n_parts):
                x0 = 80 + s * (seg_w + 14)
                d.rounded_rectangle([x0, 110, x0 + seg_w, 122], 6, fill=(90, 90, 90))
                fill = 1 if s < i else (p if s == i else 0)
                if fill > 0:
                    d.rounded_rectangle([x0, 110, x0 + seg_w * fill, 122], 6, fill=(255, 255, 255))

            arr = np.asarray(frame)
            if t < 0.25:  # quick fade-in between parts
                arr = (arr * (0.35 + 0.65 * t / 0.25)).astype(np.uint8)
            proc.stdin.write(arr.tobytes())
        t_global += dur
        print(f"[render] part {i + 1}/{n_parts} done ({dur:.1f}s)")
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg video encode failed")
    return total


def mux(video: str, audio: str, out_mp4: str):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", audio, "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest", "-movflags", "+faststart",
                    out_mp4], check=True)
