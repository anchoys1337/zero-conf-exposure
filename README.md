# zero-conf-exposure

Measures how often replacing an unconfirmed Bitcoin transaction actually takes money
away from someone who was being paid. The collector connects straight to Bitcoin peers,
catches transactions that conflict over the same coin, and classifies each conflict as a
harmless fee increase or a payment that was cut.

## What it found

Three hours on mainnet, August 2026: 100,738 transactions observed, 2,950 replacement
episodes detected.

![Replacement episodes by verdict](assets/verdicts.png)

**3.58%** of payments were replaced at least once (95% CI 3.45–3.70%, n=82,509).

Of the episodes whose effect could be determined, **14.4%** reduced or removed a payment
to a recipient rather than merely raising the fee (95% CI 13.1–15.7%, n=2,802). One
episode in twenty could not be determined either way; if all of them fell to the same
side, the figure would sit between 13.7% and 18.7%.

Two things stand out past the headline. Replacement is usually benign: four episodes in
five are plain fee increases where nobody loses anything. And it is rarely a single act —
the median episode involved two replacements, over half involved more than one, and the
longest chain ran to 165 consecutive versions of one transaction.

[FINDINGS.md](FINDINGS.md) has the full breakdown, regenerated from the committed dataset
by `python -m zce report`.

## Why this exists

A companion project, [btc-rbf-cancel](https://github.com/anchoys1337/btc-rbf-cancel), shows
how an unconfirmed transaction is displaced: re-spend its coins at a higher fee and the
original vanishes without trace. It demonstrates that the window exists. It measures
nothing.

That gap matters because most replacements are harmless — a stuck payment gets a higher
fee, the recipient is paid as promised, and only the sender's own change shrinks. Anyone
crediting an unconfirmed deposit is exposed to the other kind and to nothing else, so
"replacements happen" is no answer to "how exposed am I". This project supplies the
number.

## How it works

Two transactions spending the same coin are in conflict, and only one can ever reach the
blockchain. That conflict is the observable event counted here.

The collector opens connections to Bitcoin nodes and speaks the peer-to-peer protocol
directly — DNS seeds, version handshake, then a request for every transaction its peers
announce. It is not a node: no chain, no validation, no relaying. It listens, indexes
each transaction by the coins it spends, and flags the moment a later transaction claims
a coin an earlier one already claimed. Both transactions are in hand at that point, so
classifying the conflict needs no further lookups.

Comparing them is arithmetic. For each destination paid by the original, the rule asks
what it receives under the replacement:

| Verdict | Condition | Reading |
|---|---|---|
| `fee_bump` | One destination shrank by exactly the value that left the transaction; every other was preserved or grew | The change absorbed a higher fee. Nobody lost anything. |
| `recipient_reduced` | A destination lost value beyond what fee accounting explains | A payment was cut while others were kept. |
| `full_cancel` | Two or more destinations were paid and none survives | Every original recipient was dropped. |
| `sole_output_moved` | Both sides pay a single destination, and it changed | Undecidable — with one output there is no change to compare against, so a wallet rotating addresses looks identical to a redirect. |
| `unclear` | Several destinations shrank by exactly the value that left | Undecidable — any of them could be the change. |

The undecidable two are excluded from the headline in both directions, and the report
publishes the range it would take if they all fell one way.

## What the data is

Public Bitcoin nodes on port 8333. No accounts, no API keys, no third-party services.

Each transaction contributes the coins it spends, the locking scripts and amounts it
pays, and the time it was first seen — all of it visible in any public transaction. No
address is resolved, no identity attributed, nothing linked to a person or service. The
dataset from a real run is committed under `data/`, so every published figure can be
recomputed from a clone.

## What this does not show

**A partial view.** The collector sees what its own peers relay. No view of the mempool
is ever complete, but a handful of peers is narrower than most, so these are rates over
observed traffic rather than over all Bitcoin activity.

**Attempts, not outcomes.** This counts conflicts between transactions, not which one
reached a block. That A was conflicted by B is not proof A failed to confirm.

**A non-random decidable subset.** The rule assumes a fee increase lands on one output.
Batch payments, CoinJoin, payjoin and single-destination transactions break that and land
in the undecidable buckets — about one episode in twenty. If those differ systematically
from the rest, the headline does not describe them.

**One known false positive.** When value shifts from change to a recipient while the fee
also rises, the rule can flag `recipient_reduced` although nobody lost out. It errs
toward flagging, which is the safer bias for risk work but a bias nonetheless.

**Nothing about intent.** A `full_cancel` is what someone recovering their own stuck
payment produces, and also what defrauding a merchant produces. Same operation, identical
traces. The classification describes what happened to the money, never why.

**One fee environment.** Replacement behaviour follows mempool congestion; a quiet
evening says little about a busy one. Run conditions are recorded with the data.

**Not a defensive tool.** It measures after the fact. It warns nobody and cannot tell
anyone whether a specific incoming payment is safe to credit.

**Not production software.** No CI, no audit, no long-term operation. The analytic core
and the wire format have unit tests; the network layer is verified by running it.

## Running it

```bash
pip install -r requirements.txt
```

Collect until interrupted with Ctrl-C. Runs are resumable — point it at an existing
database and it rebuilds its index and continues:

```bash
python -m zce collect --note "mainnet, quiet evening"
```

Regenerate the published findings from the committed dataset:

```bash
python -m zce report
```

Report on your own collection instead, then shrink it for sharing:

```bash
python -m zce report --db data/observations.sqlite
```

```bash
python -m zce export --db data/observations.sqlite --out data/replacements.sqlite
```

`export` drops the table of every transaction seen, which exists only to resume an
interrupted run. That takes a three-hour collection from 60 MB to 15 MB without changing
a published number. `collect` also takes `--peers`, `--minutes` and `--retention-hours`.

## Built with

Python 3, developed on 3.14. [embit](https://pypi.org/project/embit/) parses raw
transactions — the same library that serves as the independent verifier in the companion
project. [Pillow](https://pypi.org/project/pillow/) draws the chart, and is imported by
the reporting step alone. SQLite for storage, pytest for the tests.

The Bitcoin peer-to-peer protocol is implemented directly against the standard library:
message framing, checksums, compact integers, the version handshake, inventory
negotiation. No networking framework and no Bitcoin library for the wire format — that
part is the one worth reading.

Command line only; no node, no daemon, no service.
