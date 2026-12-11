"""README GIF (PLAN 8.4): a slideshow of the dashboard screenshots.

uv run python scripts/make_dashboard_gif.py   # after scripts/screenshot_dashboard.py
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "reports" / "figures"
PAGES = ("today", "fires", "season", "whatif", "health")
WIDTH, HEIGHT = 960, 640  # top of each page (the part a visitor sees first)


def frame(path: Path) -> Image.Image:
    im = Image.open(path).convert("RGB")
    scale = WIDTH / im.width
    im = im.resize((WIDTH, round(im.height * scale)), Image.Resampling.LANCZOS)
    return im.crop((0, 0, WIDTH, min(HEIGHT, im.height)))


def main() -> None:
    frames = [frame(FIG / f"dashboard_{p}.png") for p in PAGES]
    frames = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for f in frames]
    out = FIG / "dashboard.gif"
    frames[0].save(
        out, save_all=True, append_images=frames[1:], duration=2500, loop=0, optimize=True
    )
    print(f"{out.relative_to(ROOT)}: {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
