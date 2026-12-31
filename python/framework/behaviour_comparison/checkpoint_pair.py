"""
The pair a checkpoint is kept for (#641): a deployment profile, and the backtest that tested the
same strategy.

The pairing is the one a start makes (#628): the profile names its scenario set in
`deployment.tested_by`, and both must share the strategy part of the composite key. Without that
pair a comparison says something about code and nothing about a deployment, so no checkpoint is kept.
"""

from pathlib import Path
from typing import Optional, Tuple

from python.configuration.autotrader.autotrader_config_loader import load_autotrader_config
from python.configuration.composite_definition_manager import CompositeDefinitionManager
from python.framework.autotrader.run_record.rendered_profile_builder import (
    render_autotrader_profile,
)
from python.framework.types.behaviour_comparison_types import CheckpointPair
from python.framework.types.composite_types import CompositeDocument, TwinPairing, TwinPairingState
from python.framework.utils.composite_key_builder import KEY_VERSION
from python.framework.validators.twin_pairing_validator import compare_twin


def resolve_checkpoint_pair(profile: Path) -> Tuple[Optional[CheckpointPair], str]:
    """
    The pair a deployment profile makes with the backtest it names. Writes nothing.

    Args:
        profile: The AutoTrader profile

    Returns:
        (the pair, or None where there is none; why there is none, '' where there is one)
    """
    if not profile.is_file():
        return None, f'there is no profile at {profile}'
    try:
        config = load_autotrader_config(str(profile))
        rendered = render_autotrader_profile(config)
        definition = CompositeDefinitionManager().get_fingerprint(CompositeDocument.SESSION)
    except (OSError, ValueError, KeyError) as error:
        return None, f'the profile {profile.name} could not be read ({type(error).__name__}: {error})'
    if not config.bot_id:
        return None, f'the profile {profile.name} declares no bot_id, so no bot can be named'
    twin = compare_twin(config.deployment.tested_by, rendered, freeze=False)
    if (twin.state is not TwinPairingState.SAME or not twin.set_path or not twin.set_config_id
            or not twin.session_strategy):
        return None, _no_pair(profile.name, twin)
    return CheckpointPair(bot_id=config.bot_id, symbol=config.symbol, profile=profile.name,
                          scenario_set=Path(twin.set_path).absolute(),
                          set_config_id=twin.set_config_id, strategy_part=twin.session_strategy,
                          definition_fingerprint=definition, composite_key_version=KEY_VERSION), ''


def _no_pair(profile_name: str, twin: TwinPairing) -> str:
    """
    Why a profile and the set it names are no pair.

    Args:
        profile_name: The profile's file name
        twin: The pairing, in any state but SAME

    Returns:
        The reason, in a sentence
    """
    if twin.state is TwinPairingState.NOT_DECLARED:
        return (f'the profile {profile_name} names no backtest that tested its strategy '
                f'(deployment.tested_by)')
    if twin.state is TwinPairingState.DIFFERENT:
        settings = ', '.join(change.setting for change in twin.changes)
        return (f'{twin.tested_by} tested another strategy than the profile {profile_name} runs; '
                f'they differ in {settings}')
    detail = f' ({twin.reason_detail})' if twin.reason_detail else ''
    return f'{twin.tested_by} could not be held against the profile {profile_name}: ' \
           f'{twin.reason}{detail}'
