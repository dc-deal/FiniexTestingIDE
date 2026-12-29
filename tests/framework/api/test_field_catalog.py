"""
The field catalog: every covered field has its words, and one key keeps one meaning (#582).

A catalog that misses a field sends its reader back to coining a label, and one that describes a
field nobody serves describes nothing. So the entries and the covered models are held to each other
in both directions, and what an entry says — its document, its heading, its example, its null — is
held against the thing it names.
"""

import json
import re
from enum import Enum
from pathlib import Path
from typing import Dict, List, Literal, Set, Tuple, get_args, get_origin

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from python.api.api_app import create_app
from python.api.field_catalog.field_catalog import (
    COVERED_MODELS,
    FIELD_ENTRIES,
    PARTLY_COVERED_MODELS,
    UNCOVERED_MODELS,
    build_field_catalog,
    covered_fields,
    fields_of,
    hint_of,
    value_enum_among,
    value_enum_of,
)
from python.framework.docs_articles.doc_article_index import doc_article_index
from python.framework.docs_search.docs_corpus import DOCS_ROOT, read_corpus
from python.framework.types.api.field_catalog_types import ServedField
from python.framework.types.run_origin_types import RUN_CHANNEL_LABELS, RunChannel
from tests.shared.served_model_walk import served_models

APP = create_app()
SERVED_MODELS = served_models(APP)
ENTRIES = {entry.field_key: entry for entry in FIELD_ENTRIES}
COVERED_FIELDS = covered_fields()
ROWS = {row.field_key: row for row in build_field_catalog().fields}

_CODE = re.compile(r'`([^`]+)`')
# What a reader without the repository cannot look up: an issue number, a file, a path, a code name.
# AutoTrader is none of them, it is the word the documents use
_REPOSITORY_WORDS = re.compile(r'#\d|\.py\b|\w/\w|§|(?<!\bAuto)(?<=[a-z])[A-Z]')

# Where a model serves a key in another type than the rest: (model, key) → why that is one meaning
_OTHER_TYPE: Dict[Tuple[str, str], str] = {
    ('DeploymentSummary', 'orders_to'): 'a deployment stands for its sessions and lists their values',
    ('DeploymentComparabilityAdvisory', 'orders_to'): 'it lists the values of the sessions it names',
    ('RunHeader', 'start_time'): 'a timestamp there, the same text in the answer; the run list is '
                                 'typed alike with the next contract that moves a shape',
    ('RunResultRow', 'features_beyond_venue'): 'the ledger keeps the names in one text, comma-joined',
    ('SweepSummary', 'features_beyond_venue'): 'read from the ledger, comma-joined',
    ('CodeStand', 'repositories'): "the ledger's short form of each repository",
    ('TradeHistoryRow', 'direction'): 'the same words as plain text; typed like the others with the '
                                      'next contract that moves a shape',
    ('OpenPositionRow', 'direction'): 'as on a closed trade',
    ('LogEntryRow', 'event_time'): 'a timestamp there, the same text in the answer',
}
# Where a model means something else by a key: (model, key) → what. Exempt from every comparison of
# the key, its type and its null included, because the row does not describe it. One key with one
# meaning stays the target: a pair says where a rename is planned, the others wait for one
_OTHER_MEANING: Dict[Tuple[str, str], str] = {
    ('SweepSummary', 'error_count'): 'how many combinations gave no usable data; renamed '
                                     'with the next contract that moves a shape',
    ('DirectoryRow', 'origin'): 'where a configuration file lives; renamed with the '
                                "directory's own rows",
    ('RepositoryStand', 'dirty'): 'also true where nobody could read the state, or no repository '
                                  'holds the code',
    ('ApiContractResponse', 'changes'): 'what a contract moved',
    ('PriceFormat', 'type'): 'how a price is written on an axis',
    ('DrawingStyle', 'role'): 'what a drawn series is for',
    ('VenueOrderRow', 'direction'): "the order's side at the venue: one that closes a long is short",
    ('BookingPeriodRow', 'max_drawdown'): "the period's own drawdown, not the account's so far",
    ('DeploymentBookingPeriodRow', 'max_drawdown'): 'as on the booking period of a run',
}


