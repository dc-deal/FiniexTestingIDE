"""
One-time migration for the renames of contract 79 (#582): in what the API serves, `origin` alone
means only who started a run, so every other meaning of the word is qualified.

Single-use, like every migration in this tree: it rewrites what is on disk to the names the code
reads now, and is not a code path anything imports.

What it rewrites:
  report files  under the run tree and the golden samples, the keys in the TEXT, so a file keeps its
                formatting; each result is parsed back and checked before it is written:
                `scenario_details.json` (`origin_classes`, `origin_evidence_grades`),
                `feed_stability.json` (`origin`, `origins`), `signal.json` (`data_origin`), and a
                golden sample's `inputs.json` and `views.json`, which hold ledger rows.
  ledger        the two columns of every fragment, written beside it and moved over it; then the
                ledger index is rebuilt. No value changes, and a row keeps the `logic_version` it
                was written under.

Left as written: a release certificate or a benchmark report made before the rename — the commit it
names says which names it carries — and the archive's own stamps and indexes, which keep theirs.

**Run it before anything reads the run tree under the new code.** A fragment that still has the old
columns reads the two values as empty without an error, and a prune would then write that emptiness
back.

Usage:
    python python/experiments/migrate_data_origin_names/migrate_data_origin_names.py --preview
    python python/experiments/migrate_data_origin_names/migrate_data_origin_names.py
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from python.configuration.app_config_manager import AppConfigManager
from python.framework.config_directory.config_directory_discovery import json_files_under
from python.framework.reporting.store.run_ledger_index import RunLedgerIndex
from python.framework.reporting.store.run_results_ledger import LEDGER_COLUMNS

_DATA_RENAMES: Dict[str, str] = {
    'origin_classes': 'data_origin_classes',
    'origin_evidence_grades': 'data_origin_evidence_grades',
}
_FILE_RENAMES: Dict[str, Dict[str, str]] = {
    'scenario_details.json': _DATA_RENAMES,
    'feed_stability.json': {'origin': 'disturbance_origin', 'origins': 'disturbance_origins'},
    'signal.json': {'data_origin': 'data_nature'},
}
_SAMPLE_FILE_RENAMES: Dict[str, Dict[str, str]] = {
    **_FILE_RENAMES, 'inputs.json': _DATA_RENAMES, 'views.json': _DATA_RENAMES,
}
_GOLDEN_SAMPLES = Path('tests/fixtures/golden_samples')


def _renamed(node: Any, renames: Dict[str, str]) -> Any:
    """
    A parsed document with its keys renamed — what the rewritten text must parse to.

    Args:
        node: A parsed JSON value
        renames: Old key → new key

    Returns:
        The value with every old key replaced
    """
    if isinstance(node, dict):
        return {renames.get(key, key): _renamed(value, renames) for key, value in node.items()}
    if isinstance(node, list):
        return [_renamed(value, renames) for value in node]
    return node


def migrated_text(path: Path, text: str, renames: Dict[str, str]) -> Optional[str]:
    """
    A document's text with its keys renamed, checked by parsing it back.

    Args:
        path: The document, named in a refusal
        text: Its text
        renames: Old key → new key

    Returns:
        The new text, or None when it holds none of the old keys
    """
    new = text
    for old, name in renames.items():
        new = re.sub(rf'"{old}"(\s*:)', rf'"{name}"\1', new)
    if new == text:
        return None
    if json.loads(new) != _renamed(json.loads(text), renames):
        raise ValueError(f'{path}: the rename changed more than the keys — check by hand')
    return new


def migrate_documents(root: Path, file_renames: Dict[str, Dict[str, str]], preview: bool) -> int:
    """
    Rename the keys in every document of one tree.

    Args:
        root: The tree
        file_renames: Per file name, old key → new key
        preview: Count, change nothing

    Returns:
        How many documents carried an old key
    """
    changed = 0
    for path in json_files_under(root):
        renames = file_renames.get(path.name)
        if renames is None:
            continue
        new = migrated_text(path, path.read_text(encoding='utf-8'), renames)
        if new is None:
            continue
        changed += 1
        if not preview:
            path.write_text(new, encoding='utf-8')
    return changed


def migrate_fragments(fragments: List[Path], preview: bool) -> int:
    """
    Rename the two columns in every ledger fragment.

    Args:
        fragments: The fragment files
        preview: Count, change nothing

    Returns:
        How many fragments carried an old column
    """
    changed = 0
    for fragment in fragments:
        frame = pd.read_parquet(fragment)
        renames = {old: new for old, new in _DATA_RENAMES.items() if old in frame.columns}
        if not renames:
            continue
        both = [new for new in renames.values() if new in frame.columns]
        if both:
            raise ValueError(f'{fragment}: holds {both} under both names — check by hand')
        changed += 1
        if preview:
            continue
        temporary = fragment.with_suffix('.parquet.tmp')
        frame.rename(columns=renames).to_parquet(temporary, index=False)
        temporary.replace(fragment)
    return changed


def main() -> int:
    """
    Rename the keys and the columns, then rebuild the ledger index.

    Returns:
        Process exit code
    """
    parser = argparse.ArgumentParser(description='Qualify the stored names that said origin')
    parser.add_argument('--preview', action='store_true', help='Count, change nothing')
    args = parser.parse_args()

    app_config = AppConfigManager()
    run_logs = app_config.get_file_logging_config_object().run_logs
    verb = 'to rewrite' if args.preview else 'rewritten'
    for root in (run_logs.simulation, run_logs.autotrader):
        count = migrate_documents(Path(root), _FILE_RENAMES, args.preview)
        print(f'{root}: {count} report file(s) {verb}')
    count = migrate_documents(_GOLDEN_SAMPLES, _SAMPLE_FILE_RENAMES, args.preview)
    print(f'{_GOLDEN_SAMPLES}: {count} file(s) {verb}')

    index = RunLedgerIndex(Path(app_config.get_run_ledger_path()), LEDGER_COLUMNS)
    fragments = index.fragments()
    count = migrate_fragments(fragments, args.preview)
    print(f'{len(fragments)} ledger fragment(s) found, {count} {verb}')
    if count and not args.preview:
        print(f'ledger index rebuilt: {index.rebuild()} row(s)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
