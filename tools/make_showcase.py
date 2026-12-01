"""Pictures for a release page and the README: a hero banner and one picture per headline feature, made from real
screenshots (docs/design/<label>/, taken from the test copy: build/shots.py for the PC, the emulator for the phone).

Usage: python tools/make_showcase.py <label> <out folder>
       e.g. tools/make_showcase.py v1.1 docs/media/1.1
Everything shown is made up (the test copy's songs, shows and drawn covers), never real album or book art.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dielify import brand  # noqa: E402

FONTS = ROOT / "android" / "app" / "src" / "main" / "res" / "font"
BG = (14, 15, 18)
ACCENT = (255, 90, 95)
STOPS = [(0.0, (255, 179, 91)), (0.5, (255, 90, 95)), (1.0, (184, 77, 255))]


def font(weight: int, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"inter_{weight}.ttf"), size)


def mix(t: float) -> tuple[int, int, int]:
    for (a, ca), (b, cb) in zip(STOPS, STOPS[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(ca[i] + (cb[i] - ca[i]) * k) for i in range(3))
    return STOPS[-1][1]


def canvas(w: int, h: int, glow: tuple[int, int, int] = ACCENT) -> Image.Image:
    """The apps' dark background with a soft coloured glow."""
    im = Image.new("RGB", (w, h), BG)
    g = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(g)
    d.ellipse([w * 0.45, -h * 0.6, w * 1.35, h * 0.9], fill=tuple(int(c * 0.55) for c in glow))
    d.ellipse([-w * 0.3, h * 0.5, w * 0.4, h * 1.6], fill=(70, 30, 110))
    return Image.blend(im, g.filter(ImageFilter.GaussianBlur(min(w, h) // 4)), 0.55)


def rounded(img: Image.Image, r: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.width - 1, img.height - 1], r, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def drop(base: Image.Image, img: Image.Image, xy: tuple[int, int], shadow: int = 40) -> None:
    """Paste with a soft shadow."""
    sh = Image.new("RGBA", (img.width + shadow * 4, img.height + shadow * 4), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([shadow * 2, shadow * 2, shadow * 2 + img.width, shadow * 2 + img.height],
                                         28, fill=(0, 0, 0, 170))
    sh = sh.filter(ImageFilter.GaussianBlur(shadow))
    base.alpha_composite(sh, (xy[0] - shadow * 2, xy[1] - shadow * 2 + shadow // 2))
    base.alpha_composite(img, xy)


def phone(shot: Path, height: int) -> Image.Image:
    """A phone screenshot in a slim dark frame (status bar cropped: the emulator's icons aren't real)."""
    s = Image.open(shot).convert("RGB")
    s = s.crop((0, 70, s.width, s.height))
    w = int(s.width * height / s.height)
    s = s.resize((w, height), Image.LANCZOS)
    pad = max(10, height // 70)
    frame = Image.new("RGBA", (w + pad * 2, height + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(frame).rounded_rectangle([0, 0, frame.width - 1, frame.height - 1], pad * 4, fill=(36, 38, 44, 255),
                                            outline=(70, 72, 80, 255), width=2)
    frame.alpha_composite(rounded(s, pad * 3), (pad, pad))
    return frame


def window(shot: Path, width: int) -> Image.Image:
    """A PC screenshot as a window with a thin title bar."""
    s = Image.open(shot).convert("RGB")
    h = int(s.height * width / s.width)
    s = s.resize((width, h), Image.LANCZOS)
    bar = max(22, width // 50)
    win = Image.new("RGBA", (width, h + bar), (24, 25, 30, 255))
    d = ImageDraw.Draw(win)
    for i, c in enumerate([(255, 95, 87), (255, 189, 46), (40, 200, 64)]):
        r = bar // 4
        cx = bar // 2 + i * (r * 3)
        d.ellipse([cx - r, bar // 2 - r, cx + r, bar // 2 + r], fill=c)
    win.paste(s, (0, bar))
    return rounded(win, 14)


def gradient_text(base: Image.Image, xy: tuple[int, int], text: str, f: ImageFont.FreeTypeFont) -> None:
    x0, y0, x1, y1 = f.getbbox(text)
    w, h = x1 - x0 + 4, y1 - y0 + 4
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for x in range(w):
        gd.line([(x, 0), (x, h)], fill=mix(x / max(1, w - 1)) + (255,))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((-x0, -y0), text, font=f, fill=255)
    grad.putalpha(mask)
    base.alpha_composite(grad, (xy[0] + x0, xy[1] + y0))


def hero(src: Path, out: Path, version: str, tagline: str, sub: str) -> None:
    W, H = 2400, 1260
    im = canvas(W, H).convert("RGBA")
    icon = brand.icon_image(190).convert("RGBA")
    im.alpha_composite(icon, (150, 150))
    d = ImageDraw.Draw(im)
    d.text((370, 165), "Dielify", font=font(800, 150), fill="white")
    gradient_text(im, (378, 340), version, font(800, 96))
    y = 520
    for line in tagline.split("\n"):
        d.text((150, y), line, font=font(700, 66), fill="white")
        y += 84
    y += 24
    for line in sub.split("\n"):
        d.text((150, y), line, font=font(500, 38), fill=(170, 175, 185))
        y += 54
    drop(im, window(src / "discover.png", 1320), (1000, 300))
    drop(im, phone(src / "phone-podcasts.png", 900), (1900, 310))
    drop(im, phone(src / "phone-nowplaying.png", 860), (1560, 400))
    im.convert("RGB").save(out, quality=92)


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            if cur and f.getlength(cur + " " + w) > width:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
    return lines


def feature(src: Path, out: Path, title: str, words: str, pc: str, phones: list[str], glow) -> None:
    W, H = 2400, 1300
    im = canvas(W, H, glow).convert("RGBA")
    d = ImageDraw.Draw(im)
    # phones on the right, side by side with a little overlap (the first one in front)
    frames = [phone(src / p, 1060 if len(phones) == 1 else 960) for p in phones]
    xs, x = [], W - 90
    for f in reversed(frames):
        x -= f.width
        xs.insert(0, x)
        x += 50
    left = xs[0]
    for i in range(len(frames) - 1, -1, -1):
        drop(im, frames[i], (xs[i], 120 + i * 90))
    # title, words and the PC window in the space left of them
    gradient_text(im, (120, 100), title, font(800, 110))
    body = font(500, 40)
    y = 270
    for line in wrap(words, body, left - 124 - 80):
        d.text((124, y), line, font=body, fill=(200, 204, 212))
        y += 58
    win = window(src / pc, max(1100, left - 120 + 260))
    win = win.crop((0, 0, win.width, min(win.height, H - (y + 50) - 70)))
    base = Image.new("RGBA", im.size, (0, 0, 0, 0))
    drop(base, win, (120, y + 50))
    im = Image.alpha_composite(base, im) if False else im
    under = im.copy()
    drop(under, win, (120, y + 50))
    for i in range(len(frames) - 1, -1, -1):   # the phones stay in front of the window
        drop(under, frames[i], (xs[i], 120 + i * 90))
    under.convert("RGB").save(out, quality=92)


def main() -> None:
    label, out_dir = sys.argv[1], Path(sys.argv[2])
    src = ROOT / "docs" / "design" / label
    out_dir.mkdir(parents=True, exist_ok=True)
    hero(src, out_dir / "hero.jpg", "1.1", "Your music, podcasts\nand audiobooks.",
         "On your PC, phone, TV and in the car.\nAt home, away, and offline.")
    feature(src, out_dir / "podcasts.jpg", "Podcasts",
            "Follow shows from YouTube Music or any RSS link. The newest episodes wait on your PC, and your place "
            "follows you from phone to PC to car, at any speed, skipping the silences.",
            "podcasts.png", ["phone-podcasts.png"], (255, 140, 60))
    feature(src, out_dir / "audiobooks.jpg", "Audiobooks",
            "Your own audiobook files, matched with Audible's details, chapters and series. "
            "Pick up where you stopped on any device, bookmark a moment, share a book with the family.",
            "book.png", ["phone-books.png", "phone-nowplaying.png"], (150, 80, 255))
    feature(src, out_dir / "home.jpg", "Everything in one place",
            "Home, Music, Podcasts, Books and Search on every device. Continue listening "
            "picks up whatever you were last playing, a song, an episode or a book.",
            "discover.png", ["phone-home.png"], (255, 90, 95))
    print("written to", out_dir)


if __name__ == "__main__":
    main()
