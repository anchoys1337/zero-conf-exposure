import xml.dom.minidom

import pytest

from zce.chart import render_verdict_chart

SUMMARY = {
    "total": 100,
    "verdicts": {
        "fee_bump": 70,
        "recipient_reduced": 15,
        "full_cancel": 5,
        "sole_output_moved": 8,
        "unclear": 2,
    },
}


@pytest.fixture(params=["light", "dark"])
def svg(request):
    return render_verdict_chart(SUMMARY, request.param)


def test_output_is_well_formed_xml(svg):
    xml.dom.minidom.parseString(svg)


def test_every_verdict_appears_with_its_count(svg):
    for name, count in SUMMARY["verdicts"].items():
        assert name in svg
        assert str(count) in svg


def test_shares_are_labelled(svg):
    assert "(70.0%)" in svg


def test_carries_its_own_surface(svg):
    # referenced from markdown without theme switching, so it cannot rely on the
    # page behind it being any particular colour
    assert 'rx="6" fill="#' in svg


# GitHub renders repository SVGs through a strict allowlist and answers anything it
# dislikes with "Invalid image source". These are the constructs that got the chart
# rejected; the constraint is easy to undo by accident, so it is pinned here.
@pytest.mark.parametrize(
    "forbidden",
    [
        "'",  # nested quotes inside an attribute
        "&#",  # character entities
        " id=",  # element ids
        "role=",
        "aria-",
        "font-variant",
        "<style",
        "<script",
        "href",
    ],
)
def test_stays_inside_the_renderable_subset(svg, forbidden):
    assert forbidden not in svg
