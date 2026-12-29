"""
One-time migration for the stored report files contract 83 moves (#582): a booking period's own
drawdown is `period_max_drawdown`, a sweep counts its combinations as `ok_run_count` and
`errored_run_count`, and a run's outcome says null where it had an empty text.

Single-use, like every migration in this tree: it rewrites what is on disk to what the code reads now,
and is not a code path anything imports.

What it rewrites, in the TEXT, so a file keeps its formatting; each result is parsed back and compared
with the parsed change before it is written:
  booking_periods.json   under the run tree and the golden samples: the key of every period
  warnings_errors.json   under the same two: the empty texts of the outcome
  views.json             of a golden sample: each key inside its own block only — a deployment and a
                         session keep `max_drawdown`, the account's drawdown so far, and a run keeps
                         `error_count`, its logged errors

No figure changes. Left as written: every other file of a run, which holds neither.

**Run it before anything reads the run tree under the new code.** A period that still has the old key
is served with its drawdown null, and an empty `shutdown_mode` is refused.

Usage:
    python python/experiments/migrate_contract_83_records/migrate_contract_83_records.py --preview
    python python/experiments/migrate_contract_83_records/migrate_contract_83_records.py
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from python.configuration.app_config_manager import AppConfigManager
from python.framework.config_directory.config_directory_discovery import json_files_under

# Old key → new key
_PERIOD_KEYS = {'max_drawdown': 'period_max_drawdown'}
# The blocks of a golden sample's views in which a key moves
_VIEW_BLOCKS: Dict[str, Dict[str, str]] = {
    'deployment_booking_periods': _PERIOD_KEYS,
    'sweeps': {'error_count': 'errored_run_count', 'ok_count': 'ok_run_count'},
}
_GOLDEN_SAMPLES = Path('tests/fixtures/golden_samples')

# The texts of a run's outcome that are null where there is nothing to say
_OUTCOME_TEXTS = ('shutdown_mode', 'emergency_reason', 'first_failure_name', 'first_failure_error')
_EMPTY_OUTCOME_TEXT = re.compile(rf'("(?:{"|".join(_OUTCOME_TEXTS)})"\s*:\s*)""')


def _renamed(node: Any, keys: Dict[str, str]) -> Any:
    """
    A parsed value with keys renamed in every object it holds.

    Args:
        node: A parsed JSON value
        keys: Old key → new key

    Returns:
        The value under the new key
    """
    if isinstance(node, dict):
        return {keys.get(key, key): _renamed(value, keys) for key, value in node.items()}
    if isinstance(node, list):
        return [_renamed(value, keys) for value in node]
    return node


def _renamed_in_text(text: str, keys: Dict[str, str]) -> str:
    """
    The same rename in the text. A longer key that ends alike is not met: the quote stands before it.

    Args:
        text: JSON text
        keys: Old key → new key

    Returns:
        The new text
    """
    for old, new in keys.items():
        text = re.sub(rf'"{old}"(\s*:)', rf'"{new}"\1', text)
    return text


def _with_null_texts(document: Dict[str, Any]) -> Dict[str, Any]:
    """
    A warnings-and-errors report whose outcome says null where it had an empty text.

    Args:
        document: The parsed report

    Returns:
        The report
    """
    outcome = document.get('outcome')
    if not outcome:
        return document
    return {**document, 'outcome': {
        key: None if key in _OUTCOME_TEXTS and value == '' else value
        for key, value in outcome.items()}}


def _renamed_views(document: Dict[str, Any]) -> Dict[str, Any]:
    """
    A golden sample's views with each key renamed inside its own block.

    Args:
        document: The parsed views

    Returns:
        The views
    """
    return {name: _renamed(block, _VIEW_BLOCKS[name]) if name in _VIEW_BLOCKS else block
            for name, block in document.items()}


def _renamed_views_in_text(text: str) -> str:
    """
    The same in the views' text, block by block: a block ends where the next key of its depth begins.

    Args:
        text: The text of a views document, one key per line

    Returns:
        The new text
    """
    for name, keys in _VIEW_BLOCKS.items():
        opening = re.search(rf'\n( *)"{name}" *:', text)
        if opening is None:
            continue
        following = re.compile(rf'\n{opening.group(1)}"|\n\}}').search(text, opening.end())
        end = following.start() if following else len(text)
        text = (text[:opening.end()] + _renamed_in_text(text[opening.end():end], keys) + text[end:])
    return text


# Per file name: how its text changes, and what the new text has to parse to
_Rewrite = Tuple[Callable[[str], str], Callable[[Any], Any]]
_REPORT_REWRITES: Dict[str, _Rewrite] = {
    'booking_periods.json': (lambda text: _renamed_in_text(text, _PERIOD_KEYS),
                             lambda document: _renamed(document, _PERIOD_KEYS)),
    'warnings_errors.json': (lambda text: _EMPTY_OUTCOME_TEXT.sub(r'\1null', text), _with_null_texts),
}
_SAMPLE_REWRITES: Dict[str, _Rewrite] = {
    **_REPORT_REWRITES, 'views.json': (_renamed_views_in_text, _renamed_views)}


def migrated_text(path: Path, text: str, rewrite: _Rewrite) -> Optional[str]:
    """
    A document's text as the code reads it now, checked by parsing it back.

    Args:
        path: The document, named in a refusal
        text: Its text
        rewrite: How this kind of document changes

    Returns:
        The new text, or None when nothing in it moves
    """
    change_text, change_document = rewrite
    new = change_text(text)
    expected = change_document(json.loads(text))
    if json.loads(new) != expected:
        raise ValueError(f'{path}: the text and its content did not change alike — check by hand')
    return new if new != text else None


def migrate_documents(root: Path, rewrites: Dict[str, _Rewrite], preview: bool) -> Dict[str, int]:
    """
    Rewrite every document of one tree that still has the older form.

    Args:
        root: The tree
        rewrites: Per file name, how it changes
        preview: Count, change nothing

    Returns:
        File name → how many documents had it
    """
    changed = dict.fromkeys(rewrites, 0)
    for path in json_files_under(root):
        rewrite = rewrites.get(path.name)
        if rewrite is None:
            continue
        new = migrated_text(path, path.read_text(encoding='utf-8'), rewrite)
        if new is None:
            continue
        changed[path.name] += 1
        if not preview:
            path.write_text(new, encoding='utf-8')
    return changed


def main() -> int:
    """
    Rewrite the run tree and the golden samples.

    Returns:
        Process exit code
    """
    parser = argparse.ArgumentParser(description='Move the stored reports to contract 83')
    parser.add_argument('--preview', action='store_true', help='Count, change nothing')
    args = parser.parse_args()

    run_logs = AppConfigManager().get_file_logging_config_object().run_logs
    verb = 'to rewrite' if args.preview else 'rewritten'
    trees = [(Path(run_logs.simulation), _REPORT_REWRITES), (Path(run_logs.autotrader), _REPORT_REWRITES),
             (_GOLDEN_SAMPLES, _SAMPLE_REWRITES)]
    for root, rewrites in trees:
        counts = migrate_documents(root, rewrites, args.preview)
        print(f'{root}: ' + ' · '.join(f'{count} {name} {verb}' for name, count in counts.items()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
