"""
FiniexTestingIDE - Live Progress Display
Real-time scenario execution progress with queue-based updates

Features:
- Overhead line: System resources (CPU, RAM) + scenario count
- Per-scenario lines: Progress bar, time, portfolio, trades
- Thread-based polling (300ms updates)
- Flicker-free display using rich.live
- Queue-based updates (ProcessPool compatible)
- Graceful shutdown
- Fully typed with LiveScenarioStats
- Type-safe status handling with ScenarioStatus enum

Usage:
    # In BatchOrchestrator
    display = LiveProgressDisplay(scenarios, live_queue)
    display.start()
    # ... run scenarios ...
    display.stop()
"""

import queue
import threading
import time
from multiprocessing import Queue
from typing import Dict, List, Optional, Union

from rich import box
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from python.framework.constants.currency_constants import (
    format_currency_signed,
    format_currency_simple,
)
from python.framework.logging.bootstrap_logger import get_global_logger
from python.framework.types.live_types.live_core_snapshot_types import LiveCoreSnapshot
from python.framework.types.live_types.live_scenario_stats_types import (
    LiveScenarioStats,
    LiveStatusFrame,
    ScenarioStatus,
)
from python.framework.types.scenario_types.scenario_set_types import SingleScenario
from python.framework.utils.machine_resources_reader import MachineResourcesReader
from python.system.ui.render_failure_reporter import RenderFailureReporter
from python.system.ui.ui_render_utils import prove_printable

vLog = get_global_logger()