def _served_types(field_key: str) -> Dict[str, Tuple[str, bool]]:
    """
    What every served model declares for a key, those apart that mean something else by it.

    Args:
        field_key: The key

    Returns:
        Model name → the served type without its None, and whether it can be null
    """
    types: Dict[str, Tuple[str, bool]] = {}
    for model in SERVED_MODELS:
        if ((field := fields_of(model).get(field_key)) is not None
                and (model.__name__, field_key) not in _OTHER_MEANING):
            annotation = field.annotation
            nullable = type(None) in get_args(annotation)
            held = [argument for argument in get_args(annotation) if argument is not type(None)]
            types[model.__name__] = (str(held[0]) if nullable and len(held) == 1 else str(annotation),
                                     nullable)
    return types


def _other_fixed_sets(annotation: object) -> List[object]:
    """
    The fixed sets of values a type holds whose values have no label.

    Args:
        annotation: The type

    Returns:
        Each `Literal` and each enum without a `label()`, nested ones included
    """
    if get_origin(annotation) is Literal:
        return [annotation]
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return [] if value_enum_of(annotation) else [annotation]
    return [found for argument in get_args(annotation) for found in _other_fixed_sets(argument)]


def _label_table_rows(path: Path) -> List[Tuple[str, str]]:
    """
    Every key a document gives a label, from its tables that have both columns.

    Args:
        path: The document

    Returns:
        (key without its block, label) pairs; a row naming several keys gives several
    """
    found: List[Tuple[str, str]] = []
    in_label_table = False
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.startswith('|'):
            in_label_table = False
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if cells[:2] == ['key', 'label']:
            in_label_table = True
        elif in_label_table and (keys := _CODE.findall(cells[0])):
            labels = cells[1].split(' · ')
            assert len(keys) == len(labels), f'{path.name}: {line}'
            found.extend((key.rsplit('.', 1)[-1], label)
                         for key, label in zip(keys, labels, strict=True))
    return found


class TestTheCatalogIsComplete:

    def test_every_covered_field_has_an_entry_and_every_entry_a_field(self):
        assert set(ENTRIES) == set(COVERED_FIELDS)

    def test_no_key_is_declared_twice(self):
        assert len(FIELD_ENTRIES) == len(ENTRIES)

    def test_every_covered_model_is_served(self):
        """A model no route hands out would put keys into the catalog that no reader ever meets."""
        assert COVERED_MODELS
        assert set(COVERED_MODELS) <= set(SERVED_MODELS)

    def test_a_model_left_out_is_served_and_says_why(self):
        assert set(UNCOVERED_MODELS) <= set(SERVED_MODELS)
        assert not set(UNCOVERED_MODELS) & set(COVERED_MODELS)
        assert all(UNCOVERED_MODELS.values())

    @pytest.mark.parametrize('model', PARTLY_COVERED_MODELS, ids=lambda model: model.__name__)
    def test_a_model_covered_in_part_names_fields_it_serves_and_not_all_of_them(self, model):
        """With its last field described it belongs to the covered models, which are held whole."""
        field_keys = PARTLY_COVERED_MODELS[model]
        assert model in SERVED_MODELS
        assert model not in COVERED_MODELS and model not in UNCOVERED_MODELS
        assert field_keys and len(set(field_keys)) == len(field_keys)
        assert set(field_keys) < set(fields_of(model))

    @pytest.mark.parametrize('field_key', ENTRIES)
    def test_every_value_of_a_fixed_set_has_a_label(self, field_key):
        """`label()` raises for a member without one; two values under one label read as one."""
        values = value_enum_among(COVERED_FIELDS[field_key])
        labels = [member.label() for member in values or ()]
        assert all(labels) and len(set(labels)) == len(labels)

    @pytest.mark.parametrize('field_key', ENTRIES)
    def test_a_fixed_set_is_an_enum_with_labels(self, field_key):
        """A `Literal` or an enum without `label()` would be served as a field with no fixed set."""
        for field in COVERED_FIELDS[field_key]:
            assert not _other_fixed_sets(field.annotation)

    def test_no_channel_label_stands_for_a_channel_that_is_gone(self):
        assert set(RUN_CHANNEL_LABELS) == set(RunChannel)

    def test_how_many_served_models_are_covered(self):
        """A measurement without a threshold: read it with `pytest <this file> -s -k how_many`."""
        left = sorted(model.__name__ for model in
                      set(SERVED_MODELS) - set(COVERED_MODELS) - set(PARTLY_COVERED_MODELS)
                      - set(UNCOVERED_MODELS))
        print(f'\nfield catalog: {len(COVERED_MODELS)} of {len(SERVED_MODELS)} served models '
              f'covered, {len(PARTLY_COVERED_MODELS)} in part, {len(ENTRIES)} keys\n'
              f'  not covered: {", ".join(left)}')


