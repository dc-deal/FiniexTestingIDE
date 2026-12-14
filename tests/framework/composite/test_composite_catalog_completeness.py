"""
Every value a rendered document holds has a composite tier, and every rule of the definition
reaches a value (#615).

A value no rule reaches would count as defining by default — safe, because it can only split a
composite, but a decision nobody made. A rule that reaches nothing is a rule for a value that no
longer exists. Both directions are held over the documents the shipped configurations actually
render: every scenario of every scenario set the loader accepts, and every AutoTrader profile.
What the scans leave out is named: exactly the fixtures that exist to be refused by the loader, so
a shipped configuration that stops loading or rendering cannot fall out of the check unseen.
"""

from pathlib import Path
from typing import Dict, List, Set

import pytest

from python.configuration.app_config_manager import AppConfigManager
from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.configuration.market_config_manager import MarketConfigManager
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
)
from python.framework.config_directory.config_directory_builder import config_kind_of
from python.framework.constants.composite_constants import FLOOR_DOCUMENT_PATHS
from python.framework.types.composite_types import EMPTY_MEANS_ABSENT, CompositeDocument
from python.framework.types.config_directory_types import ConfigKind
from python.framework.utils.composite_key_builder import document_leaves
from python.scenario.rendered_scenario_set_builder import render_scenario
from python.scenario.scenario_config_loader import ScenarioConfigLoader

_ROOT = Path(__file__).resolve().parents[3]
_SET_FOLDERS = [_ROOT / 'configs', _ROOT / 'tests' / 'fixtures']
_PROFILE_FOLDER = _ROOT / 'configs' / 'autotrader_profiles'
# The scenario sets written to be refused by the loader — the only ones the scans may leave out
_REFUSED_BY_DESIGN = {
    'tests/fixtures/scenario_sets/cascade/unknown_key_typo.json',
    'tests/fixtures/scenario_sets/robustness/robustness_bad_role.json',
}


def _scenario_paths(skipped: Set[str]) -> Set[str]:
    """
    Every leaf path of every scenario the shipped scenario sets render.

    Args:
        skipped: Collects each set the loader refused, by its path below the project root

    Returns:
        The paths
    """
    execution_defaults = AppConfigManager().get_scenario_execution_defaults()
    market_config = MarketConfigManager()
    paths: Set[str] = set()
    for folder in _SET_FOLDERS:
        for path in sorted(folder.rglob('*.json')):
            if config_kind_of(path) is not ConfigKind.SCENARIO_SET:
                continue
            try:
                loaded = ScenarioConfigLoader().load_config(str(path))
            except Exception:
                skipped.add(path.relative_to(_ROOT).as_posix())
                continue
            for scenario in loaded.scenarios:
                document = render_scenario(scenario, execution_defaults, market_config)
                paths |= set(document_leaves(document, CompositeDocument.SCENARIO))
    return paths


def _session_paths() -> Set[str]:
    """
    Every leaf path of every shipped AutoTrader profile, rendered.

    Returns:
        The paths
    """
    paths: Set[str] = set()
    for path in sorted(_PROFILE_FOLDER.rglob('*.json')):
        document = render_autotrader_profile(load_autotrader_config(str(path)))
        paths |= set(document_leaves(document, CompositeDocument.SESSION))
    return paths


@pytest.fixture(scope='module')
def skipped_sets() -> Set[str]:
    return set()


@pytest.fixture(scope='module')
def documents(skipped_sets) -> Dict[CompositeDocument, Set[str]]:
    return {CompositeDocument.SCENARIO: _scenario_paths(skipped_sets),
            CompositeDocument.SESSION: _session_paths()}


def test_the_scans_leave_out_only_what_is_refused_by_design(documents, skipped_sets):
    assert skipped_sets == _REFUSED_BY_DESIGN


@pytest.fixture(scope='module')
def definition() -> CompositeDefinitionManager:
    CompositeDefinitionManager.reload()
    return CompositeDefinitionManager(config_path=str(_ROOT / 'configs' / 'composite_definition.json'))


def _reaches(rule: str, path: str) -> bool:
    return path == rule or path.startswith(rule + '.')


@pytest.mark.parametrize('document_kind', list(CompositeDocument))
class TestBothDirections:

    def test_documents_were_found(self, documents, document_kind):
        assert documents[document_kind]

    def test_every_value_has_a_tier(self, documents, definition, document_kind):
        rules = definition.get_rules(document_kind)
        unreached: List[str] = sorted(
            path for path in documents[document_kind]
            if path not in FLOOR_DOCUMENT_PATHS and not any(_reaches(rule, path) for rule in rules))
        assert not unreached, f'values no rule of the {document_kind.value} definition reaches: {unreached}'

    def test_every_rule_reaches_a_value(self, documents, definition, document_kind):
        rules = definition.get_rules(document_kind)
        dead = sorted(rule for rule in rules
                      if not any(_reaches(rule, path) for path in documents[document_kind]))
        assert not dead, f'rules of the {document_kind.value} definition that reach no value: {dead}'

    def test_the_floor_is_in_every_kind_of_document(self, documents, document_kind):
        for floor_path in FLOOR_DOCUMENT_PATHS:
            assert floor_path in documents[document_kind]


class TestTheSameValueRegister:
    """
    A value the two documents write under different paths is read under one name (#615): each
    registered path is one a shipped document of its kind writes, its name is one the other kind
    writes, and every name whose empty value counts as absent is a name the documents hold. The
    reverse — no unregistered value under two paths — is held for the strategy part by the key
    builder's table of a backtest, a live session and a mock session.
    """

    @pytest.mark.parametrize('document_kind', list(CompositeDocument))
    def test_every_registered_path_is_read_under_its_name(self, documents, document_kind):
        for path, name in document_kind.same_value_paths().items():
            assert name in documents[document_kind], f'{path} is written by no {document_kind.value}'
            assert path not in documents[document_kind]

    @pytest.mark.parametrize('document_kind', list(CompositeDocument))
    def test_every_registered_name_is_one_the_other_documents_write(self, documents,
                                                                   document_kind):
        for name in document_kind.same_value_paths().values():
            for other in CompositeDocument:
                assert name in documents[other], f'{name} is written by no {other.value}'

    def test_every_name_whose_emptiness_means_absence_is_held_by_the_documents(self, documents):
        names = {name for kind in CompositeDocument for name in kind.same_value_paths().values()}
        assert EMPTY_MEANS_ABSENT
        for name in EMPTY_MEANS_ABSENT:
            assert name in names
            assert all(name in documents[kind] for kind in CompositeDocument)
