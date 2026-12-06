# When the Venue's Account and the Bot's Book Disagree

A bot keeps its own book: the positions it opened, the orders it sent, the session keys it sent them
under. The venue keeps the account: the balances, the open orders, the closed ones. Most of the time
the two agree, because the bot made every change the venue shows. When something happens that the bot
did not do or did not see — a crash between an order and its fill, a sale by hand at the venue's
website, an order of another program on the same pair — they part, and the next start or the running
session has to decide what to believe. This document is the one place that says what the bot does in
each such case and what the operator does about it; every other document links here.

Not in this document: how a session stops and what it does with its orders at the end
([Session End](../architecture/session_end_policy.md)), how a write whose answer was lost is resolved
([External Connection Policy](../architecture/external_connection_policy.md)), and a margin account,
whose positions come back from the venue itself (#209).

## The guideline: the account is the bot's alone

**The bot's account at the venue is its own, and nobody trades on it by hand.** It is the established
practice — one account, or sub-account, per bot — and the premise the bot is built on: at spot a balance
carries no owner, so coins bought or sold beside the bot cannot be told from the bot's own, and every
risk limit then measures a foreign denominator. Where the account is shared anyway, the profile says so
(`capital.exclusive_account`, see [Capital and Safety](autotrader_capital_and_safety.md)), and the cases
below still hold.

**A divergence is resolved one way.** The bot holds safely — it holds its entries, or reports an ERROR —
and a person resolves the case with an explicit act at a start. The bot never adopts or closes anything
from activity it cannot attribute by its own key.

## The cases

| What happened | What the bot sees | What it does | The operator's way out |
|---|---|---|---|
| A crash between an order and its fill | a fill of its own key that its book does not hold | a buy it can prove is booked as the stopped session's position; anything else holds its entries | reconcile by hand, then start once with `--attended` and lift the hold |
| A market order of its own still working at the start | an order of its own key in flight | holds its entries — its fill may come yet; a buy with nothing executed is adopted and followed: its fill is booked as it comes, and the hold lifts by itself once the order has ended with an outcome the venue reported | as above, where the hold does not lift by itself |
| A resting order of its own filled while no session ran | a closed order of its own key with a fill | a buy is booked; a sell holds its entries | as above |
| A resting order of its own cancelled by hand while no session ran | the order is gone from the open orders | nothing to adopt; the order is simply gone | — |
| A resting order of its own still resting | an open order of its own key | adopts it, and polls it on | — |
| The holding sold by hand | the account holds fewer coins than the book's long positions claim | an ERROR (the session ends with exit 3); the position is restored as it stands | start once with `--book-closed-externally <position_id>` |
| Coins bought or deposited by hand | the account holds more coins than the book claims | adopts nothing; says the coins beyond the book are not its own to use | — |
| Orders of another owner on the bot's instrument, the account declared exclusive | open orders without a key of the bot's | holds its entries | accept them at a start with `--attended`; the hold also lifts once a completed reconcile shows them gone |
| Orders of another owner on another instrument | open orders without a key of the bot's | a warning, where the account is declared exclusive; nothing otherwise | — |
| An answer of the venue lost during a session | an order whose outcome it does not know | asks the venue, never sends it again | — |
| Something changes at the venue during a session | the reconcile's picture of orders and positions | reports the divergence (`ghost`, `orphan`, `stale`) and corrects nothing | read the report, act by hand |

The rows of a start are the cold start's (#355, #499, #627, #652); a session's are the reconcile's
([Live Execution](../architecture/live_execution_architecture.md), *Fill Detection & Reconciliation*).
A new case enters this table in the same change that gives the bot an answer for it.

## A fill the book does not hold

A session stopped between sending an order and its fill — killed, crashed, or a stop whose wait ran out
— leaves the coins at the venue and nothing in its book. The supervisor starts the next session, and
before it would have bought again: it read only the venue's open orders, and a filled order is closed.

So a start on a real venue, at spot, reads the venue's closed orders since its carry-over was last
written — the *boot read* — and files every fill of its own against the book that carry-over holds:

```
🧬 Cold start: the venue's closed orders read from 2026-12-03 23:59:53 UTC — 1 fill(s) of ours, 1 the book does not hold
❌ Entries held: the venue filled 1 order(s) of ours that the book written at 2026-12-03 23:59:58 UTC does
   not hold: BUY 0.001 BTCUSD (order OQX3…, closed 2026-12-03 23:59:59 UTC, unbooked_entry: it opens a
   position the book does not hold). The session manages and closes what is its own and opens nothing new.
```

The carry-over is written after every change of the book, and it keeps the orders open at each write,
so the read reaches back to the oldest of them: an order whose answer had not arrived, or a resting
order the poll had not read yet, can have filled just before the write. A margin of a few seconds
around the write (`autotrader.cold_start.boot_read_skew_s`) absorbs the difference between our clock
and the venue's; a fill inside it that nothing else explains is filed *unclear*, and holds like an
unbooked one. So does a read that could not finish, and so does a market order of its own the venue
still works at the start (*in flight*): its fill may come yet. Whatever the start cannot account for,
it never buys a second time.

### A buy the start can prove is booked

The commonest such fill has nothing unclear about it: a resting limit buy of the bot's own filled while
no session ran. The venue's closed-order record names it by the bot's key, with the executed volume,
the average price, the fee and the close instant — the very fields a live fill is booked from. So the
start books it as the position the stopped session would have written down, under the id that session
minted, and holds nothing over it:

```
🧬 Cold start: 1 entry(ies) booked from the venue's execution — a fill of the stopped session, at the
   venue's price and fee; the account's balances already hold it, so none is moved:
   pos_btcusd_48  LONG 0.0012 BTCUSD @ 91204.1 (fee 0.27 USD, closed 2026-12-03 23:59:59 UTC, limit p3f9a1c_48)
```

It books a fill only where nothing else is in doubt, and holds otherwise, naming why on the fill:
- a **buy**, filled whole, with its price, fee and close instant reported — a sell at spot could close
  part of a restored long or open against one, and nothing on the wire says which;
- the read complete, and no earlier hold of this kind standing (its read reaches back before the
  book's write);
- the order not also listed open at the venue — a fill between the start's two reads would otherwise
  be booked twice;
- no sell of its own on the instrument in the same read or still open at the venue — it may be this
  buy's close — and no smaller restored short the buy may partly have closed;
- the account unmoved between the balance read that seeded the session and the start's own — the seed
  then already holds the fill, so the position moves no balance.

The fee is not counted in the new session's fees: its account was seeded after the fee was paid. The
position carries it, and so does the trade when the position closes. The booked fill keeps its class
in the cold-start record (`unbooked_entry`, what the read found) and names the position it became
(`booked_position_id`, what the start did). A close of its own the read finds, and a sale by another
owner, are not booked: they hold.

### An order still in flight at the start

A session killed a moment after it sent a market buy can leave the order still working at the venue
when the next session starts. Its fill may come any second, so the start holds its entries over it, as
over any fill it cannot account for. But it does not leave the order alone: a market buy of its own,
on the bot's instrument and with nothing executed yet, is *adopted* — taken over as an order of this
session, under the id its key names — and followed like any market order the session sent itself:

```
🧬 Cold start: 1 market buy(s) of ours still in flight adopted — pos_btcusd_8. The poll books each fill
   as it comes; the entries stay held until every one has ended with an outcome the venue reported.
✅ Entries lifted: the orders of ours in flight at the start have ended as the venue reports them
   (pos_btcusd_8 filled); the book holds what they executed.
```

Its fill is booked at the venue's price and fee and moves the balance, as a fill does: the order was
still open when the start read the venue's open orders, which is after the balance read the session
was seeded with. Should the fill timeout run out first, the session reads the order's status and
cancels it if it still works, as for any market order of its own. Nothing is ever sent again.

Where the hold stands over such orders and nothing else, it lifts by itself once every one of them
has ended with an outcome the venue reported — filled, or cancelled, expired or refused without a fill
— and the next carry-over write no longer carries it. An ending that says the venue was not asked
to the end (*unaccounted*) leaves the hold for the operator, and a warning alert says so, since the
start's alert promised the hold would lift by itself. So does everything the start does not adopt: a
sell, which at spot may close part of a restored long; an order with a part already executed; a buy
beside a sell of its own that executed anything, or beside a restored short, which may be a close; and
an order whose id the book already holds. A sell of its own still open with nothing executed, such as
a restored long's protective exit, does not stop the buy from being followed.

### What still holds

A fill the start could not book holds its entries (`unbooked_fill`): the session manages and closes
what is its own, cancels its resting entries, and opens nothing new. Except over orders in flight the
start adopted (above), the hold does not lift by itself, and a restart does not lift it either — the
next start measures against the same write and finds the same fill. To end it:

1. Read the fill in the start's cold-start record and in the venue's own order history.
2. Reconcile the account by hand — the coins are there, the book does not know them.
3. Start once with `--attended` and answer yes when the start asks to lift the hold.

A dry run reads nothing at the venue, and a margin session does not read: its positions come back
from the venue itself.

## After a holding was sold by hand

The bot is down, the price moves, and the operator sells the holding at the venue's website. At spot
the bot's position is its own note in the carry-over, not something the venue knows, so nothing ends
that note: every following start finds the book claiming coins the account no longer holds, logs an
ERROR (the session ends with exit 3), and restores the note. The strategy then believes it still
holds the position, and a restart under a changed configuration stays refused because the note
counts as open.

**Start once with `--book-closed-externally <position_id>`**, the id the ERROR names (repeat it for
several notes):

```
❌ Cold start: the restored book's LONG positions claim 0.004 BTC but the account holds 0.0 — 0.004 short.
   … If its holding was sold outside this bot, start once with --book-closed-externally and the note:
   pos_btcusd_7
```

The start honours it only where the venue confirms it: the account must no longer hold the coins the
named notes claim, or they are restored as they are and a warning says so. A confirmed note never
reaches the strategy; it is booked at the session's first instant as a trade with
`close_reason: closed_externally`:

- **at its entry price, with `exit_observed: false`** — the bot never saw the sale, so its gross P&L
  is zero by construction and its fees are the entry's. The sale's real price and fee stand in no
  record of the bot; the trade's P&L therefore differs from the account's change by the result of
  that sale. Pricing it at the market of the moment of the start, possibly days later, would invent a
  result nobody realised.
- **without moving a balance** — the session read its balances from the venue, which already shows
  the sale.

The run header records the ids as typed (`origin.book_closed_externally`), and the session's warnings
carry `book_closed_externally`. The next start, without the flag, finds a covered book and is clean.
Left in a service unit the flag closes nothing later, because position ids never come back. A dry run
and a margin session ignore it: the first restores no notes, the second reads its positions from the
venue.

The operator's word stays the evidence for this case: a sale made outside the bot carries no key of
the bot's, so matching it to a note by instrument, side and lots would be a guess. Why the bot does not
decide it alone stands below, in *Why the bot does not decide alone*.

## Why the bot does not decide alone

Every case above that involves a person's act at the venue ends with the bot holding and the person
deciding. That is a choice, made once and kept (2026-12-06):

- **The established systems lean the same way.** freqtrade books from the venue the orders it placed
  itself; NautilusTrader generates the fills a reconciliation finds missing — by default, behind a setting
  that switches it off — and holds a strategy while a venue's report stays unresolved; reconciliation
  software leaves an ambiguous match to a person rather than picking one.
- **A foreign trade carries nothing that names the position it belongs to.** The bot's own orders carry
  its session key, so a fill of its own can be filed exactly (#652). A sale by hand carries none: it could
  be matched to a position only by instrument, side and size, and when two positions are alike, or the
  venue no longer keeps the original sale, the match picks the wrong one.
- **A held session costs an opportunity; a wrong booking costs a record.** The bot never buys a second
  time on a book that may be missing a fill, and never closes a position on evidence it cannot attribute.

## Related

- [Unattended Operation](unattended_operation.md) — the supervisor, the stop, the alerts the holds send
- [Capital and Safety](autotrader_capital_and_safety.md) — the exclusive account and what it lets the
  start check
- [Live Execution](../architecture/live_execution_architecture.md) — the cold start and the reconcile
- [Cold-Start Tests](../tests/autotrader/cold_start_tests.md) — the cases above, pinned
