# Data provenance — who wrote a file, and what that is allowed to mean

A file this project imports arrives from a producer we do not run: a tick collector, a trading
terminal's export, a signal producer. Byte for byte, a file from a development machine looks
exactly like one from a production server — and on 2026-09-15 one reached the import path and was
noticed by luck rather than by a contract.

This document describes the contract that replaces the luck: what a producer states, what this
side decides, and where each answer is recorded. It does **not** describe how a producer mints its
identity — that lives in each producer's own repository — and it does not cover credentials, which
are a separate axis ([`credentials_layout.md`](credentials_layout.md)) deliberately kept from
proving anything about provenance.

## The inversion, and why a declared environment does not work

The obvious design has the producer write `environment: "production"` into its output. It fails in
a way that is hard to see and easy to reach: a configuration travels between machines and the
truth does not. The collector's own configuration carried exactly that field with a tracked
default of `production`, never overridden on the development box — so the obvious fix would have
stamped every development file as production, confidently.

So the contract inverts:

> **A producer states an IDENTITY it cannot falsify. It says nothing about what that identity
> means. The consumer maps identity to meaning, in its own registry.**

The identity is minted where the DATA lives, not by the process: a copied configuration carries
none, so a second machine writing its own archive mints its own and arrives as unregistered. That
is also why it beats deriving an identity from the machine — a container renews its hostname on
every rebuild, and an identity that changes on every rebuild is worse than none.

## What a file carries

```json
"origin": {
  "instance_id":      "a7f21c0b4e88",
  "collected_on":     "collector-prod",
  "producer":         "finiex-data-collector",
  "producer_version": "1.1.0"
}
```

| Field | What it is | Who decides on it |
|---|---|---|
| `instance_id` | 12 lowercase hex, minted once at the producer's data root | the consumer, through its registry |
| `collected_on` | hostname | **nobody** — compared against the last value seen for that identity, never interpreted |
| `producer` · `producer_version` | which program wrote it | nobody |

Only `instance_id` is decided on. The rest is forensic, and a free string that something branches
on becomes a vocabulary nobody agreed.

A second block, `transport`, is reserved for the case where one producer CARRIES another's files —
a collector serving terminal exports it did not write. `origin` names whoever wrote the bytes; a
carrier never overwrites it.

## What this side decides

The registry is `configs/data_origins.json`, with the usual cascade to `user_configs/`. What the
tracked copy carries, and why it ships, is stated once — in that file's own `_comment`. The
workspace copy adds identities and replaces the attestation list, because the claims about legacy
files are the operator's.

```json
{
  "origins": {
    "a7f21c0b4e88": { "class": "production", "role": "primary", "name": "collector prod" }
  },
  "attestations": [
    { "scope": { "broker_type": "kraken_spot", "up_to_format": "1.5.0" },
      "class": "production", "attested_by": "operator", "attested_at": "2026-09-19",
      "basis": "everything this archive held before the origin block existed" }
  ]
}
```

**Only `class` is read by code.** `role`, `name`, `note` and `registered_at` are for people, and
nothing branches on them — which is what makes a standby's promotion to primary a one-line edit
that reinterprets every historical file correctly, because no role was ever written into the data.

**An identity that is not listed resolves to `unknown`, and that is a rule rather than a setting.**
The one alternative anybody would ever configure is the one that must not be possible.

**N producers cost N lines and no design.** Two collectors on two servers are two entries with
`class: production`; both pass every gate. That is the payoff of an opaque, unbounded identity
beside a small closed classification.

**The classes are `production`, `development`, `unknown` and `external`.** The first three judge
an instance of ours — or admit that nobody could be named. `external` says something else: no
instance of ours produced the data at all, such as a venue's published trade history. It still
arrives with an identity, because the converter that brings it in states its own, registered
under `external` — so its files are stamped and their origin is known. Whether a backtest may read
them is the admission gate's decision; its default leaves `external` out, and the rule for a
parity measurement (production AND stamped) never admits it.

### The attestation — a predicate, never a file list

Files written before their producer could state an identity are covered by a dated claim. It is
keyed on the archive plus the last format version written without an identity, and it closes
itself: once a producer ships the block, every new file carries an identity and none can fall
under the claim again. A list would be stale the moment another file was written.

It keys on the archive rather than on a producer name for a reason that is easy to miss: a file
without an origin block has no producer field either — that absence is the whole reason the claim
exists — so the scope has to be checkable against what such a file actually carries.

