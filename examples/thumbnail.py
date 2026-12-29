"""Make a smaller image without stretching it."""

import argparse
from pathlib import Path

from PIL import Image, ImageOps

parser = argparse.ArgumentParser(
    description="Resize a photo to fit a square while keeping its original proportions."
)
parser.add_argument("photo", type=Path, help="Choose a JPEG, PNG or WebP image.")
parser.add_argument("--size", type=int, default=640, help="Maximum width or height in pixels")
parser.add_argument("--format", choices=["JPEG", "PNG", "WebP"], default="JPEG")
parser.add_argument("--grayscale", action="store_true", help="Convert to grayscale")
args = parser.parse_args()
if not 1 <= args.size <= 8192:
    parser.error("Choose a size between 1 and 8192 pixels.")

with Image.open(args.photo) as image:
    if image.width * image.height > 32_000_000:
        parser.error("Choose a photo under 32 megapixels.")
    image.thumbnail((args.size, args.size), Image.Resampling.LANCZOS)
    result = ImageOps.exif_transpose(image).convert("RGBA")
    if args.grayscale:
        result = Image.merge(
            "RGBA", (*ImageOps.grayscale(result).convert("RGB").split(), result.getchannel("A"))
        )
    if args.format == "JPEG":
        canvas = Image.new("RGB", result.size, "white")
        canvas.paste(result, mask=result.getchannel("A"))
        result = canvas
    result.info.clear()
    extension = "jpg" if args.format == "JPEG" else args.format.lower()
    result.save(f"thumbnail.{extension}", quality=86)
