# The configuration a run was commissioned with

A run's record can say that a configuration **moved** — a deployment's history marks the session
where the strategy's parameters changed, or where the rest of the profile did. What it could not
say was *what* moved, because the record carries two pointers, a file name and a content id, and
nothing served what they point at. This route is what they point at: the configuration file,
parsed, as it stood when the run started.

**Routes**

```
GET /api/v1/reports/runs/{run_id}/config
```

**What is not here:** what the run did with it. The figures are on
[run summary](/api/v1/docs/run-summary) and in the run list; which scenarios actually ran is on
[scenario details](/api/v1/docs/scenario-details). What the run ran with once the application's own
settings and every default were merged in is [rendered config](/api/v1/docs/rendered-config). The broker's rules are not in this body either
— a configuration names a broker, and what that broker's specifications were is
[broker](/api/v1/docs/broker).

## The fields

| Field | Meaning |
|---|---|
| `run_id` | the run this configuration was served for |
| `configuration_name` | which file it was, by its path in the project; null on a run recorded before contract 77 whose file is not known any more |
| `config_snapshot` | that file's name alone, as the run's header declared it |
| `config_id` | the content fingerprint of that configuration |
| `config` | the configuration itself, parsed |

## The body is the file, parsed

`config` is the configuration's own content as JSON. Parsed rather than handed over as text,
because a consumer comparing two runs wants the difference in the **values**, not in the
whitespace.

Its shape is the shape of whatever started the run: a scenario set for a backtest, a profile for
an AutoTrader session. [Run kinds](/api/v1/docs/run-kinds) says which of the two you are holding. A
backtest given a stress variant is served the variant with its base, described below.

On a scenario set, `config.scenarios` is the **declared** list — every scenario the configuration
names, the ones carrying `enabled: false` included. It is not the list that ran. A disabled
scenario appears here and in no other section; one that was enabled but refused before it started
appears here and on [scenario details](/api/v1/docs/scenario-details) with its reason.
[Run summary](/api/v1/docs/run-summary) states the difference as numbers, so the three lists never
have to be compared by hand.

Where on disk the file was read from is never served. A file can also hold an absolute path itself, such
as a strategy given as a file. That value is served relative to the repository it lies in, otherwise as
its file name, so a body holding one does not hash to its `config_id`. A path inside a sentence, such as
a comment, is text and served as it stands; a text that begins like an absolute path is read as one.

## A sweep's combinations are served their base set

Every combination of a parameter sweep names the sweep's base scenario set, so `config` is that set
before the combination's parameters were applied — the same body for every combination of one
sweep. What sets a combination apart is on its row in [sweeps](/api/v1/docs/sweeps):
`sweep_params`, the parameters that make it the combination it is, and `strategy_config_json`, the
strategy configuration it ran.

## A stress variant is served with its base

A backtest can be given a **stress variant** instead of a scenario set: a small file that names a
scenario set as its base and lays a stress test over every scenario of it. Such a run's source is
the two together, so `config` is the variant file with the base's whole content under
`base_scenario_set_content` — its `scenarios` are there, not at the top. `config_snapshot` names
the variant file, and `config_id` is the id of the pair: it moves when the base changes, even where
the variant file did not.

```json
{
  "base_scenario_set": "my_eurusd_set.json",
  "variant_kind": "stress_variant",
  "stress_test_config": { "reject_open_order": { "enabled": true, "probability": 0.33 } },
  "base_scenario_set_content": { "global": { "…": "…" }, "scenarios": [ "…" ] }
}
```

## `config_id` is an identity, not a handle

It is a SHA256 over the file's normalised content — for a stress variant, over the variant and its
embedded base together. Two runs naming the same id were given the same file, and a changed file
mints a new one; a changed base mints one for its variant too.

It names the **input**: what the run was given, before any layer was merged into it. A run
resolves a rendered form from that input — the layers merged, every default filled, the broker's
entry beside it — and records that separately, as `rendered_config_id` on its
[run header](/api/v1/docs/run-header): a session its rendered profile, a backtest its rendered
scenario set with one section per scenario, and every combination of a sweep its own. That form is
served by [rendered config](/api/v1/docs/rendered-config), with the source of every value. For a sweep's combinations, [sweeps](/api/v1/docs/sweeps) also
serves a fingerprint of the simulator settings merged in under the file, as `profile_hash`.

It is served here as well as in the run list, so you can assert that the configuration you received
is the one the index attributes to this run rather than trusting the join. Nothing on this API takes a
configuration id as a parameter; it is for comparing, not for fetching.

It is **empty** on a run that started before the configuration store existed, and on a run whose
configuration could not be registered. Those are also the runs this route refuses.

## Comparing two sessions of a deployment

A deployment's session history marks where something moved: `strategy_changed` when a session's
strategy parameters differ from the previous session's, `operation_changed` when the rest of the
profile does. Those marks say **where**. This route says what the profile *file* held: fetch the
configuration of the session before the mark and of the session carrying it, and compare the two
bodies. For `strategy_changed` that is the answer. `operation_changed` is computed from the profile
as the session loaded it, so it also moves with what lies outside the file — the application's own
defaults merged in under it, or an option the session was started with — and no body served here
contains either: two identical bodies beside an `operation_changed` mark mean the change lies
there. The sessions' rendered forms hold it: compare the two on
[rendered config](/api/v1/docs/rendered-config), which also says who set each value. See
[deployments](/api/v1/docs/deployments).

## Three refusals, and the second one is ordinary

| `error` | What it means |
|---|---|
| `run_not_found` | the identity is unknown — no such run in the run index |
| `config_snapshot_missing` | the run exists, and its configuration cannot be resolved |
| `artifact_unreadable` | the configuration is on record, and its copy is damaged |

The second is a normal state rather than a defect. A configuration is filed before the run's
header names it, so a run that names one has filed it. But a run older than the configuration
store carries no content id at all, and neither does one whose configuration could not be
registered: a store that cannot be written costs the run this answer, never the run itself.

They are deliberately separate, and this route keeps its own causes rather than the four a report
section answers with: a configuration is registered at a run's **start**, a report section written
at its **end**, so a missing configuration says nothing about whether the run reported. The whole
refusal vocabulary is in [errors](/api/v1/docs/errors).

## Reading it beside the file on disk

[The directory](/api/v1/docs/directory) lists every configuration file that can start a run and
says what each one declares **now**. This route says what one run was handed **then**. The two
disagree the moment the file is edited, and that is the point: the file a run was given is frozen
with the run, and the file on disk goes on changing.