**Which is why a scope names exactly one of two keys.** The same rule, applied to two archives
that answer it differently: a tick file carries its `broker_type` and a `data_format_version`,
while a signal envelope carries neither — it carries a `pipeline_id` and calls its version
`schema_version`. A single key covered one archive and matched nothing in the other, silently,
which is the same failure the identity-key shape check exists to prevent one level up: an entry
that looks present and can never fire. A scope naming neither archive, or both, is refused when
the registry loads.

An attestation carries no evidence grade. It can only ever BE attested, and a field that accepts
one value is a field somebody can eventually use to write a lie.

**The boundary is the LAST version this side actually holds, not the last one the producer shipped
without a block.** They are usually the same number and were not here: the collector moves from
1.5.0 straight to 1.7.0, so no production file will ever carry 1.6.0 — but development files at
1.6.0 do exist, and a boundary of 1.6.0 would sweep them in and stamp them as production. A
producer's own reading of the boundary describes its archive; ours has to describe what we hold.

## Three grades, and why the middle one exists

| Grade | Means | Admissible for a parity measurement |
|---|---|---|
| `stamped` | the producer wrote its identity and we resolved it | **yes** |
| `attested` | we recorded a dated claim about files written before it could | no |
| `unknown` | nobody has said anything | no |

`production` resolved from a producer's own stamp and `production` resolved from a claim we
recorded are the same word and a different fact. Collapsing them would let a claim present itself
as a measurement, which is the property this whole contract exists to keep.

## Where each answer is recorded

```
raw file (origin block)
      │  the block travels verbatim as `source_meta_origin`
      ▼
tick importer ──► parquet metadata:  origin_instance_id · origin_class · origin_evidence
      │                              resolved ONCE, here
      ▼
tick index ─────► the same three columns, read back from the stamp
      ▼
scenario mount ─► per-scenario lists on the loaded files
      ▼
run admission ──► admitted, or the scenario is excluded
```

**Resolved once at import and never re-resolved.** A registry is a judgement that can be edited,
so a surface asking it again would report today's meaning against a file imported under the
meaning of the day it arrived. The same argument the price basis already rests on: during a
re-render, configuration describes what a render *would* produce while half the files on disk
still hold the previous answer.

**The identity travels beside the resolved class, verbatim.** A class can be re-derived later only
if the identity survived; a resolved class alone is a conclusion whose premise has been discarded.

### And a finished run records what it consumed — in the LEDGER, not the header

```
per-scenario lists at mount
      ▼
run provenance ──► ledger row: input_plane · data_format_versions · server_clock_rules ·
      ▼                        data_origin_classes · data_origin_evidence_grades ·
                               input_files · unstamped_input_files · price_bases ·
                               external_warmup_timeframes
runs/ledger/ ─────► one fragment per run, ranked over by the optimizer
```

The issue's own body said the RUN HEADER should carry this. It cannot. The header is written at
the run's **start**, before anything is mounted, and has a write and a read and no update path *by
design* — a run that crashes is exactly the run somebody needs to identify, so an artifact produced
on the way out is missing whenever it matters most. At that moment nothing is known about what will
be read. `RunProvenance` is built from a **finished** run and is therefore the first artifact that
can answer the question at all.

