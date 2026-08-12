# zero-conf-exposure

Measures how often a Bitcoin transaction replacement actually moves money away from
someone who was being paid. The collector connects directly to Bitcoin peers, watches
for two transactions claiming the same coin, and classifies each such conflict as
either a harmless fee increase or an event that cut or removed a payment to a
recipient. The result is a single figure with a stated confidence interval.

## Problem

A companion project, [btc-rbf-cancel](https://github.com/Echist/btc-rbf-cancel),
demonstrates the mechanism by which an unconfirmed Bitcoin transaction can be
displaced: re-spend its inputs at a higher fee and the original disappears without
trace. That project states plainly that it measures nothing — it shows that the window
exists, not how often anyone steps through it.

This project answers the question the first one leaves open.

The distinction matters because most replacements are innocuous. A sender whose payment
is stuck at too low a fee raises the fee, the recipient is paid exactly as promised, and
the only output that changes is the sender's own change. That is not fraud and it is not
risk. The cases that matter are the ones where a destination is cut or disappears —
where the party who was about to be paid ends up with less, or with nothing.

Anyone crediting an unconfirmed deposit is exposed to precisely that second category and
to nothing else. "Replacements happen" is not an answer to "how exposed am I". The
question this project asks is: **of the replacements that actually occur, what share
move money away from a recipient?**

## How it works

A Bitcoin transaction spends specific coins. Two transactions spending the same coin are
in conflict, and only one can ever enter the blockchain. That conflict is the observable
event this project counts.

The collector opens connections to Bitcoin nodes and speaks the peer-to-peer protocol
directly: it resolves the DNS seeds, performs the version handshake, and asks for every
transaction its peers announce. It is not a Bitcoin node — it stores no chain, validates
no blocks, relays nothing, and answers no requests for data. It listens.

Every transaction that arrives is indexed by the coins it spends. When a later
transaction claims a coin already claimed by an earlier one, that is a conflict, and
both transactions are in hand at that moment — so the classification needs no further
network access and no lookup of historical data.

### The classification rule

Given the original A and the replacement B, the rule compares what each pays to each
destination. For every destination present in A, Δ is what it receives under B minus
what it received under A.

The fee is computable without any external lookup. When A and B spend the same coins,
the total value going in is identical, so the increase in fee is exactly the drop in
total output value — arithmetic over the two transactions alone.

| Verdict | Condition | Reading |
|---|---|---|
| `fee_bump` | One destination shrank by exactly the fee increase, and every other was preserved or grew | The change absorbed a higher fee. No recipient lost anything. |
| `full_cancel` | A paid two or more distinct destinations and none of them appears in B | Every original recipient was dropped. |
| `recipient_reduced` | A destination lost value beyond what fee accounting explains | A payment was cut or removed while others were kept. |
| `sole_output_moved` | A and B each pay a single destination, and it changed | Undecidable. See below. |
| `unclear` | The two spend different coins, or several destinations shrank by exactly the fee in total | Undecidable. Which output was change cannot be determined. |

The last two are excluded from the headline figure in both directions, and the report
publishes the range the figure would take if every undecided case fell one way or the
other.

`sole_output_moved` deserves its own explanation, because it was originally counted as a
cancellation and that turned out to be wrong. A transaction paying a single destination
has no change output, so there is nothing to compare against and no way to tell whether
that destination belongs to a recipient or to the sender. A wallet raising the fee on a
sweep and rotating to a fresh address produces exactly the same pattern as a payment
being redirected: one output before, one output after, a different script, and a value
drop equal to the fee increase. In the first run of the collector every single
observation in this category had a fee increase of a few hundred satoshis, which is what
a fee bump looks like and not what a theft looks like. Counting them as harmful roughly
doubled the headline figure on no evidence, so they are now counted as neither.

## Data

The collector connects to public Bitcoin nodes on port 8333. There are no accounts, no
API keys, no third-party services, and no rate limits to work around.

For each transaction it records the coins spent, the locking scripts and amounts paid,
and the time of first sighting. Locking scripts are the raw script data that appears in
every public Bitcoin transaction; no address is looked up, no identity is attributed, and
no attempt is made to link transactions to people or services. Everything stored comes
off the public relay network and is written to a local SQLite file.

The dataset produced by a real run is committed under `data/`, so every figure in
`FINDINGS.md` can be regenerated by anyone who clones this repository.

## Findings

From a single three-hour mainnet run in August 2026: 100,738 transactions observed,
2,950 replacement episodes detected.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Echist/zero-conf-exposure/main/assets/verdicts-dark.svg">
  <img alt="Replacement episodes by verdict" src="https://raw.githubusercontent.com/Echist/zero-conf-exposure/main/assets/verdicts-light.svg">
</picture>

**3.58%** of payments were replaced at least once (95% CI 3.45–3.70%, n=82,509).

Of the episodes whose effect could be determined, **14.4%** reduced or removed a payment
to a recipient rather than merely raising the fee (95% CI 13.1–15.7%, n=2,802). One
episode in twenty could not be determined either way; if every one of them fell to the
same side, the figure would sit between 13.7% and 18.7%.

Two things stand out beyond the headline. Replacement is overwhelmingly benign in
intent — four episodes in five are plain fee increases where no recipient loses
anything. And replacement is not a single act: the median episode involved two
replacements, over half involved more than one, and the longest chain ran to 165
consecutive versions of one transaction.

[FINDINGS.md](FINDINGS.md) has the full breakdown and is regenerated from the committed
dataset by `python -m zce report`. Every proportion there carries its sample size and
interval.

## Limitations

**The view is partial.** The collector sees what its own peers choose to relay to it, not
what the network holds. There is no such thing as a complete view of the mempool — it is
per-node and never globally consistent — but a handful of peers is a narrower window than
most. Rates measured here are rates over observed traffic, not over all Bitcoin activity.

**Confirmation is not tracked.** This measures conflicts between transactions, not which
one ultimately entered a block. Observing that A was conflicted by B is not proof that A
failed to confirm; occasionally the original wins. The project counts attempts, not
outcomes.

**The change-detection arithmetic rests on an assumption.** It assumes a fee increase
lands on a single output. Batch payments, CoinJoin, and payjoin all break that
assumption, as does any wallet that spreads a fee across several outputs. Those cases
fall into `unclear` by construction rather than being guessed at, which is why that
bucket is reported rather than hidden — but it does mean the classifiable subset is not
a random sample of all replacements. Single-destination transactions are excluded for
the same reason and are the larger exclusion of the two.

**The headline is a proportion of the decidable cases only.** Roughly a sixth of
observed replacements land in a bucket the rule declines to judge. If those cases differ
systematically from the ones it can judge — and there is no reason to assume they do not
— the published figure does not describe them. The report states the bounds, and the
bounds are wide.

**One known false positive.** If value moves from the change output to a recipient while
the fee also rises, the rule can record `recipient_reduced` even though no recipient lost
out. The rule errs toward flagging rather than dismissing, which for a risk measurement
is the safer direction, but it is a bias and not a neutral choice.

**Intent is not observable.** A `full_cancel` is what someone recovering their own stuck
payment produces. It is also what someone defrauding a merchant produces. The two are the
same operation, executed identically, leaving identical traces. Nothing on the chain
distinguishes them, and nothing in this project attempts to. The classification describes
what changed on the wire, never why.

**A few hours is one fee environment.** Replacement behaviour depends on mempool
congestion, and a run during a quiet period says little about a congested one. The
conditions of each run are recorded with the data, and results should not be generalised
past them.

**It is not a defensive tool.** It measures after the fact. It does not warn anyone, does
not run as a service, and gives no one a way to decide whether a specific incoming
payment is safe to credit.

**It is not production software.** No CI, no formal audit, no long-term operation. The
analytic core and the wire format have unit tests; the network layer is verified by
running it.

## Usage

```bash
pip install -r requirements.txt
```

Collect. Runs until interrupted with Ctrl-C, or for a fixed period:

```bash
python -m zce collect --note "mainnet, quiet evening"
```

Regenerate the published findings from the committed dataset:

```bash
python -m zce report
```

Report on your own collection instead, and shrink it for sharing:

```bash
python -m zce report --db data/observations.sqlite
```

```bash
python -m zce export --db data/observations.sqlite --out data/replacements.sqlite
```

`export` keeps only what the report reads. A collection database also holds every
transaction seen, which is needed to resume an interrupted run and is the bulk of the
file; dropping it takes a three-hour run from 60 MB to 15 MB without changing a single
published number.

`collect` also takes `--peers` for the number of simultaneous connections, `--minutes` to
stop automatically, and `--retention-hours` for how long a coin stays in the conflict
index. Runs are resumable: pointing `collect` at an existing database rebuilds the index
and continues.

## Tech stack

- **Python 3**, developed and run on 3.14.
- **[embit](https://pypi.org/project/embit/) 0.8.0** — the only third-party dependency,
  used to parse raw transactions. The same library serves as the independent verifier in
  the companion project.
- **The Bitcoin peer-to-peer protocol**, implemented directly against the standard
  library: message framing, checksums, compact integers, the version handshake, and
  inventory negotiation. No networking framework, no Bitcoin library for the wire format.
  This is the part of the project worth reading.
- **SQLite** for storage, **pytest** for the test suite.

Command-line only; no node, no daemon, no service.