class TestOneKeyHasOneMeaning:

    @pytest.mark.parametrize('field_key', ENTRIES)
    def test_every_covered_model_says_the_same_first_sentence(self, field_key):
        """What is particular to one model stands in its second sentence."""
        assert len({hint_of(field) for field in COVERED_FIELDS[field_key]}) == 1

    @pytest.mark.parametrize('field_key', ENTRIES)
    def test_every_served_model_gives_it_the_same_type(self, field_key):
        """
        Over every served model, covered or not: a consumer looks a key up, not a model. The type is
        what an uncovered model can be held to; its sentence is compared once it is covered.
        """
        types = {model: held for model, (held, _) in _served_types(field_key).items()
                 if (model, field_key) not in _OTHER_TYPE}
        assert len(set(types.values())) == 1, types

    @pytest.mark.parametrize(('model', 'field_key'), _OTHER_TYPE)
    def test_a_declared_other_type_is_still_another_one(self, model, field_key):
        """One that is gone has to leave the declaration, or it would hide the next one."""
        types = _served_types(field_key)
        usual = {held for name, (held, _) in types.items() if (name, field_key) not in _OTHER_TYPE}
        assert model in types and types[model][0] not in usual

    @pytest.mark.parametrize(('model', 'field_key'), _OTHER_MEANING)
    def test_a_declared_other_meaning_is_still_served(self, model, field_key):
        """And has no entry there: a described field says what the key means everywhere."""
        served = {name.__name__: name for name in SERVED_MODELS}
        assert field_key in fields_of(served[model])
        assert served[model] not in COVERED_MODELS
        assert field_key not in PARTLY_COVERED_MODELS.get(served[model], ())

    def test_the_consumer_is_told_of_every_other_meaning_and_of_no_other(self):
        """The table of the served document is where a reader learns that the row does not apply."""
        text = (DOCS_ROOT / 'fields.md').read_text(encoding='utf-8')
        table = text.split('| not in |')[1].split('\n\n')[0].splitlines()
        told = {key for line in table if line.count('|') > 2
                for key in _CODE.findall(line.split('|')[1])}
        assert told == {field_key for _, field_key in _OTHER_MEANING}

    def test_no_two_keys_share_a_label(self):
        """A key that holds the same fact as another one shares its label, and says so."""
        labels = [entry.label for entry in FIELD_ENTRIES if entry.same_as is None]
        assert len(set(labels)) == len(labels)

    def test_a_repeated_key_says_what_the_original_says(self):
        repeated = [entry for entry in FIELD_ENTRIES if entry.same_as is not None]
        assert repeated
        for entry in repeated:
            original = ENTRIES[entry.same_as]
            assert original.same_as is None and original.label == entry.label
            assert ROWS[entry.field_key].hint == ROWS[original.field_key].hint
            assert ({held for held, _ in _served_types(entry.field_key).values()}
                    == {held for held, _ in _served_types(original.field_key).values()})

    def test_a_document_gives_a_key_the_label_of_the_catalog(self):
        """The label tables are written by hand, beside columns the catalog does not have."""
        met: Set[str] = set()
        for path in sorted(DOCS_ROOT.glob('*.md')):
            for field_key, label in _label_table_rows(path):
                if field_key in ENTRIES:
                    met.add(field_key)
                    assert label == ENTRIES[field_key].label, f'{path.name}: {field_key}'
        assert set(ENTRIES) >= met >= {'channel', 'principal', 'setting'}


