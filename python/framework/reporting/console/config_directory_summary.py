"""
FiniexTestingIDE - Config Directory views (#554)

Every configuration that can start a run, what one of them declares, and what the loader makes
of them. Formatting only: every figure comes off the directory model (§12), the same objects the
API serves.
"""

from typing import List, Optional, Tuple

from python.framework.types.api.directory_types import (
    DirectoryDetailResponse,
    DirectoryListResponse,
    DirectoryRow,
)
from python.framework.types.api.report_types import RunListFigures
from python.framework.types.config_directory_types import (
    ConfigKind,
    ConfigReadStatus,
    ConfigValidationResult,
)

_RULE = '─' * 118
_KIND_TITLES = {ConfigKind.SCENARIO_SET: '📙 SCENARIO SETS',
                ConfigKind.AUTOTRADER_PROFILE: '🤖 AUTOTRADER PROFILES'}


def render_config_directory(listing: DirectoryListResponse, kind: Optional[ConfigKind] = None,
                            indent: str = '  ') -> None:
    """
    Every configuration file, grouped by kind, then the ones a run would be refused for and the
    unreadable ones, each with its reason.

    Args:
        listing: The directory
        kind: Only this kind; None shows both
        indent: Left padding
    """
    kinds = [kind] if kind else list(ConfigKind)
    # The name is what `show` takes, so it is never cut: the column is as wide as the longest.
    name_width = max([len('configuration')] + [len(row.configuration_name) for row in listing.rows])
    rule = '─' * (name_width + 100)
    for shown in kinds:
        rows = [row for row in listing.rows if row.kind == shown]
        print(f'\n{indent}{_KIND_TITLES[shown]} — {len(rows)} file(s)')
        print(f'{indent}{rule}')
        print(f'{indent}{"configuration":<{name_width}} {"scen":>7}  {"symbols":<22} '
              f'{"runs":>5}  {"last run":<16}  {"net P&L":>16}  {"trades":>6}  outcome')
        print(f'{indent}{rule}')
        for row in rows:
            _render_row(row, name_width, indent)
    refused = [row for row in listing.rows if row.config_conflicts and row.kind in kinds]
    if refused:
        print(f'\n{indent}⛔ REFUSED AT THE START — {len(refused)} file(s) above hold something no run '
              f'accepts')
        print(f'{indent}{rule}')
        for row in refused:
            for conflict in row.config_conflicts:
                print(f'{indent}{row.configuration_name:<{name_width}} {conflict.message}')
    unreadable = [row for row in listing.rows if row.read_status == ConfigReadStatus.UNREADABLE]
    if unreadable:
        print(f'\n{indent}⚠️  UNREADABLE — {len(unreadable)} file(s), shown so an edit in progress '
              f'is not mistaken for a file that is gone')
        print(f'{indent}{rule}')
        for row in unreadable:
            print(f'{indent}{row.configuration_name:<{name_width}} {row.reason}')
    print()


def render_config_directory_entry(detail: DirectoryDetailResponse, indent: str = '  ') -> None:
    """
    One configuration file: what it declares, its scenarios and the runs started from it.

    Args:
        detail: The directory's detail for the file
        indent: Left padding
    """
    row = detail.row
    print(f'\n{indent}📄 {row.configuration_name}  ({row.kind or "unreadable"})')
    print(f'{indent}{_RULE}')
    if row.read_status == ConfigReadStatus.UNREADABLE:
        print(f'{indent}  unreadable: {row.reason}')
        return
    for conflict in row.config_conflicts:
        print(f'{indent}  ⛔ refused:  {conflict.message}')
    print(f'{indent}  name:        {row.name or "—"}')
    if row.variant_kind is not None:
        print(f'{indent}  variant:     {row.variant_kind.spoken_name()} of '
              f'{row.base_configuration_name or "a base that cannot be used"}')
    print(f'{indent}  changed:     {row.modified_at:%Y-%m-%dT%H:%M:%S}')
    print(f'{indent}  logic:       {", ".join(row.decision_logics) or "—"}')
    print(f'{indent}  workers:     {", ".join(row.workers) or "—"}')
    print(f'{indent}  markets:     {", ".join(row.market_types) or "—"}  '
          f'({", ".join(row.data_broker_types) or "—"})')
    if row.kind == ConfigKind.AUTOTRADER_PROFILE:
        dry_run = {True: 'true', False: 'FALSE — real orders', None: 'broker default'}
        print(f'{indent}  bot:         {row.bot_id or "—"}  ·  adapter {row.adapter_type}  ·  '
              f'dry_run {dry_run[row.dry_run_declared]}')
    if detail.scenarios:
        print(f'\n{indent}  {"scenario":<34} {"symbol":<9} {"market":<8} {"start":<26} '
              f'{"end / ticks":<26} {"on":<3}')
        for scenario in detail.scenarios:
            window = scenario.end or (f'{scenario.max_ticks:,} ticks'
                                      if scenario.max_ticks else '—')
            print(f'{indent}  {(scenario.name or "—")[:34]:<34} {scenario.symbol or "—":<9} '
                  f'{scenario.market_type or "—":<8} {(scenario.start or "—")[:26]:<26} {window[:26]:<26} '
                  f'{"✓" if scenario.enabled else "–":<3}')
    print(f'\n{indent}  runs on record: {row.run_count}'
          + (f' — newest {row.last_run_id}' if row.last_run_id else ''))
    figures = row.last_run_figures
    if figures is not None:
        net, trades, outcome = _last_run_cells(figures)
        print(f'{indent}  newest run did: {outcome} · {net} · {trades} trade(s) · '
              f'errors {_count(figures.error_count)} · warnings {_count(figures.warning_count)} '
              f'(log {_count(figures.log_warning_count)})')
    print()


