from zce.classify import (
    FEE_BUMP,
    RECIPIENT_REDUCED,
    SOLE_OUTPUT_MOVED,
    TxSummary,
)
from zce.report import build_episodes, render_findings, summarise_conflicts

MERCHANT = "0014" + "11" * 20
CHANGE = "0014" + "22" * 20
INPUTS = ("aa" * 32 + ":0",)

FEE_BUMP_OUTS_A = ((MERCHANT, 100_000), (CHANGE, 50_000))
FEE_BUMP_OUTS_B = ((MERCHANT, 100_000), (CHANGE, 49_500))
HARMFUL_OUTS_B = ((MERCHANT, 10_000), (CHANGE, 139_000))


def tx(name, outputs, first_seen=0.0, inputs=INPUTS):
    """Distinct txids matter: episodes are chained by txid."""
    return TxSummary(name * 64, inputs, outputs, first_seen)


def fee_bump_pair(prefix):
    return (
        tx(prefix + "1", FEE_BUMP_OUTS_A, 0.0),
        tx(prefix + "2", FEE_BUMP_OUTS_B, 60.0),
    )


def harmful_pair(prefix):
    return (
        tx(prefix + "1", FEE_BUMP_OUTS_A, 0.0),
        tx(prefix + "2", HARMFUL_OUTS_B, 60.0),
    )


def sole_output_pair(prefix):
    return (
        tx(prefix + "1", ((MERCHANT, 150_000),), 0.0),
        tx(prefix + "2", ((CHANGE, 149_500),), 60.0),
    )


def unclear_pair(prefix):
    # two destinations shrink and together account for exactly what left the
    # transaction, so which one is the change cannot be determined
    return (
        tx(prefix + "1", ((MERCHANT, 100_000), (CHANGE, 50_000)), 0.0),
        tx(prefix + "2", ((MERCHANT, 60_000), (CHANGE, 49_800)), 60.0),
    )


def test_independent_pairs_are_separate_episodes():
    episodes = build_episodes([fee_bump_pair("a"), harmful_pair("b")])
    assert len(episodes) == 2
    assert {steps for _, _, steps in episodes} == {1}


def test_a_chain_collapses_to_one_episode_compared_end_to_end():
    first = tx("a", FEE_BUMP_OUTS_A, 0.0)
    middle = tx("b", FEE_BUMP_OUTS_B, 10.0)
    last = tx("c", HARMFUL_OUTS_B, 20.0)
    episodes = build_episodes([(first, middle), (middle, last)])
    assert len(episodes) == 1
    original, final, steps = episodes[0]
    assert original.txid == first.txid
    assert final.txid == last.txid
    assert steps == 2


def test_chain_verdict_comes_from_the_ends_not_the_links():
    # each individual link looks like a fee bump, but start to finish a recipient lost
    first = tx("a", ((MERCHANT, 100_000), (CHANGE, 50_000)), 0.0)
    middle = tx("b", ((MERCHANT, 100_000), (CHANGE, 49_500)), 10.0)
    last = tx("c", ((MERCHANT, 20_000), (CHANGE, 129_000)), 20.0)
    summary = summarise_conflicts([(first, middle), (middle, last)])
    assert summary["total"] == 1
    assert summary["verdicts"][RECIPIENT_REDUCED] == 1
    assert summary["edges"] == 2


def test_counts_each_verdict():
    summary = summarise_conflicts(
        [fee_bump_pair("a"), harmful_pair("b"), fee_bump_pair("c")]
    )
    assert summary["verdicts"][FEE_BUMP] == 2
    assert summary["verdicts"][RECIPIENT_REDUCED] == 1
    assert summary["total"] == 3


def test_headline_excludes_unclear_from_the_denominator():
    summary = summarise_conflicts(
        [fee_bump_pair("a"), harmful_pair("b"), unclear_pair("c")]
    )
    assert summary["total"] == 3
    assert summary["classified"] == 2
    assert summary["harmful"] == 1


def test_sole_output_moves_are_kept_out_of_the_headline():
    summary = summarise_conflicts(
        [fee_bump_pair("a"), harmful_pair("b"), sole_output_pair("c")]
    )
    assert summary["verdicts"][SOLE_OUTPUT_MOVED] == 1
    assert summary["classified"] == 2
    assert summary["harmful"] == 1
    assert summary["undecided"] == 1


def test_records_time_across_the_episode():
    summary = summarise_conflicts([fee_bump_pair("a"), harmful_pair("b")])
    assert summary["seconds_to_replacement"] == [60.0, 60.0]


def test_render_includes_interval_and_sample_size():
    text = render_findings(
        summarise_conflicts([fee_bump_pair("a"), harmful_pair("b")]), run_rows=[]
    )
    assert "95% CI" in text
    assert "n=2" in text


def test_render_states_bounds_when_some_are_undecided():
    text = render_findings(
        summarise_conflicts([fee_bump_pair("a"), harmful_pair("b"), unclear_pair("c")]),
        run_rows=[],
    )
    assert "could not be resolved" in text
    assert "33.3%" in text and "66.7%" in text


def test_render_explains_why_sole_output_moves_are_excluded():
    text = render_findings(
        summarise_conflicts(
            [fee_bump_pair("a"), harmful_pair("b"), sole_output_pair("c")]
        ),
        run_rows=[],
    )
    assert "left undecided" in text
    assert "has no change" in text


def test_render_handles_no_conflicts():
    text = render_findings(summarise_conflicts([]), run_rows=[])
    assert "no observations" in text


def test_base_rate_denominator_excludes_replacement_versions():
    # 10,000 transactions seen, 2 of which were themselves replacements
    text = render_findings(
        summarise_conflicts([fee_bump_pair("a"), harmful_pair("b")]),
        run_rows=[(1, 10_000, 2, 0)],
    )
    assert "Share of payments that were replaced" in text
    assert "n=9,998" in text
