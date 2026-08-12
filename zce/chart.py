"""Render the verdict breakdown as a static SVG.

Generated from the same summary the report is built from, so the picture cannot
drift away from the numbers. No dependencies and no scripting: the output is a
plain SVG file that GitHub will render inside a markdown page.

Bars are coloured by the part each verdict plays in the analysis rather than by
verdict, because that is the distinction a reader needs: what was benign, what cost
a recipient money, and what the rule declined to judge. Every bar is labelled with
its own count, so colour never carries meaning on its own.
"""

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

# Categorical slots 1-3 of the reference palette, validated against GitHub's own
# surfaces in both modes: all pairs clear the CVD and normal-vision floors.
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

# Deliberately plain. GitHub renders repository SVGs through a strict allowlist and
# refuses anything it cannot re-serialise cleanly, so this file avoids nested quotes
# inside attributes, ARIA wiring, element ids and character entities. system-ui
# already resolves to Segoe UI on Windows and to the platform face elsewhere, so
# spelling out a font stack would buy nothing and reintroduce the quoting problem.
FONT = "system-ui, sans-serif"

WIDTH = 760
PAD = 18
LABEL_X = 194
BAR_X = 206
BAR_MAX = 386
ROW_HEIGHT = 34
BAR_HEIGHT = 20
TOP = 84


def _bar_path(x, y, width, height, radius):
    """A bar with its far end rounded and its baseline end square."""
    radius = max(0.0, min(radius, width / 2, height / 2))
    if radius <= 0.5:
        return f"M{x} {y}h{width:.1f}v{height}h{-width:.1f}z"
    return (
        f"M{x} {y}"
        f"h{width - radius:.1f}"
        f"a{radius} {radius} 0 0 1 {radius} {radius}"
        f"v{height - 2 * radius}"
        f"a{radius} {radius} 0 0 1 {-radius} {radius}"
        f"h{-(width - radius):.1f}z"
    )


def render_verdict_chart(summary, mode="light"):
    """Return an SVG document showing how the episodes divided by verdict."""
    theme = THEMES[mode]
    total = summary["total"]
    rows = sorted(summary["verdicts"].items(), key=lambda kv: kv[1], reverse=True)
    peak = max((count for _, count in rows), default=1) or 1
    height = TOP + len(rows) * ROW_HEIGHT + 44

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" font-family="{FONT}">',
        "<title>Replacement episodes by verdict</title>",
        f"<desc>Of {total:,} replacement episodes, "
        + ", ".join(f"{count:,} were {name}" for name, count in rows)
        + ".</desc>",
        # An explicit surface, not a transparent background. The chart is referenced
        # with plain markdown image syntax so that GitHub resolves the path itself --
        # theme-specific images need raw HTML, whose relative paths GitHub does not
        # rewrite, which is what broke the first attempt. Without theme switching the
        # figure has to carry its own surface, or its text would be unreadable on
        # whichever theme it was not drawn for.
        f'<rect width="{WIDTH}" height="{height}" rx="6" fill="{theme["surface"]}"/>',
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="6" '
        f'fill="none" stroke="{theme["axis"]}" stroke-width="1"/>',
        f'<text x="{PAD}" y="32" font-size="15" font-weight="600" '
        f'fill="{theme["primary"]}">Replacement episodes by verdict</text>',
        f'<text x="{PAD}" y="52" font-size="12.5" fill="{theme["secondary"]}">'
        f"{total:,} episodes observed on mainnet over three hours</text>",
    ]

    # Legend: three groups, always present, so identity is never colour alone.
    x = PAD
    for group in GROUP_ORDER:
        colour = theme["series"][group]
        out.append(f'<rect x="{x}" y="65" width="9" height="9" rx="2" fill="{colour}"/>')
        out.append(
            f'<text x="{x + 14}" y="74" font-size="12" '
            f'fill="{theme["secondary"]}">{group}</text>'
        )
        x += 20 + int(len(group) * 6.4)

    for index, (name, count) in enumerate(rows):
        y = TOP + index * ROW_HEIGHT
        colour = theme["series"][GROUP_OF[name]]
        width = (count / peak) * BAR_MAX
        width = max(width, 2.0)
        share = (count / total * 100) if total else 0.0
        out.append(
            f'<text x="{LABEL_X}" y="{y + 14}" font-size="12.5" text-anchor="end" '
            f'font-family="ui-monospace,SFMono-Regular,Consolas,monospace" '
            f'fill="{theme["primary"]}">{name}</text>'
        )
        out.append(f'<path d="{_bar_path(BAR_X, y, width, BAR_HEIGHT, 4)}" fill="{colour}"/>')
        out.append(
            f'<text x="{BAR_X + width + 8:.1f}" y="{y + 14}" font-size="12.5" '
            f'fill="{theme["secondary"]}">{count:,} ({share:.1f}%)</text>'
        )

    baseline_y = TOP + len(rows) * ROW_HEIGHT
    out.append(
        f'<line x1="{BAR_X}" y1="{TOP - 6}" x2="{BAR_X}" y2="{baseline_y - 8}" '
        f'stroke="{theme["axis"]}" stroke-width="1"/>'
    )
    out.append(
        f'<text x="{PAD}" y="{baseline_y + 24}" font-size="11.5" '
        f'fill="{theme["muted"]}">'
        "An episode is one payment and every replacement of it, compared end to end."
        "</text>"
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"
