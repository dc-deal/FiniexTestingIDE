"""
Coverage and bars endpoints.

GET /api/v1/brokers/{broker}/symbols/{symbol}/coverage
GET /api/v1/brokers/{broker}/symbols/{symbol}/gaps?data_origin_class=<class>&since=<iso>
GET /api/v1/brokers/{broker}/symbols/{symbol}/bars?timeframe=M30&from=<iso>&to=<iso>&limit=<n>
GET /api/v1/brokers/{broker}/symbols/{symbol}/indicators/atr?timeframe=M5&from=&to=&period=14
"""

from typing import Optional

import pandas as pd
from fastapi import APIRouter, Query, Response

from python.api.api_error_catalog import (
    BAR_FILE_MISSING,
    BROKER_NOT_FOUND,
    COVERAGE_REPORT_UNAVAILABLE,
    INVALID_LIMIT,
    INVALID_PERIOD,
    INVALID_RANGE,
    INVALID_TIMEFRAME,
    NO_BARS_IN_RANGE,
    NO_BARS_INDEXED,
    SYMBOL_NOT_FOUND,
    TIMEFRAME_NOT_RENDERED,
    api_error,
)
from python.api.api_query_params import parse_iso_query
from python.api.api_route_documents import describes
from python.data_management.index.bars_index_manager import BarsIndexManager
from python.framework.discoveries.data_coverage.data_coverage_report_cache import (
    DataCoverageReportCache,
)
from python.framework.types.api.api_types import (
    BarResponse,
    CoverageGapsResponse,
    CoverageResponse,
    GapResponse,
    GapYearResponse,
    IndicatorPointResponse,
)
from python.framework.types.config_types.data_origin_config_types import OriginClass
from python.framework.types.data_origin_types import joined_distinct
from python.framework.types.indicator_types import MaType
from python.framework.utils.time_utils import ensure_utc_aware
from python.framework.utils.timeframe_config_utils import TimeframeConfig
from python.framework.utils.trading_math.indicators.atr import atr_series
from python.framework.utils.trading_math.indicators.wilder_moving_average import (
    rma_warmup_bars,
)

router = APIRouter()

MAX_BARS = 10_000

# The bar response body is a bare array, because that is what existing clients read.
# Everything a reader needs ABOUT the rows therefore travels as headers: a client that
# does not know them is unaffected, and a silently shortened payload stops being possible.
HEADER_COUNT = 'X-Bar-Count'
HEADER_TOTAL = 'X-Bar-Total'
HEADER_LIMIT = 'X-Bar-Limit'
HEADER_TRUNCATED = 'X-Bar-Truncated'

# Three facts a caller cannot infer from the rows and has no second chance to get right:
# a bar is stamped with the OPEN of its period (pandas resample labels left), the stamp is
# UTC, and OHLC is of the price the FILE was rendered from — traded or midpoint, its stamp says.
HEADER_TIME_BASIS = 'X-Bar-Time-Basis'
HEADER_TIMEZONE = 'X-Bar-Timezone'
HEADER_PRICE_BASIS = 'X-Bar-Price-Basis'

TIME_BASIS = 'open'
TIMEZONE = 'UTC'
# The price basis is NOT a constant and no longer read from config: it is a property of the
# FILE, stamped when it was rendered and carried in the bar index. Config says what a render
# would produce today; during a re-render half the archive still holds the previous basis,
# and a header that declares the config is wrong for exactly those files.

# An indicator's value means nothing without the convention behind it, and the convention
# is exactly what a reader cannot infer from the rows. "ATR" means Wilder's smoothing
# everywhere outside a given repository, so the response says which one it actually used
# rather than leaving the caller to assume.
HEADER_SMOOTHING = 'X-Indicator-Smoothing'
HEADER_PERIOD = 'X-Indicator-Period'
HEADER_TIMEFRAME = 'X-Indicator-Timeframe'

MAX_INDICATOR_PERIOD = 500


def _load_index() -> BarsIndexManager:
    index = BarsIndexManager()
    index.load_index()
    return index


def _require_broker_symbol(index: BarsIndexManager, broker: str, symbol: str) -> None:
    if broker not in index.list_broker_types():
        raise api_error(BROKER_NOT_FOUND, broker=broker)
    if symbol not in index.list_symbols(broker_type=broker):
        raise api_error(SYMBOL_NOT_FOUND, symbol=symbol, broker=broker)