class LiveProgressDisplay:
    """
    Live progress display for scenario execution.

    Queue-based design for ProcessPool compatibility.
    Reads updates from multiprocessing.Queue and renders display.

    Shows:
    - System resources (CPU, RAM)
    - Number of running/completed scenarios
    - Per-scenario progress bars with stats
    - Real-time updates every 300ms

    A failure here never ends the batch and is never silent (#586): a frame that cannot be
    read is reported and skipped, a screen that cannot be drawn is replaced by a failure
    screen, and either reaches the global log. The scenarios hand their frames over without
    waiting, so the batch runs on even if this thread ends.
    """

    def __init__(
        self,
        scenarios: List[SingleScenario],
        live_queue: Queue,
        update_interval: float = 0.3,
        run_started_monotonic: Optional[float] = None
    ):
        """
        Initialize live progress display.

        Args:
            scenarios: List of scenarios to track
            live_queue: Queue for receiving live updates
            update_interval: Update interval in seconds (default: 0.3)
            run_started_monotonic: The run's start on this machine's monotonic clock
        """
        self.scenarios = scenarios
        self.live_queue = live_queue
        self.update_interval = update_interval

        # Local stats cache (updated from queue)
        self._stats_cache: Dict[int, LiveScenarioStats] = {}
        self._init_stats_cache()

        # Threading
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Rich console
        self.console = Console()
        self._live: Optional[Live] = None

        # What the runtime is counted from; unknown shows a dash
        self._run_started_monotonic = run_started_monotonic

        # The machine's processors and memory, through the one reader every display uses — with
        # its own window, so a refresh measures since the previous one instead of blocking for a
        # sample of its own
        self._machine = MachineResourcesReader()

        self._failure_reporter = RenderFailureReporter(vLog.error)

    def _init_stats_cache(self) -> None:
        """Initialize stats cache with INITIALIZED status."""
        for idx, scenario in enumerate(self.scenarios):
            self._stats_cache[idx] = LiveScenarioStats(
                core=LiveCoreSnapshot(symbol=scenario.symbol),
                scenario_name=scenario.name,
                scenario_index=idx,
                status=ScenarioStatus.INITIALIZED
            )

    def start(self) -> None:
        """Start the live display thread."""
        with self._lock:
            if self._running:
                return

            self._running = True
            self._thread = threading.Thread(
                target=self._update_loop,
                daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        """Stop the live display thread."""
        # Final render BEFORE stopping
        if self._live:
            try:
                self._live.update(self._screen())
                time.sleep(0.5)  # Give it time to display
            except Exception as error:
                self._failure_reporter.report(
                    'The final progress screen', error,
                    'The screen keeps the frame before it; the batch is unaffected.')

        with self._lock:
            self._running = False

        if self._thread:
            self._thread.join(timeout=2.0)

        # Stop live display
        if self._live:
            self._live.stop()

    def _update_loop(self) -> None:
        """
        Main update loop running in thread.

        Printing happens here, inside the guards, and never in a refresh thread of rich's own:
        a screen whose markup only fails when it is printed is caught like one that cannot be
        built (#586). Only a failure of the live display itself ends the loop, and it is
        reported.
        """
        try:
            # No first screen here: Live prints it on entry, before any guard could catch a
            # screen that fails to print — the loop's first _show() puts it up instead
            with Live(
                console=self.console,
                auto_refresh=False
            ) as live:
                self._live = live

                while self._running:
                    # === 1. Read queue aggressively — do NOT check empty()! ===
                    max_updates_per_cycle = 100  # Prevent infinite loop

                    for _ in range(max_updates_per_cycle):
                        try:
                            # Try to read — raises queue.Empty when empty
                            update = self.live_queue.get_nowait()
                        except queue.Empty:
                            # Queue is truly empty
                            break
                        self._take_update(update)

                    # === 2. Render display (always!) ===
                    self._show(live)

                    # === 3. Wait for the next cycle ===
                    time.sleep(self.update_interval)
        except Exception as error:
            self._running = False
            self._failure_reporter.report(
                'The progress display', error,
                'The display has stopped; the batch is unaffected.')

    def _take_update(self, update: Union[LiveScenarioStats, LiveStatusFrame]) -> None:
        """
        Apply one frame; a frame that cannot be applied is reported and skipped (#586).

        Args:
            update: A frame from a scenario process
        """
        try:
            self._process_update(update)
        except Exception as error:
            self._failure_reporter.report(
                'A progress frame', error, 'The frame is skipped; the batch is unaffected.')

    def _show(self, live: Live) -> None:
        """
        Render and print one screen; a screen that cannot be printed is replaced by a failure
        screen and tried again on the next cycle (#586).

        The screen is proven printable BEFORE the live display holds it: a held screen is
        re-rendered whenever any thread prints, and the batch logs to the console while this
        runs — a report of the failure included.

        Args:
            live: The live display that owns the console
        """
        screen = self._screen()
        try:
            prove_printable(screen, self.console.size.width, self.console.size.height)
        except Exception as error:
            screen = self._failure_screen(error)
            self._failure_reporter.report(
                'The progress screen', error,
                'A failure screen replaces it until it draws again; the batch is unaffected.')
        live.update(screen, refresh=True)

    def _screen(self) -> Panel:
        """
        The progress screen for this moment; one that cannot be built is a failure screen.

        Returns:
            Rich Panel with overhead + scenario progress
        """
        try:
            return self.render()
        except Exception as error:
            self._failure_reporter.report(
                'The progress screen', error,
                'A failure screen replaces it until it draws again; the batch is unaffected.')
            return self._failure_screen(error)

    @staticmethod
    def _failure_screen(error: Exception) -> Panel:
        """
        What stands on screen while the progress cannot be drawn.

        Args:
            error: The failure

        Returns:
            A plain panel naming it
        """
        return Panel(
            Text(f'⚠ progress display failed: {type(error).__name__} — see the global log',
                 style='yellow'),
            title='[bold cyan]🔬 Strategy Execution Progress[/bold cyan]',
            border_style='yellow', box=box.ROUNDED)

    def _process_update(self, update: Union[LiveScenarioStats, LiveStatusFrame]) -> None:
        """
        Process a single typed frame from the queue and update the cache.

        Args:
            update: Either a full progress frame (LiveScenarioStats) or a
                lightweight status-only frame (LiveStatusFrame).
        """
        with self._lock:
            # Status-only frame: touch only the cached scenario's status —
            # never overwrite progress (a status update can arrive before any ticks).
            if isinstance(update, LiveStatusFrame):
                cached = self._stats_cache.get(update.scenario_index)
                if cached:
                    cached.status = update.status
                return

            # Full progress frame replaces the cache entry.
            self._stats_cache[update.scenario_index] = update

    def render(self) -> Panel:
        """
        Render the live display from the frames taken so far (#586: public, so a test renders
        it without the display thread).

        Returns:
            Rich Panel with overhead + scenario progress
        """
        # Get all stats from cache
        with self._lock:
            all_stats = list(self._stats_cache.values())

        # Build overhead line
        overhead = self._build_overhead(all_stats)

        # Build scenario table
        scenario_table = self._build_scenario_table(all_stats)

        # Combine into panel
        layout = Layout()
        layout.split_column(
            Layout(overhead, size=3),
            Layout(scenario_table)
        )

        return Panel(
            layout,
            title='[bold cyan]🔬 Strategy Execution Progress[/bold cyan]',
            border_style='cyan',
            box=box.ROUNDED
        )

    def _build_overhead(self, all_stats: List[LiveScenarioStats]) -> str:
        """
        Build overhead resource lines (2 lines).

        Line 1: System resources + total runtime
        Line 2: Scenario status breakdown (warmup / waiting / running / completed)

        Args:
            all_stats: List of LiveScenarioStats objects

        Returns:
            Formatted 2-line string
        """
        # Count scenarios by status group
        warmup_statuses = (
            ScenarioStatus.WARMUP_COVERAGE,
            ScenarioStatus.WARMUP_DATA_TICKS,
            ScenarioStatus.WARMUP_DATA_BARS,
            ScenarioStatus.WARMUP_TRADER,
        )
        waiting_statuses = (
            ScenarioStatus.INITIALIZED,
            ScenarioStatus.BARRIER,
            ScenarioStatus.INIT_PROCESS,
        )
        warmup_count = sum(1 for s in all_stats if s.status in warmup_statuses)
        waiting_count = sum(1 for s in all_stats if s.status in waiting_statuses)
        running_count = sum(1 for s in all_stats if s.status == ScenarioStatus.RUNNING)
        completed_count = sum(1 for s in all_stats if s.status == ScenarioStatus.COMPLETED)
        total_count = len(self.scenarios)

        # System resources — 0.0 CPU only while no window has passed yet, right after the start
        machine = self._machine.read()
        cpu_percent = machine.cpu.used_pct if machine.cpu.used_pct is not None else 0.0
        ram_used_gb = machine.memory.used_bytes / (1024**3)
        ram_total_gb = machine.memory.limit_bytes / (1024**3)

        # The run's own runtime, not the screen's
        runtime_str = '—'
        if self._run_started_monotonic is not None:
            elapsed = int(time.monotonic() - self._run_started_monotonic)
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            runtime_str = f'{h:02d}:{m:02d}:{s:02d}'

        line1 = (
            f'[bold yellow]⚡ System Resources[/bold yellow] │ '
            f'[cyan]CPU:[/cyan] {cpu_percent:>5.1f}% │ '
            f'[cyan]RAM:[/cyan] {ram_used_gb:>5.1f}/{ram_total_gb:.1f} GB │ '
            f'[dim]Runtime:[/dim] {runtime_str}'
        )
        line2 = (
            f'[yellow]⏳ Warmup:[/yellow] {warmup_count:<4} │ '
            f'[cyan]🚦 Waiting:[/cyan] {waiting_count:<4} │ '
            f'[green]🔬 Running:[/green] {running_count}/{total_count} │ '
            f'[blue]✅ Completed:[/blue] {completed_count}/{total_count}'
        )

        return f'{line1}\n{line2}'

    def _get_status_sort_priority(self, status: ScenarioStatus) -> int:
        """
        Sort priority for display ordering (lower = shown first).

        Args:
            status: ScenarioStatus enum value

        Returns:
            Integer priority (0 = highest)
        """
        match status:
            case ScenarioStatus.RUNNING:
                return 0
            case ScenarioStatus.FINISHED_WITH_ERROR:
                return 1
            case ScenarioStatus.BARRIER | ScenarioStatus.INIT_PROCESS:
                return 2
            case (ScenarioStatus.WARMUP_COVERAGE
                  | ScenarioStatus.WARMUP_DATA_TICKS
                  | ScenarioStatus.WARMUP_DATA_BARS
                  | ScenarioStatus.WARMUP_TRADER):
                return 3
            case ScenarioStatus.INITIALIZED:
                return 4
            case ScenarioStatus.COMPLETED:
                return 5
            case _:
                return 6

    def _build_scenario_table(
        self,
        all_stats: List[LiveScenarioStats]
    ) -> Table:
        """
        Build scenario progress table.

        Sorts and truncates rows when more scenarios exist than the
        console height can display. Running scenarios appear first,
        completed scenarios last.

        Args:
            all_stats: List of LiveScenarioStats objects

        Returns:
            Rich Table with scenario progress bars
        """
        table = Table(show_header=False, box=None, padding=(0, 1))

        # Add columns
        name_length = 25
        table.add_column('Icon', width=2)
        table.add_column('Scenario', width=name_length)
        table.add_column('Progress', width=20)
        table.add_column('Stats', width=50)

        if not all_stats:
            table.add_row(
                '',
                '',
                '[yellow]No scenarios running...[/yellow]',
                ''
            )
            return table

        # Sort + truncate when more scenarios than console can display.
        # Each row occupies 2 terminal lines (stats_text contains \n).
        # Panel border (2) + overhead section (3) + divider (1) + buffer (2) = 8.
        # Overhead is now 2 lines, so buffer accounts for the extra line.
        console_height = self.console.size.height
        max_rows = max(1, (console_height - 8) // 2)

        hidden_count = 0
        display_stats = all_stats
        if len(all_stats) > max_rows:
            display_stats = sorted(
                all_stats,
                key=lambda s: self._get_status_sort_priority(s.status)
            )
            if len(display_stats) > max_rows:
                # Reserve 1 slot for the "N more hidden" summary row
                cutoff = max_rows - 1
                hidden_stats = display_stats[cutoff:]
                hidden_count = len(hidden_stats)
                display_stats = display_stats[:cutoff]

        # Add scenario rows
        for stats in display_stats:
            # Truncate scenario name
            name = stats.scenario_name
            if len(name) > name_length - 2:
                name = name[:name_length - 5] + '...'

            # Status-based icon and color
            icon, name_color = self._get_status_display(stats.status)

            # Progress bar and text
            progress_text = self._build_progress_text(stats)

            # Stats
            total_trades = stats.core.total_trades
            winning = stats.core.winning_trades
            losing = stats.core.losing_trades

            trades = ''
            # Only show trades when not in initial states
            if stats.status not in (
                ScenarioStatus.INITIALIZED,
                ScenarioStatus.WARMUP_COVERAGE,
                ScenarioStatus.WARMUP_DATA_TICKS,
                ScenarioStatus.WARMUP_DATA_BARS,
                ScenarioStatus.WARMUP_TRADER,
                ScenarioStatus.INIT_PROCESS,
                ScenarioStatus.BARRIER
            ):
                trades = f'Trades: {total_trades} ({winning}W / {losing}L)'

            # Format P/L
            value_text = self._build_value_text(stats.core)

            # AwarenessChannel suffix (truncated to 30 chars)
            awareness_suffix = ''
            if stats.core.last_awareness is not None:
                a_msg = stats.core.last_awareness.message
                if len(a_msg) > 30:
                    a_msg = a_msg[:30] + '…'
                a_level = stats.core.last_awareness.level.value
                if a_level == 'alert':
                    a_suffix_color = 'bold red'
                    a_icon = '!!'
                elif a_level == 'notice':
                    a_suffix_color = 'yellow'
                    a_icon = '!'
                else:
                    a_suffix_color = 'dim'
                    a_icon = 'i'
                # The strategy's words are text, never markup (#586)
                awareness_suffix = (f' [{a_suffix_color}]· {a_icon} {escape(a_msg)}'
                                    f'[/{a_suffix_color}]')

            stats_text = (
                f'{value_text} \n'
                f'[blue]{trades}[/blue]{awareness_suffix}'
            )

            # Add row
            table.add_row(
                icon,
                f'[{name_color}]{escape(name)}[/{name_color}]',
                progress_text,
                stats_text
            )

        if hidden_count > 0:
            hidden_completed = sum(
                1 for s in all_stats
                if s not in display_stats and s.status == ScenarioStatus.COMPLETED
            )
            hidden_other = hidden_count - hidden_completed
            parts = []
            if hidden_completed:
                parts.append(f'{hidden_completed} completed')
            if hidden_other:
                parts.append(f'{hidden_other} pending')
            table.add_row(
                '[dim]…[/dim]',
                f"[dim]+{hidden_count} more hidden ({', '.join(parts)})[/dim]",
                '',
                ''
            )

        return table

    @staticmethod
    def _build_value_text(core: LiveCoreSnapshot) -> str:
        """
        The account's value and its change since the first price, a dash for what is unknown.

        Args:
            core: The scenario's latest frame core

        Returns:
            Rich markup
        """
        if core.equity is None:
            return '[dim]—[/dim]'
        change = core.equity_change()
        if change is None:
            return f'{format_currency_signed(core.equity, core.account_currency)} [dim](—)[/dim]'
        color, sign = ('green', '+') if change >= 0 else ('red', '-')
        return (f'[{color}]{format_currency_signed(core.equity, core.account_currency)}[/{color}] '
                f'[dim]({sign}{format_currency_simple(change, core.account_currency)})[/dim]')

    def _get_status_display(self, status: ScenarioStatus) -> tuple[str, str]:
        """
        Get icon and color for a scenario status.

        Args:
            status: ScenarioStatus enum value

        Returns:
            Tuple of (icon, name_color)
        """
        match status:
            case ScenarioStatus.INITIALIZED:
                return '⏸️', 'dim'
            case ScenarioStatus.WARMUP_COVERAGE:
                return '📊', 'dim'
            case ScenarioStatus.WARMUP_DATA_TICKS:
                return '🔥', 'yellow'
            case ScenarioStatus.WARMUP_DATA_BARS:
                return '🔥', 'yellow'
            case ScenarioStatus.WARMUP_TRADER:
                return '🔥', 'yellow'
            case ScenarioStatus.INIT_PROCESS:
                return '⚙️', 'cyan'
            case ScenarioStatus.BARRIER:
                return '🚦', 'cyan'
            case ScenarioStatus.RUNNING:
                return '🔬', 'cyan'
            case ScenarioStatus.COMPLETED:
                return '✅', 'green'
            case ScenarioStatus.FINISHED_WITH_ERROR:
                return '❌', 'red'
            case _:
                return '❓', 'white'

    def _build_progress_text(self, stats: LiveScenarioStats) -> str:
        """
        Build progress bar and text based on scenario status.

        Args:
            stats: LiveScenarioStats object

        Returns:
            Formatted progress string
        """
        # Status-specific messages for non-running states
        match stats.status:
            case ScenarioStatus.INITIALIZED:
                return '[dim]Initialized[/dim]'
            case ScenarioStatus.WARMUP_COVERAGE:
                return '[yellow]Loading coverage...[/yellow]'
            case ScenarioStatus.WARMUP_DATA_TICKS:
                return '[yellow]Loading ticks...[/yellow]'
            case ScenarioStatus.WARMUP_DATA_BARS:
                return '[yellow]Rendering bars...[/yellow]'
            case ScenarioStatus.WARMUP_TRADER:
                return '[yellow]Loading broker...[/yellow]'
            case ScenarioStatus.INIT_PROCESS:
                return '[cyan]Starting...[/cyan]'
            case ScenarioStatus.BARRIER:
                return '[cyan]Waiting...[/cyan]'

        # For RUNNING and COMPLETED: show progress bar
        progress_percent = stats.progress_percent
        bar_width = 20
        filled = int((progress_percent / 100.0) * bar_width)
        bar = '█' * filled + '░' * (bar_width - filled)

        return f'{bar} {progress_percent:>5.1f}%'
