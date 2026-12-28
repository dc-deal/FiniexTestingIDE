"""
FiniexTestingIDE - Config Directory CLI (#554)

Every configuration that can start a run — scenario sets and AutoTrader profiles — and what one
of them declares. Parameter reception only; the listing is built by `ConfigDirectory` and rendered
in `reporting/console/config_directory_summary.py` (§13), the same model the API serves.

Deliberately lean: it imports the directory and nothing of the batch pipeline, whose imports alone
take ~5.7 s. `layers` brings the loaders and the renderers to every subcommand — about 0.3 s more
(`list` 0.57 → 0.88 s, measured under load) and the global log opened at import — and still no batch
module. Running the real loader over the sets is `strategy_runner_cli.py validate`.

Usage:
    python python/cli/config_directory_cli.py list [--kind scenario_set|autotrader_profile] [--refresh]
    python python/cli/config_directory_cli.py show <file>
    python python/cli/config_directory_cli.py layers <file> [--scenario <name>]
"""

import argparse
import sys

from python.framework.config_directory.config_directory import ConfigDirectory
from python.framework.config_directory.config_layer_listing import config_layer_listing
from python.framework.exceptions.config_name_errors import AmbiguousConfigNameError
from python.framework.reporting.console.config_directory_summary import (
    render_config_directory,
    render_config_directory_entry,
)
from python.framework.reporting.console.config_layer_display import print_config_layer_listing
from python.framework.types.config_directory_types import ConfigKind

# How the commands about one file take it
_FILE_HELP = 'Its name as the list gives it, or its file name where only one file has it'


class ConfigDirectoryCli:
    """Parameter reception for the config directory."""

    def __init__(self):
        self._directory = ConfigDirectory()

    def cmd_list(self, kind: str = None, refresh: bool = False) -> None:
        """
        Every configuration file, grouped by kind.

        Args:
            kind: Only this kind, or None for both
            refresh: Walk the roots now instead of serving a recent reading
        """
        render_config_directory(self._directory.list_configs(refresh=refresh),
                                ConfigKind(kind) if kind else None)

    def cmd_show(self, file: str) -> int:
        """
        One configuration file.

        Args:
            file: Its name as the list gives it, or its file name where one file has it

        Returns:
            Exit code — 1 when the directory lists no such file, or several fit
        """
        try:
            name = self._directory.name_of(file)
        except AmbiguousConfigNameError as error:
            print(f'❌ {error}')
            return 1
        detail = self._directory.detail(name) if name else None
        if detail is None:
            print(f"❌ No configuration file '{file}' in the directory")
            return 1
        render_config_directory_entry(detail)
        return 0

    def cmd_layers(self, file: str, scenario: str = None) -> int:
        """
        Every value of one configuration file with the layer that set it, without a run (#674).

        Args:
            file: Its name as the list gives it, or its file name where one file has it
            scenario: For a scenario set, the one scenario to list; None for all

        Returns:
            Exit code — 1 when the file or the scenario is unknown, or the loader refuses the file;
            anything else is a defect and propagates
        """
        try:
            listing = config_layer_listing(self._directory, file, scenario)
        except ValueError as error:
            # The listing's own refusals and the loader's are ValueErrors; nothing else is caught
            print(f'❌ {error}')
            return 1
        print_config_layer_listing(listing)
        return 0


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Every configuration that can start a run (#554)')
    subparsers = parser.add_subparsers(dest='command', required=True)

    list_parser = subparsers.add_parser('list', help='Every scenario set and AutoTrader profile')
    list_parser.add_argument('--kind', choices=[kind.value for kind in ConfigKind], default=None,
                             help='Only one kind')
    list_parser.add_argument('--refresh', action='store_true',
                             help='Walk the configuration roots now')

    show_parser = subparsers.add_parser('show', help='One configuration file in detail')
    show_parser.add_argument('file', help=_FILE_HELP)

    layers_parser = subparsers.add_parser(
        'layers', help='Every value of one configuration file and the layer that set it, without a run')
    layers_parser.add_argument('file', help=_FILE_HELP)
    layers_parser.add_argument('--scenario', default=None, help='For a scenario set, one scenario only')

    args = parser.parse_args()
    cli = ConfigDirectoryCli()
    if args.command == 'list':
        cli.cmd_list(kind=args.kind, refresh=args.refresh)
    elif args.command == 'show':
        sys.exit(cli.cmd_show(args.file))
    elif args.command == 'layers':
        sys.exit(cli.cmd_layers(args.file, scenario=args.scenario))


if __name__ == '__main__':
    main()