def _read_rendered_bars(index: BarsIndexManager, broker: str, symbol: str,
                        timeframe: str) -> pd.DataFrame:
    """
    Every bar the archive holds for one timeframe of a symbol.

    Args:
        index: The loaded bar index
        broker: The broker
        symbol: The symbol
        timeframe: The timeframe

    Returns:
        The bar file's rows; a timeframe the index does not list, and a file it lists that is not
        on the disk, are refused with a cause of their own
    """
    bar_file = index.get_bar_file(broker, symbol, timeframe)
    if bar_file is None:
        raise api_error(TIMEFRAME_NOT_RENDERED, broker=broker, symbol=symbol, timeframe=timeframe)
    try:
        return pd.read_parquet(bar_file)
    except FileNotFoundError as e:
        raise api_error(BAR_FILE_MISSING, broker=broker, symbol=symbol, timeframe=timeframe) from e


@router.get('/brokers/{broker}/symbols/{symbol}/coverage', response_model=CoverageResponse,
            openapi_extra=describes('market-data'))
def get_coverage(broker: str, symbol: str) -> CoverageResponse:
    """Return available date range and timeframes for a broker/symbol pair."""
    index = _load_index()
    _require_broker_symbol(index, broker, symbol)

    stats = index.get_symbol_stats(broker, symbol)
    if not stats:
        raise api_error(NO_BARS_INDEXED, broker=broker, symbol=symbol)

    start_times = [pd.Timestamp(v['start_time']) for v in stats.values()]
    end_times = [pd.Timestamp(v['end_time']) for v in stats.values()]

    # Whose data the bars were rendered from, over every timeframe (#647)
    origin = index.get_symbol_origin(broker, symbol)

    return CoverageResponse(
        start=min(start_times).isoformat(),
        end=max(end_times).isoformat(),
        timeframes=sorted(stats.keys()),
        data_origin_classes=joined_distinct(
            [origin_class.value for origin_class in origin.origin_classes]),
        collected_since=origin.collected_since.isoformat() if origin.collected_since else None,
    )


@router.get('/brokers/{broker}/symbols/{symbol}/bars', response_model=list[BarResponse],
            openapi_extra=describes('market-data'))
def get_bars(
    response: Response,
    broker: str,
    symbol: str,
    timeframe: str,
    from_text: str = Query(..., alias='from'),
    to_text: str = Query(..., alias='to'),
    limit: int = Query(MAX_BARS),
) -> list[BarResponse]:
    """
    Return OHLCV bars for a broker/symbol/timeframe within a date range.

    Timestamps in the response are UTC unix seconds and mark the bar's OPEN.
    The caller states its own row cap via `limit`; omitting it applies MAX_BARS.
    A response that was cut says so in its headers rather than ending silently.

    Args:
        response: FastAPI response, carries the row and semantics headers
        broker: Broker type identifier the bars were rendered for
        symbol: Trading symbol
        timeframe: Timeframe key (M1, M5, ...)
        from_text: Range start, inclusive — ISO-8601, an instant without an offset read as UTC
        to_text: Range end, inclusive — ISO-8601, an instant without an offset read as UTC
        limit: Maximum rows to return, at most MAX_BARS

    Returns:
        Bars within the range, oldest first, at most `limit` of them
    """
    if not TimeframeConfig.exists(timeframe):
        raise api_error(INVALID_TIMEFRAME, timeframe=timeframe, valid=TimeframeConfig.sorted())

    if limit < 1 or limit > MAX_BARS:
        raise api_error(INVALID_LIMIT, maximum=MAX_BARS, limit=limit)

    # Read strictly: a bare number is refused rather than taken as Unix seconds, which is what
    # a `datetime` parameter does — `from=2026` would become 1970-01-01T00:33:46Z (contract 35)
    from_utc = ensure_utc_aware(parse_iso_query(from_text, 'from'))
    to_utc = ensure_utc_aware(parse_iso_query(to_text, 'to'))

    if from_utc >= to_utc:
        raise api_error(INVALID_RANGE)

    index = _load_index()
    _require_broker_symbol(index, broker, symbol)

    df = _read_rendered_bars(index, broker, symbol, timeframe)
    mask = (df['timestamp'] >= from_utc) & (df['timestamp'] <= to_utc)
    matched = df[mask]

    # The row count is taken BEFORE the cap: 'how many were there' is the number a
    # caller needs to page the rest, and it is exactly what head() throws away.
    total = len(matched)
    page = matched.head(limit)

    response.headers[HEADER_COUNT] = str(len(page))
    response.headers[HEADER_TOTAL] = str(total)
    response.headers[HEADER_LIMIT] = str(limit)
    response.headers[HEADER_TRUNCATED] = 'true' if total > limit else 'false'
    response.headers[HEADER_TIME_BASIS] = TIME_BASIS
    response.headers[HEADER_TIMEZONE] = TIMEZONE
    response.headers[HEADER_PRICE_BASIS] = index.get_price_basis(broker, symbol, timeframe)

    return [
        BarResponse(
            t=int(row['timestamp'].timestamp()),
            o=row['open'],
            h=row['high'],
            l=row['low'],
            c=row['close'],
            v=row['volume'],
            tc=int(row['tick_count']),
        )
        for _, row in page.iterrows()
    ]


