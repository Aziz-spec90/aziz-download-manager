"""Builds the app, installer and extension icons from the ADM mark (assets/adm-mark.png)."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BLUE = (37, 99, 235, 255)


def draw(size: int) -> Image.Image:
    s = size * 8  # supersample, then shrink for smooth edges
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, s - 1, s - 1], radius=s // 5, fill=BLUE)
    mark = Image.open(ROOT / "assets" / "adm-mark.png").convert("RGBA")
    # Small icons get a wider mark so the letters stay readable.
    width = s * (0.90 if size <= 32 else 0.80)
    h = round(mark.height * width / mark.width)
    mark = mark.resize((round(width), h), Image.LANCZOS)
    img.alpha_composite(mark, ((s - mark.width) // 2, (s - h) // 2))
    return img.resize((size, size), Image.LANCZOS)


def main():
    assets = ROOT / "assets"
    big = draw(256)
    big.save(assets / "aziz.png")
    frames = [draw(n) for n in (16, 24, 32, 48, 64, 128, 256)]
    frames[-1].save(assets / "aziz.ico", sizes=[f.size for f in frames], append_images=frames[:-1])
    icons = ROOT / "extension" / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for n in (16, 32, 48, 128):
        draw(n).save(icons / f"icon{n}.png")
    draw(192).save(ROOT / "docs" / "icon.png")
    print("icons written")


if __name__ == "__main__":
    main()
