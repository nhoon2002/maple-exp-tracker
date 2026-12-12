"""Draws the app icon (gold "EXP" over a green EXP bar) and writes an .icns file."""
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont


def make(s):
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = s * 0.1
    d.rounded_rectangle([m, m, s - m, s - m], radius=s * 0.18, fill=(22, 22, 30, 255))
    try:
        f = ImageFont.truetype("segoeuib.ttf" if sys.platform == "win32" else "/System/Library/Fonts/SFNS.ttf",
                               int(s * 0.26))
    except OSError:
        f = ImageFont.load_default()
    d.text((s / 2, s * 0.40), "EXP", font=f, fill=(255, 204, 64, 255), anchor="mm")
    bx0, by0, bx1, by1 = s * 0.22, s * 0.60, s * 0.78, s * 0.70
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=s * 0.03, fill=(70, 70, 80, 255))
    d.rounded_rectangle([bx0, by0, bx0 + (bx1 - bx0) * 0.62, by1], radius=s * 0.03, fill=(170, 225, 60, 255))
    return im


def main(out):
    iset = os.path.join(tempfile.mkdtemp(), "AppIcon.iconset")
    os.mkdir(iset)
    for sz in (16, 32, 128, 256, 512):
        make(sz).save(f"{iset}/icon_{sz}x{sz}.png")
        make(sz * 2).save(f"{iset}/icon_{sz}x{sz}@2x.png")
    subprocess.run(["iconutil", "-c", "icns", iset, "-o", out], check=True)


if __name__ == "__main__":
    main(sys.argv[1])
