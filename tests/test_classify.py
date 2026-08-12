from zce.classify import (
    FEE_BUMP,
    FULL_CANCEL,
    RECIPIENT_REDUCED,
    SOLE_OUTPUT_MOVED,
    UNCLEAR,
    TxSummary,
    classify,
)

MERCHANT = "0014" + "11" * 20
CHANGE = "0014" + "22" * 20
OTHER = "0014" + "33" * 20
ATTACKER = "0014" + "44" * 20

INPUTS = ("aa" * 32 + ":0",)
OTHER_INPUTS = ("bb" * 32 + ":1",)


def summary(txid, inputs, outputs, first_seen=0.0):
    return TxSummary(txid=txid, inputs=inputs, outputs=outputs, first_seen=first_seen)


def test_plain_fee_bump_is_not_recipient_affecting():
    # merchant keeps 100000, change absorbs the extra 500 sat of fee
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 100_000), (CHANGE, 49_500)))
    verdict, detail = classify(a, b)
    assert verdict == FEE_BUMP
    assert detail["fee_delta"] == 500


def test_full_cancel_when_no_original_destination_survives():
    # the original paid two distinct destinations, so change and recipient were
    # distinguishable; both vanishing is a strong signal
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((ATTACKER, 149_000),))
    verdict, _ = classify(a, b)
    assert verdict == FULL_CANCEL


def test_single_destination_moving_address_is_not_judged():
    # one output on each side: the destination could be the sender's own address, so
    # a fee bump with address rotation is indistinguishable from a redirect
    a = summary("a", INPUTS, ((MERCHANT, 150_000),))
    b = summary("b", INPUTS, ((ATTACKER, 149_500),))
    verdict, _ = classify(a, b)
    assert verdict == SOLE_OUTPUT_MOVED


def test_single_destination_paid_twice_still_counts_as_one():
    # two outputs to the same script is still a single destination
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (MERCHANT, 50_000)))
    b = summary("b", INPUTS, ((ATTACKER, 149_500),))
    verdict, _ = classify(a, b)
    assert verdict == SOLE_OUTPUT_MOVED


def test_many_destinations_dropped_for_one_new_is_full_cancel():
    a = summary("a", INPUTS, ((MERCHANT, 90_000), (OTHER, 30_000), (CHANGE, 30_000)))
    b = summary("b", INPUTS, ((ATTACKER, 149_500),))
    verdict, _ = classify(a, b)
    assert verdict == FULL_CANCEL


def test_recipient_dropped_while_another_survives():
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (OTHER, 20_000), (CHANGE, 30_000)))
    b = summary("b", INPUTS, ((OTHER, 20_000), (CHANGE, 129_000)))
    verdict, detail = classify(a, b)
    assert verdict == RECIPIENT_REDUCED
    assert MERCHANT in detail["reduced"]


def test_recipient_cut_but_still_present():
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 10_000), (CHANGE, 139_000)))
    verdict, detail = classify(a, b)
    assert verdict == RECIPIENT_REDUCED
    assert detail["reduced"][MERCHANT] == -90_000


def test_added_input_does_not_prevent_a_verdict():
    # the replacement pulls in another coin to cover a higher fee; the merchant is
    # untouched and the change grows, so nobody was harmed
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS + OTHER_INPUTS, ((MERCHANT, 100_000), (CHANGE, 80_000)))
    verdict, detail = classify(a, b)
    assert verdict == FEE_BUMP
    assert detail["same_inputs"] is False
    # the fee cannot be derived once the coins differ, so it is not claimed
    assert detail["fee_delta"] is None


def test_added_input_still_catches_a_cut_recipient():
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS + OTHER_INPUTS, ((MERCHANT, 10_000), (CHANGE, 170_000)))
    verdict, detail = classify(a, b)
    assert verdict == RECIPIENT_REDUCED
    assert detail["reduced"][MERCHANT] == -90_000


def test_fee_spread_across_two_outputs_is_unclear_not_assumed_benign():
    # both outputs shrink and together account for exactly the fee increase;
    # which one is change cannot be determined, so this is not counted either way
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 99_800), (CHANGE, 49_800)))
    verdict, _ = classify(a, b)
    assert verdict == UNCLEAR


def test_two_outputs_shrink_and_value_leaves_to_a_new_address():
    # both original recipients are cut and the difference reappears at an address
    # that was not in the original at all, so this cannot be fee accounting
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (OTHER, 20_000), (CHANGE, 30_000)))
    b = summary(
        "b", INPUTS, ((MERCHANT, 60_000), (OTHER, 10_000), (CHANGE, 30_000), (ATTACKER, 49_500))
    )
    verdict, detail = classify(a, b)
    assert verdict == RECIPIENT_REDUCED
    assert detail["reduced"] == {MERCHANT: -40_000, OTHER: -10_000}


def test_two_outputs_shrink_by_exactly_the_fee_is_not_judged():
    # nothing left the transaction and nothing grew, so the drop is consistent with a
    # fee increase split across two outputs; which one is change is undecidable
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 60_000), (CHANGE, 49_800)))
    verdict, detail = classify(a, b)
    assert verdict == UNCLEAR
    assert detail["fee_delta"] == 40_200


def test_nothing_shrinks_is_fee_bump():
    # replacement added value to every original destination; no recipient lost out
    a = summary("a", INPUTS, ((MERCHANT, 100_000),))
    b = summary("b", INPUTS, ((MERCHANT, 100_000), (CHANGE, 10_000)))
    verdict, _ = classify(a, b)
    assert verdict == FEE_BUMP


def test_repeated_script_pubkeys_are_summed():
    a = summary("a", INPUTS, ((MERCHANT, 60_000), (MERCHANT, 40_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 100_000), (CHANGE, 49_500)))
    verdict, _ = classify(a, b)
    assert verdict == FEE_BUMP


def test_detail_reports_totals_and_verdict_inputs():
    a = summary("a", INPUTS, ((MERCHANT, 100_000), (CHANGE, 50_000)))
    b = summary("b", INPUTS, ((MERCHANT, 100_000), (CHANGE, 49_500)))
    _, detail = classify(a, b)
    assert detail["same_inputs"] is True
    assert detail["a_total"] == 150_000
    assert detail["b_total"] == 149_500
    assert detail["reduced"] == {CHANGE: -500}
