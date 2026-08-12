"""Decide what a replacement did to the money.

Given the original transaction A and the replacement B, the question is whether any
party that was being paid by A ends up with less under B. The rule below answers that
from the two transactions alone, with no lookup of previous outputs: when A and B
spend the same inputs, the rise in fee equals the fall in total output value, so the
fee is computable from what is already on hand.
"""

from dataclasses import dataclass

FEE_BUMP = "fee_bump"
FULL_CANCEL = "full_cancel"
RECIPIENT_REDUCED = "recipient_reduced"
SOLE_OUTPUT_MOVED = "sole_output_moved"
UNCLEAR = "unclear"


@dataclass(frozen=True)
class TxSummary:
    """Everything about a transaction the classifier needs.

    inputs are "txid:vout" strings; outputs are (script_pubkey_hex, value_sat) pairs
    in the order they appear in the transaction."""

    txid: str
    inputs: tuple
    outputs: tuple
    first_seen: float


def _by_script(outputs):
    """Total value paid to each script, summing repeats within one transaction."""
    totals = {}
    for script, value in outputs:
        totals[script] = totals.get(script, 0) + value
    return totals


def classify(a, b):
    """Classify the replacement of a by b. Returns (verdict, detail).

    detail carries the figures the verdict rests on, so the report can show its work
    and a disputed case can be re-examined without re-running the classifier."""
    a_totals = _by_script(a.outputs)
    b_totals = _by_script(b.outputs)
    same_inputs = set(a.inputs) == set(b.inputs)

    a_total = sum(a_totals.values())
    b_total = sum(b_totals.values())
    fee_delta = a_total - b_total

    deltas = {
        script: b_totals.get(script, 0) - value for script, value in a_totals.items()
    }
    reduced = {script: delta for script, delta in deltas.items() if delta < 0}
    survivors = set(a_totals) & set(b_totals)

    detail = {
        "same_inputs": same_inputs,
        "a_total": a_total,
        "b_total": b_total,
        "fee_delta": fee_delta,
        "reduced": reduced,
        "survivor_count": len(survivors),
    }

    # Different input sets break the fee identity, so nothing can be concluded from
    # output arithmetic alone. Counted separately rather than guessed at.
    if not same_inputs:
        return UNCLEAR, detail

    if not survivors:
        # A transaction paying a single destination has no change output, so its lone
        # output is as likely to be the sender's own address as a recipient's. When
        # both sides look like that, a wallet raising the fee and rotating to a fresh
        # address is indistinguishable from a payment being redirected. Counted
        # separately rather than assumed to be either.
        if len(a_totals) == 1 and len(b_totals) == 1:
            return SOLE_OUTPUT_MOVED, detail
        return FULL_CANCEL, detail

    if not reduced:
        return FEE_BUMP, detail

    total_loss = -sum(reduced.values())

    # One output shrank by exactly the fee increase: that output is the change and
    # every other destination was left whole.
    if len(reduced) == 1 and total_loss == fee_delta:
        return FEE_BUMP, detail

    # Several outputs shrank and together account for exactly the fee increase. Which
    # of them is change is undecidable here, so this is not counted as either outcome.
    if len(reduced) > 1 and total_loss == fee_delta:
        return UNCLEAR, detail

    return RECIPIENT_REDUCED, detail