def render_config_validation(results: List[ConfigValidationResult], indent: str = '  ') -> None:
    """
    What the loader makes of each scenario set — accepted with its scenario count, or its refusal.

    Args:
        results: One result per file
        indent: Left padding
    """
    failed = [result for result in results if not result.ok]
    name_width = max([50] + [len(result.configuration_name) for result in results])
    print(f'\n{indent}🔎 SCENARIO SETS THROUGH THE LOADER — {len(results) - len(failed)} of '
          f'{len(results)} accepted')
    print(f'{indent}{_RULE}')
    for result in results:
        if result.ok:
            print(f'{indent}✅ {result.configuration_name:<{name_width}} {result.scenarios} scenario(s)')
        else:
            print(f'{indent}❌ {result.configuration_name:<{name_width}} {result.reason.splitlines()[0]}')
    print(f'\n{indent}Parameter names are checked later, at the start of a batch — a set '
          f'accepted here can still be refused there.')
    print()


def _render_row(row: DirectoryRow, name_width: int, indent: str) -> None:
    """
    One readable row of the list.

    Args:
        row: The row
        name_width: Width of the name column — the longest name in the listing
        indent: Left padding
    """
    scenarios = (f'{row.scenarios_enabled}/{row.scenarios_declared}'
                 if row.kind == ConfigKind.SCENARIO_SET else '1')
    symbols = ', '.join(row.symbols)
    symbols = symbols if len(symbols) <= 22 else symbols[:21] + '…'
    last_run = f'{row.last_run_at:%Y-%m-%d %H:%M}' if row.last_run_at is not None else '—'
    net, trades, outcome = _last_run_cells(row.last_run_figures)
    print(f'{indent}{row.configuration_name:<{name_width}} {scenarios:>7}  {symbols:<22} '
          f'{row.run_count:>5}  {last_run:<16}  {net:>16}  {trades:>6}  {outcome}')


def _last_run_cells(figures: Optional[RunListFigures]) -> Tuple[str, str, str]:
    """
    The newest run's net P&L, trade count and outcome as cells — formatting only.

    A run with several account currencies shows how many it has rather than a total: money is
    never added across currencies, and a renderer computes nothing.

    Args:
        figures: What the ledger recorded for the newest run, None when nothing

    Returns:
        (net P&L, trades, outcome), '—' where there is nothing to show
    """
    if figures is None:
        return '—', '—', '—'
    outcome = figures.run_outcome.value if figures.run_outcome else '—'
    if len(figures.results) == 1:
        result = figures.results[0]
        return f'{result.net_pnl:+,.2f} {result.currency}', f'{result.total_trades:,}', outcome
    if not figures.results:
        return '—', '—', outcome
    return f'{len(figures.results)} currencies', '—', outcome


def _count(value: Optional[int]) -> str:
    """
    A count as a cell, '—' where it was not recorded.

    Args:
        value: The count, None when not recorded

    Returns:
        The cell text
    """
    return '—' if value is None else str(value)

