from zce.classify import (
    FEE_BUMP,
    RECIPIENT_REDUCED,
    SOLE_OUTPUT_MOVED,
    TxSummary,
)
from zce.report import render_findings, summarise_conflicts

MERCHANT = "0014" + "11" * 20
CHANGE = "0014" + "22" * 20
INPUTS = ("aa" * 32 + ":0",)


def pair(a_outputs, b_outputs, a_seen=0.0, b_seen=60.0):
    a = TxSummary("a" * 64, INPUTS, a_outputs, a_seen)
    b = TxSummary("b" * 64, INPUTS, b_outputs, b_seen)
    return (a, b)


FEE_BUMP_PAIR = pair(
    ((MERCHANT, 100_000), (CHANGE, 50_000)), ((MERCHANT, 100_000), (CHANGE, 49_500))
)
HARMFUL_PAIR = pair(
    ((MERCHANT, 100_000), (CHANGE, 50_000)), ((MERCHANT, 10_000), (CHANGE, 139_000))
)
UNCLEAR_PAIR = (
    TxSummary("c" * 64, INPUTS, ((MERCHANT, 100_000),), 0.0),
    TxSummary("d" * 64, ("zz" * 32 + ":9",), ((MERCHANT, 99_000),), 60.0),
)


def test_counts_each_verdict():
    summary = summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR, FEE_BUMP_PAIR])
    assert summary["verdicts"][FEE_BUMP] == 2
    assert summary["verdicts"][RECIPIENT_REDUCED] == 1
    assert summary["total"] == 3


SOLE_OUTPUT_PAIR = pair(((MERCHANT, 150_000),), ((CHANGE, 149_500),))


def test_headline_excludes_unclear_from_the_denominator():
    summary = summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR, UNCLEAR_PAIR])
    assert summary["total"] == 3
    assert summary["classified"] == 2
    assert summary["harmful"] == 1


def test_sole_output_moves_are_kept_out_of_the_headline():
    summary = summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR, SOLE_OUTPUT_PAIR])
    assert summary["verdicts"][SOLE_OUTPUT_MOVED] == 1
    assert summary["total"] == 3
    assert summary["classified"] == 2
    assert summary["harmful"] == 1
    assert summary["undecided"] == 1


def test_render_explains_why_sole_output_moves_are_excluded():
    text = render_findings(
        summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR, SOLE_OUTPUT_PAIR]),
        run_rows=[],
    )
    assert "left undecided" in text
    assert "has no change" in text


def test_records_time_to_replacement():
    summary = summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR])
    assert summary["seconds_to_replacement"] == [60.0, 60.0]


def test_render_includes_interval_and_sample_size():
    text = render_findings(summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR]), run_rows=[])
    assert "95% CI" in text
    assert "n=2" in text


def test_render_states_bounds_when_some_are_unclear():
    text = render_findings(
        summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR, UNCLEAR_PAIR]), run_rows=[]
    )
    assert "could not be resolved" in text
    assert "33.3%" in text and "66.7%" in text


def test_render_handles_no_conflicts():
    text = render_findings(summarise_conflicts([]), run_rows=[])
    assert "no observations" in text


def test_render_includes_base_rate_from_run_rows():
    text = render_findings(
        summarise_conflicts([FEE_BUMP_PAIR, HARMFUL_PAIR]),
        run_rows=[(1, 10_000, 2, 0)],
    )
    assert "Base rate of conflict" in text
    assert "n=10,000" in text
