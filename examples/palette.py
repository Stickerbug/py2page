"""A standalone CLI that draws a six-color landscape as an editable SVG."""

import argparse
import colorsys
import re
from pathlib import Path

parser = argparse.ArgumentParser(
    description="Turn one color into six swatches and an SVG landscape."
)
parser.add_argument("--color", default="#ff7048")
parser.add_argument("--style", choices=["Analogous", "Tints", "Spectrum"], default="Analogous")
parser.add_argument("--reverse", action="store_true")
args = parser.parse_args()
if not re.fullmatch("#[a-fA-F0-9]{6}", args.color):
    parser.error("Enter a six-digit hex color")

rgb = bytes.fromhex(args.color[1:])
hue, lightness, saturation = colorsys.rgb_to_hls(*(x / 255 for x in rgb))
spread = {"Analogous": 1, "Tints": 0, "Spectrum": 2.5}[args.style]
colors = []
for angle, shade, chroma in [
    (21, 0.80, 1),
    (10, 0.50, 1),
    (0, 0, 1),
    (-29, -0.26, 0.66),
    (-61, -0.52, 0.52),
    (-93, -0.72, 0.52),
]:
    light = lightness + shade * (1 - lightness if shade > 0 else lightness)
    rgb = colorsys.hls_to_rgb((hue + spread * angle / 360) % 1, light, saturation * chroma)
    colors.append("#" + bytes(round(c * 255) for c in rgb).hex().upper())
if args.reverse:
    colors.reverse()

sky, haze, far, mid, near, ink = colors
# Use exactly the same colors for the illustration and the swatches.
svg = [
    f"""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">
<rect width="960" height="540" fill="white"/>
<clipPath id="scene"><rect width="960" height="392" rx="12"/></clipPath>
<g clip-path="url(#scene)">
<path fill="{sky}" d="M0 0h960v392H0z"/>
<circle fill="white" cx="624" cy="136" r="81"/>
<path fill="{haze}" d="M0 135L116 89L208 137L315 104L407 150L464 140L566 176L739 104L829 139L960 77V392H0Z"/>
<path fill="{far}" d="M0 94L79 113L134 148L218 165L277 154L426 212L551 194L695 223L842 159L960 144V392H0Z"/>
<path fill="{mid}" d="M0 161Q126 152 218 209T486 253L609 249L702 218L786 194L960 213V392H0Z"/>
<path fill="{near}" d="M960 113Q885 119 820 168T675 237Q577 259 519 286L960 308Z"/>
<path fill="{sky}" d="M0 268H960V392H0Z"/>
<path fill="{haze}" d="M330 277H745L437 284H631L556 297H710L370 302L593 310L423 320L670 335L531 392H0V280Z"/>
<path fill="{near}" d="M0 186Q142 204 192 232T423 278L124 282L495 313L318 331L0 345Z"/>
<path fill="{ink}" d="M0 260Q91 272 144 324L451 392H0ZM960 197Q813 216 738 274L874 280Q679 309 618 341L732 345L492 392H960Z"/>
<g stroke="{ink}" fill="none" stroke-linecap="round" stroke-width="4">
<path d="M305 61q10 0 17 10q3-11 16-15M367 91q7 0 11 6q2-8 10-10M265 85q7 1 10 7q4-7 12-8"/>
</g>"""
]
for x, y, scale in [
    (5, 300, 1.6),
    (48, 295, 1.1),
    (81, 317, 1.35),
    (113, 323, 0.82),
    (138, 345, 0.55),
    (789, 271, 0.58),
    (816, 264, 0.83),
    (858, 262, 1.2),
    (895, 264, 0.89),
    (942, 256, 1.8),
]:
    svg.append(
        f'<path fill="{ink}" transform="translate({x} {y}) scale({scale})" '
        'd="M-3 0h6v-20h26L15-47h8L10-77h6L0-124L-16-77h6L-23-47h8L-29-20h26Z"/>'
    )
svg.append("</g>")
for i, code in enumerate(colors):
    x = i * 162
    svg.append(f'<rect x="{x}" y="412" width="150" height="76" rx="8" fill="{code}"/>')
    svg.append(
        f'<text text-anchor="middle" x="{x + 75}" y="526" font-family="monospace" '
        f'font-size="27" fill="#202336">{code}</text>'
    )

Path("palette.svg").write_text("\n".join(svg) + "\n</svg>\n", encoding="utf8")