@pytest.mark.parametrize('field_key', ENTRIES)
class TestWhatAnEntryNames:

    def test_the_hint_is_one_sentence_a_consumer_can_read(self, field_key):
        hint = ROWS[field_key].hint
        assert hint.endswith('.') and len(hint) <= 120

    def test_its_whole_description_needs_no_repository(self, field_key):
        """The schema serves all of it, so the rule does not end with the first sentence."""
        for field in COVERED_FIELDS[field_key]:
            assert not (met := _REPOSITORY_WORDS.search(field.description)), met

    def test_its_heading_stands_in_its_document(self, field_key):
        entry = ENTRIES[field_key]
        headings = {passage.heading for passage in read_corpus(DOCS_ROOT)[0]
                    if passage.document == entry.document}
        assert entry.heading in headings

    def test_its_glossary_term_is_an_article(self, field_key):
        term = ENTRIES[field_key].glossary_term
        terms = {article.header.id for article in doc_article_index().find_terms()}
        assert term is None or term in terms

    def test_null_is_explained_exactly_where_it_is_served(self, field_key):
        """Over every served model: a row that calls a key never null is read for all of them."""
        nullable = [model for model, (_, null) in _served_types(field_key).items() if null]
        assert (ENTRIES[field_key].null_text is not None) == bool(nullable), nullable

    def test_its_example_is_a_value_of_the_field(self, field_key):
        for field in COVERED_FIELDS[field_key]:
            TypeAdapter(field.annotation).validate_json(
                json.dumps(ENTRIES[field_key].example), strict=True)


class TestTheHint:

    @pytest.mark.parametrize(('text', 'hint'), [
        ('One line. A second.', 'One line.'),
        ('Two\nlines of one sentence. `code` starts the next.', 'Two lines of one sentence.'),
        ('An abbreviation, e.g. This, ends nothing. The next.',
         'An abbreviation, e.g. This, ends nothing.'),
        ('A version such as 1.5 ends nothing.', 'A version such as 1.5 ends nothing.'),
    ])
    def test_it_is_the_first_sentence_on_one_line(self, text, hint):
        assert hint_of(ServedField(annotation=int, description=text)) == hint


class TestTheRoute:

    def test_it_serves_the_catalog_keyed_on_the_field(self):
        body = TestClient(APP).get('/api/v1/fields').json()
        assert body['key'] == ['field_key']
        assert [row['field_key'] for row in body['fields']] == list(ENTRIES)

    def test_a_row_carries_the_declaration_and_what_the_field_says(self):
        rows = {row['field_key']: row for row in TestClient(APP).get('/api/v1/fields').json()['fields']}
        assert rows['channel'] == {
            'field_key': 'channel', 'label': 'Started via', 'hint': 'How it was started.',
            'document': 'run-header', 'heading': 'Origin — who started the run', 'example': 'cli',
            'value_labels': [
                {'value': 'cli', 'label': 'Command line'}, {'value': 'sweep', 'label': 'Sweep'},
                {'value': 'direct', 'label': 'Direct call'}, {'value': 'api', 'label': 'API'}],
            'null_text': None, 'glossary_term': 'origin'}
        assert rows['end_date']['null_text'].startswith('the window is open')
        assert rows['allow_dirty']['value_labels'] == []

    def test_a_computed_field_and_a_repeated_key_have_their_rows(self):
        rows = {row['field_key']: row for row in TestClient(APP).get('/api/v1/fields').json()['fields']}
        assert rows['has_reports']['hint'] == 'Whether the run wrote any report file.'
        assert rows['origin_channel']['label'] == rows['channel']['label']
        assert rows['group']['label'] == rows['run_type']['label'] == 'Pipeline'
        assert rows['origin_channel']['null_text'] == 'not recorded'
        assert 'same_as' not in rows['origin_channel']

    def test_a_key_one_model_serves_as_plain_text_keeps_the_words_of_its_values(self):
        """A trade serves `direction` as text and stands first; the order rows declare the enum."""
        assert value_enum_of(COVERED_FIELDS['direction'][0].annotation) is None
        assert [(row.value, row.label) for row in ROWS['direction'].value_labels] == [
            ('long', 'Long'), ('short', 'Short')]
