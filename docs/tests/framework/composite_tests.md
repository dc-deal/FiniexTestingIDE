# Composite Key Tests

`tests/framework/composite/` — which accounts ran the same strategy under the same conditions, and
may therefore add up to one result (#615).

Run: `python -m pytest tests/framework/composite/ -v`
Launch entry: `🧩 Pytest: Composite Key (All)`

---

## What this suite exists to catch

A run's accounts are folded into one result only when they share a composite key. The key is a
projection of each account's rendered configuration through the composite definition, so a wrong
projection either joins accounts that ran different strategies — a sum no strategy produced — or
splits accounts that ran the same one.

| Failure | What it costs |
|---|---|
| A defining value does not reach the key | Two strategies fold into one result |
| A neutral value reaches the key | One strategy splits over windows, symbols or balances |
| The floor can be loosened by a file | A backtest joins real money, or spot joins margin |
| A value no rule reaches | A decision nobody made — it counts as defining, which can only split |
| A rule that reaches no value | A rule for a value that no longer exists |
| A comment, a resolved type path or `12` against `12.0` moves the key | The same strategy reads as two |
| One value under two paths, or written empty where the other document writes nothing | A backtest and the session it should match get two strategy parts |
| A shipped configuration stops loading and drops out of the scans | A value nobody classified passes unseen |
| The definition a run's keys were made under is not kept | An old run's keys can no longer be read again |
| A start holds its strategy against the wrong part, or calls a sweep a twin | A session is taken for a tested strategy it is not |

Not here: where the key is checked — the refusal of a set, the ledger row — which later steps of
#615 add with their own tests; and what a run keeps of its twin pairing, which #628's record adds. The header fields that name the frozen definition are held where each
pipeline writes its header: `tests/framework/rendered_config/test_rendered_scenario_set.py` for a
backtest and `tests/autotrader/integration/test_autotrader_mock_session.py` for a session.

## The tests

`test_composite_definition.py` — the definition file and its model:

- the shipped definition loads, with rules for both pipelines; a stress block is excluding in both;
  a section's comment is no rule
- a rule for a floor path, the floor tier itself, a rule that is no path, an unknown section or an
  unknown tier is refused
- the workspace override changes one rule and keeps the rest, and cannot loosen the floor
- each pipeline's section has its own fingerprint, so an edit of the session half leaves every
  backtest key as it was

`test_composite_key_builder.py` — the projection, over small hand-built documents:

- **What joins and what splits:** a neutral value joins; a defining parameter splits the strategy
  part only, a defining condition the conditions part only; the floor splits whatever the definition
  relaxes; the account part takes the resolved currency and the account model; the run axes split a
  rehearsal from real money; an unclassified value splits; the key carries the definition and the
  version
- **What reads alike:** an integer and a float of one value; a bool is no number; a comment at any
  level; a type path a factory resolved on one machine against the configured one
- **The excluded member:** a stress test that is switched on excludes the account without moving
  its key; a stress block with every test off is no stress test; an excluded member belongs to no
  composite
- **The changed values:** every differing value is named in path order with its tier and part, a
  neutral one with no part; a value only one side holds is a change
- **A session document:** its blocks are lifted, and its kind is no value; a setting leads back to
  its path in the document — a block's value under `blocks`, the signal source by its one name
- **A stop's settings:** the `shutdown` block moves no part of the key, so a changed timeout is no
  changed composite
- **One signal source in both documents:** a backtest scenario without a source, a live session
  without a feed and a mock session with an empty one give one strategy part; one source written in
  both documents gives one part, and another source splits it

`test_composite_catalog_completeness.py` — both directions over what the shipped configurations
render: every scenario of every scenario set the loader accepts, and every AutoTrader profile.

- the scans leave out exactly the scenario sets written to be refused by the loader, named; any
  other set that fails to load, any scenario or profile that fails to render fails the test
- every value has a tier — a floor path or a rule reaches it
- every rule of the definition reaches a value
- the floor's document paths are in both kinds of document
- **The register of one value under two paths:** each registered path is one a shipped document of
  its kind writes, and it is read under its name only; each name is one every kind of document
  writes; every name whose empty value counts as absent is a registered name the documents hold

`test_composite_definition_freeze.py` — the definition frozen at a run's start, for both kinds of
run: a frozen definition is named with its fingerprint and key version; a store that refuses the
write — a full disk, a held index — leaves only the id empty and says so in the run's log; a
definition that cannot be loaded leaves every field empty and says why

`test_twin_pairing.py` — the start's comparison with the backtest a profile names (#628), over real
renderings: a mock profile, and its own strategy written into a scenario set loaded by path.

- **The four states:** the same strategy is *same*; a changed parameter is *different*, naming the
  setting with the set's value first; no backtest named is *not declared*; a missing file, a sweep —
  named by path or by its bare file name — a file name several files have, a set running two
  strategies and a session whose configuration was not rendered are *not checked*, each with its
  reason
- **Both account models:** a session and a set on one market model pair — spot (Kraken) as margin
  (MT5)
- **What is no twin:** a scenario under a stress test and one of another market model are left out
  and named; a set run only under stress, a set of another market model only, a set allowing order
  features beyond its venue and a session under a stress test itself are *not checked*
- **What the start says:** every line is informational, and a twin that differs, cannot be checked
  or is not named on a `regular` profile is a finding with its check id; the same strategy and a
  missing declaration on a fixture or a certificate raise none; a comparison that raises is held as
  *not checked*
- **What the run keeps:** the named set's file and rendered document are frozen without counting a
  run of the set; a store that cannot be written leaves both ids unnamed; the record names the set
  by its file name, and what was not determined is null

`test_strategy_lifecycle_chain.py` — the strategy lifecycle as the repository ships it for
`CORE/trend_channel_reference` (#628): the files are loaded, nothing is run.

- **Every profile runs the confirmed strategy:** the dry-run profile and the real-money template
  name the confirmation set, pair with it as *same* with nothing left out, and trade its symbol on
  its broker
- **Each set builds on the one before:** the sweep varies the backtest; the confirmation is the
  backtest with one point of the grid written in, and nothing else changed; its week comes after
  every window the sweep saw; the stress variant lays a stress test over every scenario of the
  confirmation