@router.get('/brokers/{broker}/symbols/{symbol}/gaps', response_model=CoverageGapsResponse,
            openapi_extra=describes('gaps'))
def get_gaps(
    broker: str,
    symbol: str,
    data_origin_class: Optional[OriginClass] = Query(None),
    since: Optional[str] = Query(None, description='ISO-8601; naive reads as UTC'),
) -> CoverageGapsResponse:
    """
    Return the interruptions in a symbol's archive, with what each one was and whose data it
    lies in.

    A venue outage and a quiet weekend are different facts, and a caller should not have to
    infer which from a duration. The categories come from the market's own rules — a forex
    weekend is expected closure, a crypto one is not, because crypto never closes. The origin
    says whose silence a gap is: a venue's published history holds tens of thousands of gaps in
    which nobody traded, and our own collection a few in which the collector was down.

    The filters narrow `gaps` only: `data_origin_class` to the gaps in data of that origin, `since`
    to the gaps that start at or after it. `gap_counts` and `gaps_by_year` always describe the
    whole archive.

    Served from the discovery cache, which invalidates on the source bars and on its own
    configuration; each gap's origin is read from the tick index, as the coverage report reads
    it. This route computes nothing of its own.

    Args:
        broker: Broker type identifier
        symbol: Trading symbol
        data_origin_class: Only the gaps in data of this origin class
        since: Only the gaps that start at or after this instant (ISO-8601; naive reads as UTC;
            anything else is refused with a 400)

    Returns:
        The coverage span, the gap count per category, the gaps per year and origin, and the
        gaps the filters asked for
    """
    index = _load_index()
    _require_broker_symbol(index, broker, symbol)

    report = DataCoverageReportCache().get_report(broker, symbol)
    if report is None or report.start_time is None:
        raise api_error(COVERAGE_REPORT_UNAVAILABLE, broker=broker, symbol=symbol)

    since_at = parse_iso_query(since, 'since')
    report.attribute_gaps()
    since_utc = ensure_utc_aware(since_at) if since_at is not None else None
    served = [
        gap for gap in report.gaps
        if (data_origin_class is None or gap.origin_class == data_origin_class)
        and (since_utc is None or (gap.gap_start is not None and ensure_utc_aware(gap.gap_start) >= since_utc))
    ]

    return CoverageGapsResponse(
        symbol=symbol,
        broker=broker,
        start=report.start_time.isoformat(),
        end=report.end_time.isoformat(),
        gap_counts={k: v for k, v in report.gap_counts.items() if v},
        gaps_by_year=[
            GapYearResponse(
                year=row.year, data_origin_class=row.origin_class, short=row.short,
                moderate=row.moderate, large=row.large,
                hours_without_data=row.hours_without_data)
            for row in report.summary_by_year_and_origin()
        ],
        gaps=[
            GapResponse(
                start=gap.gap_start.isoformat() if gap.gap_start else '',
                end=gap.gap_end.isoformat() if gap.gap_end else '',
                seconds=gap.gap_seconds,
                category=gap.category,
                reason=gap.reason,
                data_origin_class=gap.origin_class,
                data_origin_class_after=gap.origin_class_after,
            )
            for gap in served
        ],
    )


