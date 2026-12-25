# Cold Start Tests Documentation

## Overview

The cold-start suite validates the boot step that rebuilds this bot's resting orders from
broker truth (#355 Phase 2), the position book it reads back from its own carry-over, and the
say the decision logic gets in the matter (#493).

**Location:** `tests/autotrader/cold_start/`

All tests run offline. The executor is the **real** `LiveTradeExecutor` over a
`MockBrokerAdapter` — the adoption surface and the position counter are exactly what the boot
step writes to, and a stand-in would prove only that the stand-in works.

---

## The question the suite answers

Ownership, not existence, decides what may be adopted:

| | What the broker shows | Ownership decidable? | What happens |
|---|---|---|---|
| Resting order, our key, session known from the carry-over | yes | **yes** | adopted, internal id recovered, filed by TYPE (limit world or stop world) |
| Resting order, our key SHAPE, unknown session | yes | no | left alone |
| Resting order, no key | yes | no | left alone |
| A balance | yes | **no** — a coin carries no owner tag | never adopted here; declared capital instead |

And one row that is not about ownership at all:

| | Where it comes from | What happens |
|---|---|---|
| A spot POSITION | our own note, written by the session before | restored at boot, then held against the venue's balance |

At spot you have to remember your positions; at margin they sit in the market. That is the
whole reason the book exists — the venue cannot describe a holding as a position, so nobody
but us can testify to one.

---

## Test Structure

```
tests/autotrader/cold_start/
├── conftest.py                       ← real executor + mock adapter, carry-over store, RecordingLogger
├── test_cold_start_adoption.py       ← the boot step: what is adopted, what is refused
├── test_cold_start_state_store.py    ← the carry-over document and its index
├── test_position_book.py             ← the remembered positions: note, watcher, restore, cross-check
├── test_cold_start_hook.py           ← the algo's say: loosening only, and no case disappears
├── test_boot_wiring.py               ← what AutotraderMain writes, and when it refuses to
├── test_carried_readings.py          ← the readings follow the kind of run: the pure rule (#626)
├── test_carry_over_configuration.py  ← an open position under a changed configuration (#626)
├── test_book_closed_externally.py    ← a holding sold outside the bot: how its note ends (#627)
├── test_boot_read.py                 ← a fill the book does not hold, read from the venue at the start (#652)
├── test_boot_entry_booking.py        ← a buy the start can prove, booked as the stopped session's position (#652-B)
├── test_in_flight_adoption.py        ← a market buy still in flight at the start, followed to its end (#652-D)
└── test_bot_instance_lock.py         ← one bot runs once: the lock beside the carry-over (#598)
```

---

## What Each File Validates

| File | Focus |
|------|-------|
| `test_cold_start_adoption.py` | **Ownership:** an order from a session the carry-over knows is adopted and its internal id RECOVERED from the key's counter (not invented); a foreign client's key of the same shape, an order with no key, and a first-ever boot with no carry-over all leave the venue untouched. **Counter:** after adopting `pos_btcusd_1` the next minted id is `pos_btcusd_2`, and the carry-over alone lifts the counter when the predecessor's orders are already gone. **The right WORLD (#500):** an adopted STOP lands in `_active_stop_orders` at its TRIGGER and a STOP_LIMIT carries its limit price beside it — every adopted order used to be filed as a limit regardless of type, which made it adoptable but not manageable: the stop-world cancel and modify paths could not find it while `modify_limit_order` could, and would have amended its trigger as a limit price. **Refusals:** `operator_confirm` without a terminal refuses and stays flat (error pot), `auto` adopts and says nobody confirmed, an unreachable venue stops the boot rather than starting blind. **Dry run:** reports what it would adopt and adopts nothing. **A declared-exclusive account (#489, #499):** an order of another owner on the bot's own instrument is an error into the pot and the start holds its entries, the finding naming the order; one the operator accepted at an earlier start holds nothing again but is still said as a warning, while a new one beside it does and carries the accepted one along; on another instrument it is a warning, and without the declaration nothing is said |
| `test_position_book.py` | **A refused boot claims nothing:** the situation is filed but marked `applied=False`, a boot that proceeds marks it True, and the report carries the flag plus its derived skip reasons. **A damaged note degrades:** a corrupt enum value in the carry-over is reported and the session starts without the book instead of dying on its own note. **The note loses nothing:** every scalar survives the round trip, a PARTIALLY_CLOSED position does not return as untouched, the excursion extrema (#389) survive a constructor that would otherwise overwrite them, the incurred fee still counts toward the position and keeps its type, the entry executions are not dropped. The one field not carried is the entry tick index: it counts the opening session's ticks, so a restored position has none, and its trade no duration in ticks. **The watcher:** an unchanged book is not written again, a partial close / a moved stop / a new position each count as a change, and "nothing written yet" counts as one. **Restore:** a remembered position is back before the first tick, a margin session leaves the note alone and says so, a dry run restores nothing. **Cross-check:** more coins than the book claims is not a divergence, fewer is reported — and the book is NOT adjusted to fit |
| `test_cold_start_hook.py` | **Loosening only:** an accounted-for situation starts where the framework would have refused (and says so), a declining answer behaves exactly like no hook, and a declining answer cannot stop an automatic adoption. **Always told:** the hook is asked in `auto` mode too, and when only a stranger's order is resting, but not on an empty venue and not in a dry run; an answer of the wrong type is reported and read as "no". **The situation is complete:** the recovered order id, every skip reason separately, `is_clean()` in both directions, the resolved policy and whether anybody declared themselves present. **The contract:** a logic declaring a resting type must answer, a MARKET-only logic is not asked, a wrong arity is caught before the venue is queried |
| `test_boot_wiring.py` | **The event-loop seam:** a structural change writes once and then stays quiet, a hold over a found fill lifted in the session is written once, and the write no longer carries it (#652-D), a FAILED write is retried on the next pass (the watcher advances only on success), a moved stop waits for the tick cadence, and the cadence needs no clock — the first passes happen before one is injected. Nothing is written without permission (a refused or dry boot appends no key); the key, counter and protected key set all reach the store; a margin session passes `None` for the book (leaving a stored one alone) while a spot session with nothing open passes `[]` (a statement that overwrites); a failing store is logged into the session channel and swallowed. **The reported drawdown (#497):** the curve is written beside the book on every one of those points — it has no cadence of its own, because a write plus its index rebuild has no business in an event loop — and `persist_baseline=false` withholds it from the SUCCESSOR, at the read, since one switch governs both carried risk records — the writes carry it either way, as they carry the denominator. **Both boot reads honour a declared continuation (#358):** the early read that hands over the baseline and the cold-start step that reads the keys and the book accept the same predecessor document — one honoured without the other would adopt the book and miss the baseline. **The readings follow the kind of run (#626):** real money after a rehearsal starts fresh and its first write REPLACES the rehearsal's readings under its own stamp, in both account models; real money continues its own readings across a rehearsal, which writes none over them; a rehearsal continues a rehearsal; an unstamped carry-over is not continued; a new deployment starts fresh and is only said; the closing write follows the same rule, and a replacement still pending at the close carries the baseline so it is not erased. **The closing write carries the book as reported (#542):** the write before the cleanup still holds the extrema from before the last mark, the closing write the ones the session reported; a flat spot session writes `[]`, a dry run and a margin session no book. **The configuration rides with the venue claims:** a session placing real orders records what its claims were made under, a dry run leaves it alone. **A start whose boot read booked every fill (#652-B)** places no hold and hands none on. **A held start (#499):** it still persists, the venue claims included, and hands on what it holds over; without a reconcile nothing but the operator lifts the hold; an order an operator accepted earlier that still rests holds nothing and still stamps the money records; a clean start stamps nothing |
| `test_cold_start_state_store.py` | Round-trip of the payload fields; keys ACCUMULATE across sessions (an order can rest across several restarts) and a repeated key moves rather than duplicates; the counter only ever rises; the key list is capped; provenance (`written_by_run_id`) is recorded and is NOT the key — the file is named after the BOT. Damage degrades rather than stops: unreadable JSON and another bot's document are reported and treated as absent. **A declared continuation (#358):** the later stage reads the earlier one's document, the earlier reads and KEEPS what the later left (its first write would otherwise replace the later stage's book), a third profile is still another bot, and the envelope records the writer's declaration. **Another profile's claims are never replaced:** a document written under another name that holds an open position — or only session keys — is not overwritten, and one that claims nothing (what a dry session writes) may be started over. **Risk baseline (#356):** the record reaches the next PROCESS field for field, keeps its original stamp, stays re-derivable as a spot record after JSON (`value == quote + base x mark_price`), survives a save that does not supply it (the store's `None` convention — the book is written far more often than the baseline moves, so a `None` that overwrote would erase it on the first position that opened), and is absent rather than zero-valued on a first boot. **Reported drawdown (#497):** the same five properties for the REPORT's curve — peak, deepest decline and the percentage reach the next process, the percentage is CARRIED rather than recomputed from the two floats (the quotient is the smaller number on every run that recovered), a save that does not supply it leaves it alone, a first boot has none, and the baseline and the curve stay TWO records because they answer different questions. **Deployment (#497):** the curve's START is not the handover stamp — `taken_at_utc` is re-written on every write and walks toward the present, `curve_started_utc` is minted once — and the deployment identity survives a write that does not supply it, which is what lets N sessions be joined into one history. Everything else about the baseline is provable in memory; if the WRITE drops the field, the successor re-anchors at the drawn-down value and every unit test stays green. **Index:** describes every bot from one file, skips a damaged document instead of failing wholesale, goes stale when a bot is REMOVED (the row count catches what mtimes cannot), and is named `<store_id>_index.parquet`. **The readings' kind (#626):** the stamp survives the disk, a write without readings leaves the stamp and the readings alone, a replacing write takes absent readings as absent, and a document from before the stamp has none |
| `test_carried_readings.py` | **The readings follow the kind of run (#626):** a session continues the carried drawdown curve and risk baseline only when a session whose orders went the same way wrote them — rehearsal after rehearsal and real money after real money continue, a change of kind in either direction does not; an unstamped carry-over (written before the kind was recorded) is not continued; `persist_baseline=false` comes first, nothing carried is nothing to continue, and a new deployment starts fresh whatever wrote them. **Who may write:** only a rehearsal over real money's readings writes none of its own, unless it begins a new deployment. **What is said:** the sentence names both kinds and the rule, and stays empty where nothing needs saying |
| `test_carry_over_configuration.py` | **The comparison (#626):** both rendered profiles projected onto the composite key under the definition the start runs with — the same configuration is one composite, a strategy parameter changes the strategy part, a safety limit the conditions part, the account currency the account part, and a neutral value nothing; a declared partner is exempt; claims without a recorded configuration, a record the run-config store does not hold, and a session that could not be rendered are not compared, and neither is a composite definition that cannot be loaded — it must not end a restart over an open position; nothing carried is nothing to compare; a field an update added exists on one side only, counts as a change and is marked so (case 3 of the rule). **Where a value comes from (#674):** read from the layer map the loader recorded, for a session loaded through the real loaders over the test's own files — the profile, the workspace override or the shipped base layer of `app_config.json`, the broker's entry in `market_config.json` likewise, a code default, a value the start resolves (the account currency and both run axes, a check a mock adapter switches off) and one the profile sets itself, and a flag the session was started with; a currency of the balances takes the layer of the whole; a setting over several values takes the highest layer among them; a value the starting session does not hold has no origin, and the refusal says so; every changed value has an entry; a session whose map could not be built names its values with an unknown origin, never "no origin", and still names what the start resolved. **The refusal:** names the deployment and the run it continues, every changed value with before, after, part and origin, what is still open, and the three ways on — and, for a value only one side holds, that no file can restore it. **The decision at the boot, in both account models:** a changed strategy over a spot position and a changed condition over a margin resting order are refused with nothing applied; `--accept-composite-change <key>` with the key the refusal printed lets the start through with a notice and a `composite_change_accepted` finding that names the cost (two series), a key naming another composite is refused with a line saying so, and a flag left behind after an accepted change never accepts the next one; a change with nothing open begins a new stretch; the flag without a change is ignored with a note; an open position that could not be compared starts with a `carried_configuration_not_compared` finding; a declared partner continues across its changes; a dry run compares nothing. **The next start needs nothing:** the store keeps what the claims were made under, and a successor compares against the accepting start. **An accepted change and its twin (#628):** the notice and the finding say when the composite it accepts has no backtest twin, and say nothing about twins where the named backtest runs the same strategy |
| `test_book_closed_externally.py` | **A note declared closed outside the bot (#627):** a named note whose coins the account no longer holds is taken out of the book before the cross-check, never reaches the open positions, and is booked once at the session's first instant — at its entry price, `close_reason: closed_externally`, `exit_observed` false, stamped by the canonical clock, with no balance moved; its id is never minted again, #626's comparison gets the carry-over without it, and the other notes are still held against the balance. **The venue has to confirm it:** a note whose coins are still there stays with a warning, a SHORT note cannot be confirmed and stays, an id the book does not hold closes nothing. **Where it does not apply:** a margin session and a dry run book nothing, and the portfolio refuses a note outside spot mode (both account models). **The way out is named:** the shortfall ERROR names the flag and the note — only a note the shortfall could cover |
| `test_boot_read.py` | **A fill after the kill (#652):** a start reads the venue's closed orders since its carry-over was written, and an entry of its own the book does not hold holds the session's entries (`unbooked_fill`) — the strategy does not buy it again; the balance is then read with an empty book too, and its line says the coins beyond the book may be that fill; a clean start reads and holds nothing; another session's key is not ours. **What the book already holds:** the entry of a restored position (matched by its venue reference) and an order answered before the write are accounted for. **Orders open at the write:** the read reaches back to the oldest of them, and one that filled just before the write, unseen, holds. **Unclear evidence holds too:** a close the book does not know of, a partial fill, a fill inside the clock-skew margin of the write, and a read that gave up. **An order still in flight at the start:** a market order of ours the venue still works holds the entries, its fill may come yet; another session's holds nothing. **Where nothing is read:** a first start, a dry run and a margin session. **The hold:** an attended yes lifts it, a no keeps it, and a restart measures against the same write, so it cannot step past the fill. **The carry-over:** the open orders and the held start are read back, a write that does not state the hold leaves it, a lift clears it, and an order a start adopted counts as open from its adoption. The write instant is dated back in each test, because the store stamps it with the wall clock |
| `test_boot_entry_booking.py` | **A buy the start can prove is booked (#652-B):** a resting limit buy that filled while no session ran becomes the position the stopped session would have written — its id (`pos_btcusd_<counter>` from the wire key), the venue's average price (not the limit price), the venue's fee, the close instant as its entry time, `limit` or `market` as its entry type — and holds no entries; no balance moves (the seed already holds the fill) and the fee stays out of the new run's totals; the counter floor rises above its id. **What stays held, with its reason on the fill:** a sell, an order with no reported fee or no average price, an account that moved between the seed's balance read and the start's own (compared exactly, so even a movement of 1e-10 holds), an order the venue still lists open, a sell of ours still open at the venue beside the buy, a buy beside a sell of ours in the same read, a buy beside a smaller restored short it may partly have closed, an incomplete read, and any fill while an earlier hold of this kind stands. **A mixed read:** one buy booked beside one fill held — the hold names only the held one. **The book the start speaks about:** the algo's situation lists the booked position, and the cross-check finds no shortfall. **The fee:** a limit is charged as a maker and a market order as a taker, at the venue's cost, stamped with the venue's instant, with the model's estimate kept beside it. The seed is the account after the fill, as a real start reads it before the cold start |
| `test_in_flight_adoption.py` | **An order still in flight at the start (#652-D):** a market buy of ours the venue still works is adopted under the id its key names — tracked by the request processor with no submission instant, recorded as `adopted` and counted in `orders_adopted` — and still holds the entries, the hold naming the order's size and what of it executed. **Not adopted, held for the operator:** a sell, a part already executed (its executed lots carried), another instrument, an id the book already holds, a buy beside a restored short or beside a sell of ours that executed anything (closed in the read, or open with a part executed), and anything at margin; a buy beside a sell of ours still open with nothing executed is adopted (beside a resting one the hold lifts by itself, beside one in flight the sell keeps it). **Its fill:** the poll books it, opens the position and moves the balance; nothing is sent again (adopted, then filled); a fill between the open-orders read and the closed-orders read is booked once. **The hold lifts by observation** once every adopted order ended filled, or ended by the venue without a fill, with the *Entries lifted* log and alert; it stands while the order still works. **What keeps it:** an incomplete read, another fill the book does not hold, an ending unaccounted for or undelivered (a later answer does not undo it; a warning alert says the hold stays, and none comes once the hold no longer stands), one of two orders still working, and an ending of another order. Every ending of an order is judged, observed or not |
| `test_bot_instance_lock.py` | **One session per bot (#598):** a second start of the same bot is refused while the first holds the lock beside its carry-over, and the refusal names the bot, the symbol, the holder's process, its run once minted, and the lock file; another bot on the same machine starts; the lock is free once released and readable by its owner alone. **Another process:** a holder in a second process refuses the start while it lives and frees the lock the moment it is killed with `kill -9` — there is never a stale lock to clean up. **Two code trees:** two working directories on one data home share one lock, which is what refuses a deploy's new tree while the old session still runs; without a home each tree has a lock of its own, the limit the data home exists to close |

---

## Key Mechanisms Tested

### The recovered id

A wire key carries only the session discriminator and the counter (`p8b3f_47`) — Kraken allows
18 characters, so the readable internal id never goes on the wire. The id is rebuilt as
`pos_<symbol>_<counter>`, and the symbol comes from the profile: one profile is one symbol.

### Why the carry-over is required, not a convenience

Without it, "an order my predecessor placed" and "an order some other client placed on this
account" are the same observation — the venue's open-order list is account-wide. The first-boot
test pins that: with no carry-over, even an order carrying our exact format is left alone.

### The book is memory, not adoption

Restoring a position needs no tick and no clock: every field was known when the position was
opened, so the note is materialised straight back. The `__post_init__` of `Position` seeds the
excursion prices from the entry price unconditionally, which would silently discard restored
extrema — the projection assigns them after construction, and a test names that trap so a
future simplification cannot quietly undo it.

Restored fees are attached to the position but never re-counted into the new run's cost
tracking. The fee was charged to the run before, so the *trade's* net P&L carries it while
this run's fee total does not — an asymmetry the cold-start report block states out loud.

### The note covers Position, and a test says so

`Position` and `PositionCarryOver` describe the same thing and nothing in the language makes
them agree. The failure mode is silent: a field added to Position stops surviving restarts,
and the first symptom is a report that looks complete. So every Position field is either
carried or listed in `NOT_CARRIED` with a reason — adding one without deciding turns the
suite red. The reverse direction is asserted too: a note field with no counterpart would be
restored into nothing.

### The hook may only loosen

The framework's refusal is the floor. `accounted_for=True` lifts exactly one refusal — the
unattended `operator_confirm` case, the only place where the framework declines for lack of an
answer rather than for lack of knowledge. It never overrides an operator who answered in
person, and it can never make the framework refuse: an algo able to lock itself out of starting
would be a failure mode invisible from outside.

A yes also has to be SPECIFIC: it must name every adopted order and give a reason, or it is
not honoured — asserted in both directions (a yes naming nothing, a yes naming only some, a
yes without a reason, and a complete yes that is honoured).

The hook is asked on every boot that found anything, including `auto` mode where there is no
refusal to lift — because `auto` is what an unattended thirty-day run uses, and a hook that
only fires at a refusal would be silent in exactly the case it exists for. The answer is
recorded either way: the situation reaches the session channel and the run record whether the
algo accounted for it or not, so "the algo said it was fine" can never look like "nothing was
found".

### The refusal is the feature

Unattended plus confirm-by-default would mean a bot that silently stops after a 03:00 restart.
It refuses instead and stays flat, which is a state an operator can find in the morning — and
the refusal reaches the session error pot, so the run cannot grade green.

---

## Running the Tests

```bash
python -m pytest tests/autotrader/cold_start/ -v
```

Launch entry: `🧩 Pytest: Cold Start (#355)`.