The argument is `logic_version`'s, one column over in the same table: that one exists because a
ranking cannot otherwise tell it is comparing a measure taken one way against one taken another.
These say the same about the INPUT. **For the thirty-day parity proof it is not a nicety** — the
backtest a real-money session is compared against has to be *shown* to have read data our own
collector recorded, production-class and stamped, and the backtest's ledger row is where that
survives; how many trades the collector missed is counted per file, wherever the venue numbers
its trades ([What a file LACKS](#what-a-file-lacks--the-declared-deficiencies)).
The session's own row can only say `input_plane: stream`: it read a socket, and the ticks it saw
exist nowhere but in the collector's archive.

**Two grains, and the finer one answers what the roll-up cannot.** The ledger records per RUN;
`scenario_details.json` records the same three values per SCENARIO, in the same encoding. A run-level
`data_origin_evidence_grades: attested,stamped` says the run mixed data it may measure against with data
it may not — it cannot say WHICH scenario, and for a set mixing brokers that is exactly the question
it raises. The scenario row answers it, and it is filled for a FAILED scenario too: a run that failed
over development data and one that failed over production data are different failures.

**`input_plane` is what keeps an empty value honest.** A live-adapter session consumes a socket
(`input_plane: stream`), so its three joined strings are empty by construction; without that field
the emptiness would be indistinguishable from a sim row whose recording broke — the same bytes for
"nothing to read" and "we were not looking". The distinct strings say WHAT was read and collapse
multiplicity; the two counts say how much and cannot be recovered from them. A mock session reads
the archive, so it records its consumption exactly as a backtest does: `input_plane: archive`, the
format versions, the origins, and the price bases measured by the rule below.

**Never on a tick row.** A tick from a venue feed has no origin — it comes from a socket, and this
side is the source. A field present in the archive and absent in a live-adapter session is a parity
break, so origin is file metadata plus an index column and never a row.

### The signal archive records the same answer in a different place

```
archived envelope (top-level instance_id)
      ▼
signal importer ──► three parquet COLUMNS, resolved per ENVELOPE
      ▼
signal index ─────► the same three, collapsed per file
      ▼
scenario mount ───► the same per-scenario lists the ticks land in
```

Three differences from the tick path, each one following from how that archive is already built
rather than from a second opinion about provenance.

**The identity is top-level, not nested in an `origin` block.** The signal producer already
carries `data_origin` — whether the data is live or synthetic — at the top level, and an
`origin.instance_id` block beside a `data_origin` field is two things called origin with two
meanings, one line apart. Agreed with the producer rather than imposed.

**It is a row column, not file metadata.** Every provenance fact in that archive already is one:
`schema_version`, `pipeline_id`, `data_origin`. The tick side uses file metadata because a
tick-row column would repeat across fifty thousand ticks and would be a field the venue feed cannot
fill — the archive and a live feed are one contract; a signal file holds orders of magnitude
fewer rows and parquet dictionary-encodes a constant column to almost nothing. Like `data_origin`,
the three stay **out** of `SIGNAL_RUNTIME_COLUMNS`, so no worker can reach them.

**It is resolved per envelope, not per file.** A producer may legitimately re-mint its identity
when an instance is cloned, and a daily bucket can straddle that moment; resolved per file, one of
the two writers would be recorded under the other's identity. The index entry is per file, so a
file whose envelopes disagree collapses to `unknown` rather than to either answer — the weakest
element governs admissibility, because part of that file was written by somebody nobody has
adjudicated.

**And the gate asks one question about both.** A run that consumed development signal data is
exactly as incomparable as one that consumed development ticks, so the per-scenario lists hold the
inputs of both archives and one rule reads them.


**`price_bases` comes from a different archive than the rest of that list, and it is worth
saying why.** The other fields are read from the TICK and SIGNAL index entries the scenario's
window overlaps. A price basis is stamped only when a BAR file is written, so it is read from
the bar index instead — and a scenario that mounted no bars records nothing rather than
falling back to the broker's declaration. That fallback is the whole thing the stamp prevents:
during a re-render, configuration describes what a render *would* produce while half the
archive still holds the previous answer, so a run over the mixture honestly answers
`order_driven,unknown`.

The live-adapter row is the one exception and inverts the rule deliberately. A live-adapter
session renders its bars at runtime from the tick's own price, so no file exists to carry a stamp
and nothing can be out of date with the declaration — there, configuration IS the truth.
`input_plane` is what lets a reader tell the two apart, and leaving that value blank would have
defeated the field: the parity proof has to compare the live-adapter session's price basis against
the backtest's. A mock session is not the exception: it replays the archive, so its basis is
measured from the bar files its mount read, like a backtest's — and is empty where it read none,
never declared.

### A bar file carries the origins of its ticks, and a warmup says when it reached back

A bar file covers a symbol's whole history in one file, so once a venue's published history
precedes our own collection (#561) one file holds both. Its stamp says so: `origin_classes`, the
classes of every tick file it was rendered from, and `collected_from`, the instant our collection
takes over — empty unless external history precedes it. Both reach the bar index beside the price
basis, and a file rendered before the stamp answers nothing rather than "collected".

A backtest's warmup is selected from those files, and its first bar can open years before its first
tick: a trend over 768 daily bars warming up for a backtest in August 2026 reads bars from 2024.
When a selected bar opens before the seam, the scenario records that timeframe in
`external_warmup_timeframes`, and the run's `data_origin_external` finding says so:

```
EXTERNAL DATA — the warmup history reached back before our collection, into a venue's published history
  → the ticks traded on are our own; the indicators started from bars rendered from external ticks
  → warmup from external history: trend_eth (D1, H4)
```

It is said, not refused. Admission guards the ticks a scenario trades on; a warmup decides only
where the indicators start, and a live session warms up from the venue's own bars anyway — the
venue's record, not ours. The ledger row carries it as `external_warmup_timeframes` (#647), so a
ranking over rows can tell a run whose indicators started from external bars from one that did not.

### What the counts on a ledger row say

`input_files` counts the files a run read, ticks and signals. `unstamped_input_files` counts those
whose origin no stamp attests — evidence grade other than `stamped` — whatever their class. A
venue's published history carries its converter's stamp, so it does not count there; it is still
never admissible for a parity measurement, which reads only production data its producer stamped,
and the run's `data_origin_external` finding says so. Ledger rows of `logic_version` 21 and older
counted the files that were not production-and-stamped, so every external file counted there; the
rows are not rewritten, and the version says which meaning a row holds (#647).

`server_clock_rules` names the server clock rules the run's tick files' times were converted with
(#562), read from each file's header through the tick index — the files of a broker whose server
runs on New York time say `America/New_York+7h`, Kraken's `UTC+0h`. A file imported before the rule
was written down states none and adds nothing: an empty value means no file read stated a rule,
never a rule of its own.

## The gate, and why it starts open

Two questions, two places:

| Question | Where | Refuses on |
|---|---|---|
| may these bytes enter the archive? | import | a block missing at or above its producer's boundary |
| may a run USE data of this class? | scenario admission | a class outside `admitted_origin_classes` |

`backtesting.data_validation.admitted_origin_classes` starts **open**: it lists `production`,
`development` and `unknown`, and leaves out only `external`, which a configuration has to admit on
purpose. That is deliberate rather than timid: until a producer stamps an identity and the legacy
archive is attested, every file resolves to `unknown` — so a strict default would refuse every
scenario on the day it shipped, which is how a gate gets switched off permanently instead of being
narrowed once.

Meanwhile the run reports how much of what it read carries no production stamp of its own — one
finding for the whole run, in the post-run validator, beside the same question for
`data_format_version`. That measurement is what has to exist before the gate is armed: it says what
a narrower list would refuse, so arming it costs a number rather than a surprise.

It is deliberately **not** a per-scenario warning. Until a producer stamps an identity, every file
is unstamped, so a per-scenario warning would fire on every scenario of every run — and a warning
that always fires teaches people to skip warnings, which costs more than the measurement is worth.
The gate decides per scenario because exclusion is per scenario; the distance to a comparable
archive is a property of the archive.

## Two checks that make the stamp mean something

A stamp nobody ever compares is decoration. Two questions are asked of it, and neither is asked
in the hot path.

**From format 1.7.0 on, a file with no identity is REFUSED by name.** Below that boundary a
missing identity is history — those files were written before the block existed and a dated
attestation is what covers them. At or above it the producer HAS the field and left it empty,
which is malformed output. The damage without the refusal is that it is silent: the file
imports, resolves to `unknown`, and nothing names the producer that stopped identifying itself.
The boundary sits at 1.7.0 because both producers step 1.5.0 → 1.7.0 in one deployment and
1.6.0 never reaches production — so it is above every file an attestation may legitimately
claim and below every file that must speak for itself. A development file at 1.6.0 is caught by
neither, deliberately: the boundary fails closed rather than widening quietly.

**`collected_on` is compared, never interpreted.** The producing host is read from the
producer's own verbatim block and nothing resolves on it — an identity belongs to a DATA ROOT, so a move to another
machine is legitimate. It is kept for one question: has ONE identity been seen on TWO hosts?
That separates a RESTORE, where the same series continues on new hardware, from a COPY, where
two writers now assert one identity — and nothing in the data itself can tell them apart, which
is why the answer is a report rather than a verdict.

The comparison is derived at the INDEX rather than at import. The index sees every file for an
identity at once, where an importer mid-batch would compare against a stale picture and miss a
change that arrived inside its own run. The host is also READ from the block rather than stamped
beside it, unlike the identity, class and evidence: two of those are judgements that must never be
re-derived, while the host is neither judged nor decided on — so a stamp would be the same fact
written twice, and it would answer nothing on a file imported before the stamp existed, where the
block has carried the value all along. A file carrying no host contributes nothing rather than
an empty group: an absent value is not a second host, and counting it as one would report every
file predating the field as having moved.

## Where a certificate says what it READ

A certificate records which COMMIT produced it. Until now it said nothing about which DATA it
read, so one taken over development ticks was indistinguishable from one over production ticks —
and a certificate is precisely the artifact somebody believes months later, when the run itself
has been pruned.

Only ONE certificate family reads the archive at all. The live adapter, field study, signal feed
and security study certificates consume a venue or a socket, and for them `input_plane: 'stream'`
is the honest answer rather than a missing stamp. The **benchmark** certificate runs a scenario set
over archived ticks, and it now carries a `data_provenance` block beside `config_provenance` —
what it was configured to run, and what it actually read:

```json
"data_provenance": {
  "input_plane": "archive",
  "data_format_versions": "1.5.0,1.7.0",
  "server_clock_rules": "UTC+0h",
  "data_origin_classes": "production",
  "data_origin_evidence_grades": "attested,stamped",
  "input_files": 3,
  "unstamped_input_files": 2,
  "price_bases": "order_driven",
  "external_warmup_timeframes": ""
}
```

The two counts are what the joined strings cannot say: `data_origin_classes: "production"` alone reads
as a clean certificate, while `2 of 3 files unstamped` says how much of it may enter a measurement.

It is derived through the same function the run ledger uses. A second derivation of one answer is
the pair that eventually disagrees, and the half nobody reads is the one that decays.

**It follows the ledger's meaning of the count, and records no version of its own.** A benchmark
report generated before #647 counted in `unstamped_input_files` the files that were not
production-and-stamped, so a stamped external file counted there; from #647 on it counts the files
whose evidence grade is not `stamped`. A report generated before contract 79 names the two origin
entries `origin_classes` and `origin_evidence_grades`. The commit the report names says which side of
either change it is.

**Nothing is written retroactively.** A report produced before the block existed FAILS its
integrity check rather than being tolerated — the certificate suite already tells the reader to
re-run the benchmark, and a release re-runs it anyway.

## What a file LACKS — the declared deficiencies

The origin says WHO produced a file. It does not say what the file lacks, and that is what a
reader of a result needs: a venue's published history has real trades and no quotes, and a file
our own collector wrote under an older format may lack the receive time. So the lack is a closed
vocabulary of its own, `DataDeficiency`, and every value is declared beside it in
`python/framework/types/data_deficiency_types.py` — how it is established, what it costs a run,
and the check id its finding carries. A test holds the declarations complete against the enum.

| Deficiency | Established by | What a run reading it cannot say |
|---|---|---|
| `no_quote` | bid equals ask on every row | whether a fill crossed a spread |
| `no_arrival_time` | no `collected_msc` column, or only zeros | when a tick reached us |
| `arrival_time_reconstructed` | the two reconstruction fingerprints: every multi-tick second ending on .999, or the arrival time copied from the event time | a recorded receive time |
| `arrival_time_offset` | the median of arrival time minus event time outside 0–1,000 ms: a collector clock that drifted, not a delivery | when a tick reached us — a backtest orders the file by its event time |
| `missing_trades` | gaps in the venue's trade ids — a count always, a deficiency above 1 % of the id span or one run longer than five minutes | every trade the venue printed |
| `synthetic` | the producer's own `data_origin` on the signal envelope | anything about a market |

**Measured, never inferred from a version.** A data format version states what a collector was
configured to declare, and the reconstructed arrival times run straight through the middle of one
declared version. The tick index measures every file it scans — it reads each file in full anyway —
so a file imported before the vocabulary existed is measured on the next rebuild, without being
imported again. A file without an arrival time stores no `collected_msc` column at all; the reader
restores the event loop's own convention for "not recorded" (zero) when it loads one.

**Said once per run, counted.** The post-run validator gives one finding per deficiency present,
over every input file of every scenario, grouped by where the files came from:

```
NO QUOTE — 41 of 63 input file(s): bid = ask = traded price, so no fill crossed a spread
  → 17 collected at format 1.2.0 · 24 external
```

`synthetic` is the one value said BEFORE the run, per scenario (`data_synthetic`), because both
pipelines mount their signals through that check and an AutoTrader session has no post-run counter
of this kind. A run that read a venue's published history also gets `EXTERNAL DATA`
(`data_origin_external`) — such files are stamped by their converter, so they are not counted as
unstamped beside it.

## What is deliberately not here

- **Deduplication across two collectors capturing one symbol.** The origin stamp is its
  prerequisite and cannot be added to data already on disk; the policy itself is a separate topic.
- **A backfill of the identity into old files.** A value invented for an old file is
  indistinguishable from one that was measured, which is the property this exists to protect. A
  claim may be written — but only where the record says it is a claim.

**One known limit, recorded because a consumer depends on it.** Where a producer derives its
identity rather than minting one, the derivation has to distinguish the thing that WRITES, not the
thing it writes into. A fingerprint of a PostgreSQL cluster's `system_identifier` identifies the
cluster — so two instances writing to two databases inside one cluster produce the SAME identity,
and this registry cannot tell them apart. That is exactly the case a test instance beside a
production one creates. A derived identity has to be checked against the instances that will
actually exist, not against the ones that exist today.
