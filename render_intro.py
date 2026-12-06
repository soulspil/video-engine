#!/usr/bin/env python3
"""Render a 1080x1920 Tech Watchtower video intro frame from the fixed template."""

import argparse
import glob
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_BG = "/Users/caozhaorui/workspace/medias/templates/video-intro-bg.jpg"
WIDTH, HEIGHT = 1080, 1920


def find_cjk_font() -> tuple[str, int]:
    """Locate PingFang SC Semibold on macOS, falling back to STHeiti Medium."""
    pingfang = glob.glob(
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc"
    )
    if pingfang:
        return pingfang[0], 11  # PingFang SC Semibold
    st_heiti = "/System/Library/Fonts/STHeiti Medium.ttc"
    if Path(st_heiti).exists():
        return st_heiti, 1  # Heiti SC Medium
    return "/System/Library/Fonts/Hiragino Sans GB.ttc", 2


def fit_font(
    font_path: str, font_index: int, text: str, start_size: int, max_width: int
) -> ImageFont.FreeTypeFont:
    """Shrink font size until text fits inside max_width."""
    dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    size = start_size
    while size > 24:
        font = ImageFont.truetype(font_path, size, index=font_index)
        bbox = dummy.textbbox((0, 0), text, font=font, stroke_width=6)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size -= 4
    return ImageFont.truetype(font_path, 24, index=font_index)


def build_canvas(bg_path: str) -> Image.Image:
    """Place the 3:4 template cleanly onto a 1080x1920 9:16 dark-navy canvas."""
    bg = Image.open(bg_path).convert("RGB")
    target_h = int(WIDTH * bg.height / bg.width)  # 1440 for 768x1024
    scaled = bg.resize((WIDTH, target_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (WIDTH, HEIGHT), (1, 10, 28))
    canvas.paste(scaled, (0, 60))

    # Feather top and bottom edges seamlessly into the dark-navy canvas
    mask = Image.new("L", (WIDTH, HEIGHT), 255)
    mdraw = ImageDraw.Draw(mask)
    for dy in range(60):
        alpha = int(255 * dy / 60)
        mdraw.line([(0, 60 + dy), (WIDTH, 60 + dy)], fill=alpha)
    fade_h = 160
    bot_start = 60 + target_h - fade_h
    for dy in range(fade_h):
        alpha = int(255 * (1.0 - dy / fade_h))
        mdraw.line([(0, bot_start + dy), (WIDTH, bot_start + dy)], fill=alpha)
    mdraw.rectangle([(0, 0), (WIDTH, 59)], fill=0)
    mdraw.rectangle([(0, 60 + target_h), (WIDTH, HEIGHT)], fill=0)

    solid = Image.new("RGB", (WIDTH, HEIGHT), (1, 10, 28))
    return Image.composite(canvas, solid, mask)


def draw_centered_stroked_text(
    base: Image.Image,
    text: str,
    y_center: int,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    stroke_width: int = 8,
) -> Image.Image:
    """Draw centered text with a soft shadow and crisp black outline."""
    shadow_layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    bbox = sdraw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (WIDTH - tw) // 2 - bbox[0]
    y = y_center - th // 2 - bbox[1]

    sdraw.text(
        (x + 4, y + 8),
        text,
        font=font,
        fill=(0, 0, 0, 200),
        stroke_width=stroke_width + 4,
        stroke_fill=(0, 0, 0, 200),
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=6))
    composed = Image.alpha_composite(base.convert("RGBA"), shadow_layer)

    tdraw = ImageDraw.Draw(composed)
    tdraw.text(
        (x, y),
        text,
        font=font,
        fill=(*fill, 255),
        stroke_width=stroke_width,
        stroke_fill=(0, 0, 0, 255),
    )
    return composed


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Tech Watchtower intro frame")
    parser.add_argument("--title-top", required=True, help="First big title line (white)")
    parser.add_argument(
        "--title-highlight", required=True, help="Second big title line (yellow)"
    )
    parser.add_argument("--subtitle-zh", default="", help="Optional Chinese subtitle")
    parser.add_argument("--subtitle-en", default="", help="Optional English subtitle")
    parser.add_argument("--bg", default=DEFAULT_BG, help="Template background image")
    parser.add_argument("--out", required=True, help="Output PNG/JPG path")
    args = parser.parse_args()

    font_path, font_idx = find_cjk_font()
    canvas = build_canvas(args.bg)

    font_top = fit_font(font_path, font_idx, args.title_top, 108, 940)
    font_bot = fit_font(font_path, font_idx, args.title_highlight, 108, 940)

    out_img = draw_centered_stroked_text(
        canvas, args.title_top, 955, font_top, (255, 255, 255), stroke_width=10
    )
    out_img = draw_centered_stroked_text(
        out_img, args.title_highlight, 1095, font_bot, (255, 212, 0), stroke_width=10
    )

    if args.subtitle_zh:
        sub_zh_font = fit_font(font_path, font_idx, args.subtitle_zh, 44, 920)
        out_img = draw_centered_stroked_text(
            out_img, args.subtitle_zh, 1215, sub_zh_font, (245, 248, 255), stroke_width=5
        )
    if args.subtitle_en:
        sub_en_font = fit_font(font_path, font_idx, args.subtitle_en, 34, 920)
        out_img = draw_centered_stroked_text(
            out_img, args.subtitle_en, 1275, sub_en_font, (220, 232, 250), stroke_width=4
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in (".jpg", ".jpeg"):
        out_img.convert("RGB").save(out_path, quality=95)
    else:
        out_img.save(out_path)
    print(f"Saved intro frame: {out_path}")


if __name__ == "__main__":
    main()