@router.get(
    '/brokers/{broker}/symbols/{symbol}/indicators/atr',
    response_model=list[IndicatorPointResponse],
    openapi_extra=describes('market-data'),
)
def get_atr(
    response: Response,
    broker: str,
    symbol: str,
    timeframe: str,
    from_text: str = Query(..., alias='from'),
    to_text: str = Query(..., alias='to'),
    period: int = Query(14),
    smoothing: MaType = Query(MaType.RMA),
    limit: int = Query(MAX_BARS),
) -> list[IndicatorPointResponse]:
    """
    Return the Average True Range over a range, one value per bar.

    The smoothing is RECURSIVE, so the value at the first requested bar depends on bars
    BEFORE it. This route therefore computes over a lead-in ahead of `from` and returns only
    the requested span — asking for a range and computing only that range would hand back a
    seed, not an ATR, and it would look like a number.

    Which average smoothed it is declared in the response, because "ATR" means Wilder's
    everywhere outside this project and a caller cannot tell from the rows.

    Args:
        response: FastAPI response, carries the convention headers
        broker: Broker type identifier
        symbol: Trading symbol
        timeframe: Timeframe key (M1, M5, ...)
        from_text: Range start, inclusive — ISO-8601, an instant without an offset read as UTC
        to_text: Range end, inclusive — ISO-8601, an instant without an offset read as UTC
        period: ATR period
        smoothing: Which average smooths the true range; Wilder by definition
        limit: Maximum rows to return, at most MAX_BARS

    Returns:
        One value per bar in the range, oldest first
    """
    if not TimeframeConfig.exists(timeframe):
        raise api_error(INVALID_TIMEFRAME, timeframe=timeframe, valid=TimeframeConfig.sorted())

    if period < 1 or period > MAX_INDICATOR_PERIOD:
        raise api_error(INVALID_PERIOD, maximum=MAX_INDICATOR_PERIOD, period=period)

    if limit < 1 or limit > MAX_BARS:
        raise api_error(INVALID_LIMIT, maximum=MAX_BARS, limit=limit)

    # Read strictly: a bare number is refused rather than taken as Unix seconds, which is what
    # a `datetime` parameter does — `from=2026` would become 1970-01-01T00:33:46Z (contract 35)
    from_utc = ensure_utc_aware(parse_iso_query(from_text, 'from'))
    to_utc = ensure_utc_aware(parse_iso_query(to_text, 'to'))

    if from_utc >= to_utc:
        raise api_error(INVALID_RANGE)

    index = _load_index()
    _require_broker_symbol(index, broker, symbol)

    df = _read_rendered_bars(index, broker, symbol, timeframe)

    # The lead-in: enough history before `from` for the smoothing to have shed its seed.
    # Taken by ROW COUNT, not by a calendar offset — a calendar window silently under-delivers
    # across a market closure, which is how a warmup ends up short without anyone noticing.
    lead_in = df[df['timestamp'] < from_utc].tail(rma_warmup_bars(period))
    requested = df[(df['timestamp'] >= from_utc) & (df['timestamp'] <= to_utc)]
    window = pd.concat([lead_in, requested])

    if requested.empty:
        raise api_error(NO_BARS_IN_RANGE, broker=broker, symbol=symbol)

    values = atr_series(
        window['high'], window['low'], window['close'], period, smoothing=smoothing,
    ).tail(len(requested))

    rows = [
        IndicatorPointResponse(t=int(stamp.timestamp()), v=float(value))
        for stamp, value in zip(requested['timestamp'], values)
        if pd.notna(value)
    ]
    total = len(rows)
    page = rows[:limit]

    response.headers[HEADER_COUNT] = str(len(page))
    response.headers[HEADER_TOTAL] = str(total)
    response.headers[HEADER_LIMIT] = str(limit)
    response.headers[HEADER_TRUNCATED] = 'true' if total > limit else 'false'
    response.headers[HEADER_TIME_BASIS] = TIME_BASIS
    response.headers[HEADER_TIMEZONE] = TIMEZONE
    response.headers[HEADER_SMOOTHING] = smoothing.value
    response.headers[HEADER_PERIOD] = str(period)
    response.headers[HEADER_TIMEFRAME] = timeframe

    return page
