"""Post-Render Output Video Slicer & Frame-by-Frame Anomaly Auditor.

    python runner/audit_video.py <video.mp4> <out_dir> [--every 5] [--cols 5] [--max-per-sheet 15]
"""
import glob, json, math, os, re, shutil, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def ff(bin_name):
    for c in (bin_name, os.environ.get(bin_name.upper(), "")):
        if c and shutil.which(c):
            return shutil.which(c)
    raise SystemExit(f"{bin_name} not found in PATH")

def load_font(sz=15):
    for p in (
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(p, sz)
        except Exception:
            pass
    return ImageFont.load_default()

def probe_video(video_path):
    fp = ff("ffprobe")
    out = subprocess.check_output(
        [fp, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,duration",
         "-of", "json", video_path],
        text=True,
    )
    st = json.loads(out)["streams"][0]
    num, den = map(float, st.get("r_frame_rate", "30/1").split("/"))
    fps = num / den if den else 30.0
    return {
        "width": int(st.get("width", 0)),
        "height": int(st.get("height", 0)),
        "fps": round(fps, 3),
        "duration": round(float(st.get("duration", 0.0)), 3),
    }

def measure_lufs(video_path):
    fbin = ff("ffmpeg")
    res = subprocess.run(
        [fbin, "-hide_banner", "-i", video_path, "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        capture_output=True, text=True
    )
    m = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", res.stderr)
    return float(m[-1]) if m else None

def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print(__doc__)
        sys.exit(1)
    video_path = os.path.abspath(a[0])
    out_dir = os.path.abspath(a[1])
    opt = lambda k, d: int(a[a.index(k) + 1]) if k in a else d
    every = max(1, opt("--every", 5))
    cols = opt("--cols", 5)
    max_per = opt("--max-per-sheet", 15)

    if not os.path.exists(video_path):
        raise SystemExit(f"Video not found: {video_path}")

    meta = probe_video(video_path)
    fps = meta["fps"] or 30.0
    lufs = measure_lufs(video_path)

    frames_dir = os.path.join(out_dir, "frames")
    if os.path.exists(frames_dir):
        shutil.rmtree(frames_dir)
    os.makedirs(frames_dir, exist_ok=True)
    for old_sheet in glob.glob(os.path.join(out_dir, "audit_p*.jpg")):
        os.remove(old_sheet)

    print(f"[audit] 1/3 Slicing 100% of frames ({meta['width']}x{meta['height']} @ {fps}fps)...")
    subprocess.run(
        [ff("ffmpeg"), "-y", "-v", "error", "-i", video_path, "-q:v", "2",
         os.path.join(frames_dir, "frame_%04d.jpg")],
        check=True,
    )
    frames = sorted(glob.glob(os.path.join(frames_dir, "frame_*.jpg")))
    total = len(frames)
    if total == 0:
        raise SystemExit("No frames extracted!")

    print(f"[audit] 2/3 Scanning all {total} frames for cuts, static cameras, flicker & blanks...")
    thumbs = []
    stds = []
    for f in frames:
        arr = np.asarray(Image.open(f).convert("RGB").resize((96, 170), Image.BILINEAR), dtype=np.float32)
        thumbs.append(arr)
        stds.append(float(arr.std()))

    diffs = [0.0]
    for i in range(1, total):
        diffs.append(float(np.abs(thumbs[i] - thumbs[i - 1]).mean()))

    cuts = [0]
    flickers = []
    blanks = []
    static_spans = []
    static_run = 0

    for i in range(total):
        if stds[i] < 6.0:
            blanks.append(i)
        if i == 0:
            continue
        d = diffs[i]
        if d > 18.0 and (i - cuts[-1]) >= 8:
            cuts.append(i)
            static_run = 0
        else:
            if d > 9.5 and i + 1 < total:
                skip_d = float(np.abs(thumbs[i + 1] - thumbs[i - 1]).mean())
                if skip_d < d * 0.55:
                    flickers.append(i)
            if d < 0.30:
                static_run += 1
                if static_run == 12:
                    static_spans.append([i - 11, i])
                elif static_run > 12 and static_spans:
                    static_spans[-1][1] = i
            else:
                static_run = 0

    shots = []
    long_shots = []
    for idx, c0 in enumerate(cuts):
        c1 = cuts[idx + 1] if idx + 1 < len(cuts) else total
        dur_s = round((c1 - c0) / fps, 2)
        shots.append({"shot": idx + 1, "start_frame": c0 + 1, "end_frame": c1, "start_sec": round(c0 / fps, 2), "dur_sec": dur_s})
        if dur_s > 2.05:
            long_shots.append(shots[-1])

    tags = {}
    for c in cuts:
        tags.setdefault(c, []).append("CUT")
    for fl in flickers:
        tags.setdefault(fl, []).append("FLICKER")
    for bl in blanks:
        tags.setdefault(bl, []).append("BLANK")
    for s0, s1 in static_spans:
        tags.setdefault((s0 + s1) // 2, []).append("STATIC")

    picked = set(range(0, total, every))
    picked.add(total - 1)
    for k in tags:
        picked.add(k)
        if "CUT" in tags[k] and k + 2 < total:
            picked.add(k + 2)
    picked_sorted = sorted(picked)

    aspect = (meta["height"] / meta["width"]) if meta["width"] else (16 / 9)
    W = 320
    H = int(round(W * aspect))
    LB, pad = 30, 8

    print(f"[audit] 3/3 Stitching {len(picked_sorted)} frames into paginated audit sheets (every={every})...")
    font = load_font(15)
    sheet_paths = []
    pages = math.ceil(len(picked_sorted) / max_per)
    for p in range(pages):
        chunk = picked_sorted[p * max_per : (p + 1) * max_per]
        rows = math.ceil(len(chunk) / cols)
        sheet = Image.new("RGB", (cols * W + (cols + 1) * pad, rows * (H + LB) + (rows + 1) * pad), (20, 22, 28))
        d = ImageDraw.Draw(sheet)
        for j, fi in enumerate(chunk):
            im = Image.open(frames[fi]).convert("RGB")
            im.thumbnail((W, H), Image.LANCZOS)
            x = pad + (j % cols) * (W + pad)
            y = pad + (j // cols) * (H + LB + pad)
            sheet.paste(im, (x + (W - im.width) // 2, y + (H - im.height) // 2))
            t_tag = " ".join(tags.get(fi, []))
            bar_col = (145, 32, 32) if ("FLICKER" in t_tag or "BLANK" in t_tag or "STATIC" in t_tag) else ((30, 90, 140) if "CUT" in t_tag else (14, 16, 20))
            d.rectangle([x, y + H, x + W, y + H + LB], fill=bar_col)
            lbl = f"f{fi + 1:04d} {fi / fps:5.2f}s {t_tag}".strip()
            d.text((x + 6, y + H + 6), lbl[:34], fill=(245, 245, 245), font=font)
        sp = os.path.join(out_dir, f"audit_p{p + 1:02d}.jpg")
        sheet.save(sp, quality=90)
        sheet_paths.append(sp)

    report = {
        "meta": meta,
        "lufs": lufs,
        "total_frames_sliced": total,
        "sheets_every": every,
        "sheet_frames_tiled": len(picked_sorted),
        "shots_detected": shots,
        "anomalies": {
            "long_shots_over_2s": long_shots,
            "flicker_frames": [i + 1 for i in flickers],
            "blank_frames": [i + 1 for i in blanks],
            "static_camera_spans": [[a + 1, b + 1] for a, b in static_spans],
        },
        "sheets": [os.path.basename(sp) for sp in sheet_paths],
    }
    rep_path = os.path.join(out_dir, "report.json")
    with open(rep_path, "w", encoding="utf-8") as fp:
        json.dump(report, fp, indent=2)

    print(f"[audit] DONE -> {total} frames sliced | {len(shots)} shots | {meta['duration']}s | {lufs} LUFS")
    print(f"[audit] Flags -> long(>2s): {len(long_shots)} | flicker: {len(flickers)} | static: {len(static_spans)} | blank: {len(blanks)}")

if __name__ == "__main__":
    main()
