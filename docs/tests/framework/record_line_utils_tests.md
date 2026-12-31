# Record Line Utils Tests

`tests/framework/test_record_line_utils.py` — that a record kept as one append-only file, a JSON
document per line, loses only the line a write was cut off in. The file goes through
`python/framework/utils/record_line_utils.py`; the fixture productions (#576) and the checkpoints of
the behaviour comparison (#641) are kept that way. Runs under the synthetic `framework/_root` suite.

## Why a cut-off line is tested at all

The next line used to be written straight behind the cut-off one and was lost with it, and a write cut
off inside a character of two bytes made the whole file unreadable. Both lose more than the damage: a
fixture production that disappears no longer keeps its runs from being cleared, and a comparison that
disappears lets an older one answer for it.

## What Is Tested

| Test | Description |
|------|-------------|
| `test_records_read_back_in_their_order` | an absent file is an empty record; records come back oldest first, names with accents and dots included |
| `test_a_line_that_cannot_be_read_costs_only_itself` | a line cut off in its text, one cut off inside a character and one of another shape each read as nothing in their place, and the record appended after it is there |
| `test_a_separator_character_inside_a_value_ends_no_line` | a line or paragraph separator inside a value does not split the record |

What each store concludes from an unreadable line is tested with the store: the fixture catalog's
suite, and [Behaviour Comparison Tests](behaviour_comparison_tests.md) for the deploy that then reads
as not checked.
