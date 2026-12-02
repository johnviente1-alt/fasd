"""Contact sheet builder for vertical video stills with automatic pagination.

    python runner/sheets.py <folder of stills jpg/png> <out.jpg> [--cols 5] [--w 360] [--max-per-sheet 15]
"""
import os, sys, glob, math
from PIL import Image, ImageDraw, ImageFont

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

def render_page(chunk, out_path, cols, W, H, LB, font):
    rows = math.ceil(len(chunk) / cols)
    pad = 8
    sheet = Image.new("RGB", (cols * W + (cols + 1) * pad, rows * (H + LB) + (rows + 1) * pad), (22, 24, 30))
    d = ImageDraw.Draw(sheet)
    for i, f in enumerate(chunk):
        im = Image.open(f).convert("RGB")
        im.thumbnail((W, H), Image.LANCZOS)
        x = pad + (i % cols) * (W + pad)
        y = pad + (i // cols) * (H + LB + pad)
        sheet.paste(im, (x + (W - im.width) // 2, y + (H - im.height) // 2))
        d.rectangle([x, y + H, x + W, y + H + LB], fill=(14, 16, 20))
        label = os.path.splitext(os.path.basename(f))[0][:36]
        d.text((x + 6, y + H + 5), label, fill=(240, 242, 246), font=font)
    sheet.save(out_path, quality=90)
    print(f"sheet {out_path} {len(chunk)} stills")

def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print(__doc__)
        sys.exit(1)
    src, out = a[0], a[1]
    opt = lambda k, d: int(a[a.index(k) + 1]) if k in a else d
    cols = opt("--cols", 5)
    W = opt("--w", 360)
    fs = sorted(glob.glob(os.path.join(src, "*.jpg")) + glob.glob(os.path.join(src, "*.png")))
    fs = [f for f in fs if not os.path.basename(f).startswith("sheet_") and "_qa3_" not in os.path.basename(f)]
    if not fs:
        raise SystemExit("no stills in " + src)

    with Image.open(fs[0]) as im0:
        aspect = (im0.height / im0.width) if im0.width else (16 / 9)
    H = int(round(W * aspect))
    LB = 28
    max_per = opt("--max-per-sheet", 15)

    font = load_font(15)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    if max_per <= 0 or len(fs) <= max_per:
        render_page(fs, out, cols, W, H, LB, font)
        return

    stem, ext = os.path.splitext(out)
    pages = math.ceil(len(fs) / max_per)
    for p in range(pages):
        chunk = fs[p * max_per : (p + 1) * max_per]
        page_out = f"{stem}_p{p + 1:02d}{ext or '.jpg'}"
        render_page(chunk, page_out, cols, W, H, LB, font)

if __name__ == "__main__":
    main()
