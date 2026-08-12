"""Render the verdict breakdown as a PNG.

Generated from the same summary the report is built from, so the picture cannot
drift away from the numbers.

The output is a raster rather than an SVG on purpose. GitHub renders repository
SVGs through a strict allowlist and rejected several perfectly valid files with
"Invalid image source"; a PNG has no such surface. The drawing is done at twice the
final size and downsampled, which is what keeps the text crisp.

Bars are coloured by the part each verdict plays in the analysis rather than by
verdict, because that is the distinction a reader needs: what was benign, what cost
a recipient money, and what the rule declined to judge. Every bar is labelled with
its own count, so colour never carries meaning on its own.
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

from zce.classify import (
    FEE_BUMP,
    FULL_CANCEL,
    RECIPIENT_REDUCED,
    SOLE_OUTPUT_MOVED,
    UNCLEAR,
)

BENIGN = "No recipient lost value"
HARMFUL = "A recipient lost value"
UNDECIDED = "Not judged"

GROUP_OF = {
    FEE_BUMP: BENIGN,
    RECIPIENT_REDUCED: HARMFUL,
    FULL_CANCEL: HARMFUL,
    SOLE_OUTPUT_MOVED: UNDECIDED,
    UNCLEAR: UNDECIDED,
}
GROUP_ORDER = (BENIGN, HARMFUL, UNDECIDED)

# Categorical slots 1-3 of the reference palette, validated against both GitHub
# surfaces: every pair clears the colour-vision-deficiency and normal-vision floors.
THEMES = {
    "light": {
        "surface": "#ffffff",
        "primary": "#0b0b0b",
        "secondary": "#52514e",
        "muted": "#898781",
        "axis": "#c3c2b7",
        "series": {BENIGN: "#2a78d6", HARMFUL: "#eb6834", UNDECIDED: "#1baf7a"},
    },
    "dark": {
        "surface": "#0d1117",
        "primary": "#ffffff",
        "secondary": "#c3c2b7",
        "muted": "#898781",
        "axis": "#383835",
        "series": {BENIGN: "#3987e5", HARMFUL: "#d95926", UNDECIDED: "#199e70"},
    },
}

SCALE = 2
WIDTH = 760
PAD = 18
LABEL_X = 194
BAR_X = 206
BAR_MAX = 386
ROW_HEIGHT = 34
BAR_HEIGHT = 20
TOP = 84

# Tried in order; the first that exists wins. Matplotlib's bundled DejaVu is the
# portable fallback, since it ships with a package most analysis machines have.
SANS_CANDIDATES = (
    "C:/Windows/Fonts/segoeui.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
SANS_BOLD_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
MONO_CANDIDATES = (
    "C:/Windows/Fonts/consola.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)


def _matplotlib_font(name):
    try:
        import matplotlib
    except ImportError:
        return None
    path = os.path.join(
        os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf", name
    )
    return path if os.path.exists(path) else None


def _font(candidates, fallback_name, size):
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    path = _matplotlib_font(fallback_name)
    if path:
        return ImageFont.truetype(path, size)
    print(
        "(!) no system font found; the chart will use a fallback face",
        file=sys.stderr,
    )
    return ImageFont.load_default(size=size)


def _fonts():
    s = SCALE
    return {
        "title": _font(SANS_BOLD_CANDIDATES, "DejaVuSans-Bold.ttf", 15 * s),
        "body": _font(SANS_CANDIDATES, "DejaVuSans.ttf", 13 * s),
        "small": _font(SANS_CANDIDATES, "DejaVuSans.ttf", 12 * s),
        "mono": _font(MONO_CANDIDATES, "DejaVuSansMono.ttf", 12 * s),
    }


def render_verdict_chart(summary, mode="light"):
    """Return a PIL image showing how the episodes divided by verdict."""
    theme = THEMES[mode]
    total = summary["total"]
    rows = sorted(summary["verdicts"].items(), key=lambda kv: kv[1], reverse=True)
    peak = max((count for _, count in rows), default=1) or 1
    height = TOP + len(rows) * ROW_HEIGHT + 44

    s = SCALE
    image = Image.new("RGB", (WIDTH * s, height * s), theme["surface"])
    draw = ImageDraw.Draw(image)
    fonts = _fonts()

    draw.rounded_rectangle(
        [0, 0, WIDTH * s - 1, height * s - 1],
        radius=6 * s,
        outline=theme["axis"],
        width=1 * s,
    )
    draw.text(
        (PAD * s, 32 * s), "Replacement episodes by verdict",
        font=fonts["title"], fill=theme["primary"], anchor="ls",
    )
    draw.text(
        (PAD * s, 52 * s),
        f"{total:,} episodes observed on mainnet over three hours",
        font=fonts["body"], fill=theme["secondary"], anchor="ls",
    )

    # Legend: three groups, always present, so identity is never colour alone.
    x = PAD * s
    for group in GROUP_ORDER:
        draw.rounded_rectangle(
            [x, 65 * s, x + 9 * s, 74 * s], radius=2 * s,
            fill=theme["series"][group],
        )
        draw.text(
            (x + 14 * s, 74 * s), group,
            font=fonts["small"], fill=theme["secondary"], anchor="ls",
        )
        x += 14 * s + draw.textlength(group, font=fonts["small"]) + 20 * s

    for index, (name, count) in enumerate(rows):
        y = (TOP + index * ROW_HEIGHT) * s
        width = max((count / peak) * BAR_MAX * s, 2 * s)
        share = (count / total * 100) if total else 0.0
        draw.text(
            (LABEL_X * s, y + 14 * s), name,
            font=fonts["mono"], fill=theme["primary"], anchor="rs",
        )
        # Only the far end is rounded; the end on the baseline stays square.
        draw.rounded_rectangle(
            [BAR_X * s, y, BAR_X * s + width, y + BAR_HEIGHT * s],
            radius=min(4 * s, width / 2),
            fill=theme["series"][GROUP_OF[name]],
            corners=(False, True, True, False),
        )
        draw.text(
            (BAR_X * s + width + 8 * s, y + 14 * s), f"{count:,} ({share:.1f}%)",
            font=fonts["body"], fill=theme["secondary"], anchor="ls",
        )

    baseline_y = (TOP + len(rows) * ROW_HEIGHT) * s
    draw.line(
        [BAR_X * s, (TOP - 6) * s, BAR_X * s, baseline_y - 8 * s],
        fill=theme["axis"], width=1 * s,
    )
    draw.text(
        (PAD * s, baseline_y + 24 * s),
        "An episode is one payment and every replacement of it, compared end to end.",
        font=fonts["small"], fill=theme["muted"], anchor="ls",
    )

    return image.resize((WIDTH, height), Image.LANCZOS)


def save_verdict_chart(summary, path, mode="light"):
    render_verdict_chart(summary, mode).save(path, "PNG", optimize=True)
