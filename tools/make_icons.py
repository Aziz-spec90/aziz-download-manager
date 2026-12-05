"""Draws the Aziz icon (down arrow on a rounded square) for the app and extension."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent


def draw(size: int) -> Image.Image:
    s = size * 4  # supersample
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = s // 5
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=r, fill=(37, 99, 235, 255))
    w = s // 7
    cx = s // 2
    d.rectangle([cx - w // 2, s * 0.18, cx + w // 2, s * 0.56], fill="white")
    d.polygon([(s * 0.26, s * 0.48), (s * 0.74, s * 0.48), (cx, s * 0.74)], fill="white")
    d.rounded_rectangle([s * 0.22, s * 0.79, s * 0.78, s * 0.79 + w * 0.8], radius=w // 3, fill="white")
    return img.resize((size, size), Image.LANCZOS)


def main():
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    draw(256).save(assets / "aziz.png")
    draw(256).save(assets / "aziz.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icons = ROOT / "extension" / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for n in (16, 32, 48, 128):
        draw(n).save(icons / f"icon{n}.png")
    print("icons written")


if __name__ == "__main__":
    main()
