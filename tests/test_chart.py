import pytest

from zce.chart import BAR_HEIGHT, BAR_X, ROW_HEIGHT, THEMES, TOP, render_verdict_chart

SUMMARY = {
    "total": 100,
    "verdicts": {
        "fee_bump": 70,
        "recipient_reduced": 15,
        "sole_output_moved": 8,
        "full_cancel": 5,
        "unclear": 2,
    },
}
ORDER = ["fee_bump", "recipient_reduced", "sole_output_moved", "full_cancel", "unclear"]


def _hex_to_rgb(value):
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def _bar_width(image, row_index):
    """Measure a bar by scanning the middle of its row for non-surface pixels."""
    surface = _hex_to_rgb(THEMES["light"]["surface"])
    y = TOP + row_index * ROW_HEIGHT + BAR_HEIGHT // 2
    pixels = image.load()
    width = 0
    for x in range(BAR_X, image.width):
        if pixels[x, y] == surface:
            break
        width += 1
    return width


@pytest.fixture(params=["light", "dark"])
def chart(request):
    return render_verdict_chart(SUMMARY, request.param)


def test_size_is_deterministic(chart):
    assert chart.size == (760, TOP + len(SUMMARY["verdicts"]) * ROW_HEIGHT + 44)


def test_surface_is_the_theme_surface():
    for mode in ("light", "dark"):
        image = render_verdict_chart(SUMMARY, mode)
        assert image.getpixel((image.width // 2, 4)) == _hex_to_rgb(
            THEMES[mode]["surface"]
        )


def test_bars_are_drawn_in_descending_order_of_count():
    image = render_verdict_chart(SUMMARY, "light")
    widths = [_bar_width(image, i) for i in range(len(ORDER))]
    assert widths == sorted(widths, reverse=True)


def test_bar_length_tracks_the_count():
    # the second bar holds 15 of the leader's 70, so it should be about that fraction
    image = render_verdict_chart(SUMMARY, "light")
    leader, second = _bar_width(image, 0), _bar_width(image, 1)
    expected = SUMMARY["verdicts"]["recipient_reduced"] / SUMMARY["verdicts"]["fee_bump"]
    assert abs(second / leader - expected) < 0.03


def test_smallest_count_still_leaves_a_visible_mark():
    image = render_verdict_chart(SUMMARY, "light")
    assert _bar_width(image, len(ORDER) - 1) >= 2


def test_each_group_colour_is_present(chart):
    mode = "light" if chart.getpixel((4, 4)) == _hex_to_rgb("#ffffff") else "dark"
    colours = {colour for _count, colour in chart.getcolors(maxcolors=1 << 20)}
    for group_colour in THEMES[mode]["series"].values():
        assert _hex_to_rgb(group_colour) in colours, group_colour
