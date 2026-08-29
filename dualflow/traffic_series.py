from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from .ledger import Granularity, TrafficLedger


ChartMetric = Literal["rate", "bucket", "cumulative"]
ChartRange = Literal["today", "7d", "30d"]


@dataclass(frozen=True, slots=True)
class MetricValue:
    upload: float = 0.0
    download: float = 0.0

    @property
    def total(self) -> float:
        return self.upload + self.download


@dataclass(frozen=True, slots=True)
class TrafficSeriesPoint:
    bucket: datetime
    bucket_start: datetime
    bucket_end: datetime
    effective_seconds: float
    campus: MetricValue
    hotspot: MetricValue
    fallback: MetricValue


@dataclass(frozen=True, slots=True)
class TrafficSeries:
    metric: ChartMetric
    range_key: ChartRange
    range_start: datetime
    range_end: datetime
    source_granularity: Granularity
    bucket_seconds: int
    bucket_label: str
    points: tuple[TrafficSeriesPoint, ...]
    campus_total: MetricValue
    hotspot_total: MetricValue
    fallback_total: MetricValue


@dataclass(frozen=True, slots=True)
class _RangeSpec:
    range_start: datetime
    source_granularity: Granularity
    bucket_seconds: int
    bucket_label: str


class TrafficSeriesBuilder:
    """Build honest chart-ready traffic series behind one small interface.

    Callers choose only a metric and a supported time range. Calendar alignment,
    source aggregation, empty-bucket filling, partial-bucket normalization and
    channel separation stay local to this module.
    """

    _CHANNELS = (("campus", "campus"), ("hotspot", "proxy"), ("fallback", "fallback"))

    def __init__(self, ledger: TrafficLedger) -> None:
        self.ledger = ledger

    def build(
        self,
        metric: ChartMetric,
        range_key: ChartRange,
        *,
        now: datetime | None = None,
    ) -> TrafficSeries:
        if metric not in {"rate", "bucket", "cumulative"}:
            raise ValueError(f"unsupported chart metric: {metric}")
        if range_key not in {"today", "7d", "30d"}:
            raise ValueError(f"unsupported chart range: {range_key}")

        current = _aware(now or datetime.now(timezone.utc)).astimezone(self.ledger.local_timezone)
        spec = _range_spec(range_key, current)
        last_start = _floor_bucket(current - timedelta(microseconds=1), spec.bucket_seconds)
        raw: dict[datetime, dict[str, list[int]]] = {}
        raw_totals: dict[str, list[int]] = {
            "campus": [0, 0],
            "hotspot": [0, 0],
            "fallback": [0, 0],
        }

        for output_channel, ledger_channel in self._CHANNELS:
            for point in self.ledger.query_trend(
                spec.source_granularity,
                since=spec.range_start,
                until=current,
                channel=ledger_channel,  # type: ignore[arg-type]
            ):
                bucket = _floor_bucket(point.bucket.astimezone(self.ledger.local_timezone), spec.bucket_seconds)
                if bucket < spec.range_start or bucket > last_start:
                    continue
                values = raw.setdefault(
                    bucket,
                    {"campus": [0, 0], "hotspot": [0, 0], "fallback": [0, 0]},
                )[output_channel]
                values[0] += max(0, int(point.upload_bytes))
                values[1] += max(0, int(point.download_bytes))
                raw_totals[output_channel][0] += max(0, int(point.upload_bytes))
                raw_totals[output_channel][1] += max(0, int(point.download_bytes))

        cumulative = {"campus": [0.0, 0.0], "hotspot": [0.0, 0.0], "fallback": [0.0, 0.0]}
        points: list[TrafficSeriesPoint] = []
        if metric == "cumulative":
            zero = MetricValue()
            points.append(
                TrafficSeriesPoint(
                    bucket=spec.range_start,
                    bucket_start=spec.range_start,
                    bucket_end=spec.range_start,
                    effective_seconds=0.0,
                    campus=zero,
                    hotspot=zero,
                    fallback=zero,
                )
            )
        cursor = spec.range_start
        while cursor <= last_start:
            nominal_end = cursor + timedelta(seconds=spec.bucket_seconds)
            actual_end = min(nominal_end, current)
            effective_seconds = max(1.0, actual_end.timestamp() - cursor.timestamp())
            bucket_values = raw.get(
                cursor,
                {"campus": [0, 0], "hotspot": [0, 0], "fallback": [0, 0]},
            )
            values: dict[str, MetricValue] = {}
            for channel in ("campus", "hotspot", "fallback"):
                upload, download = bucket_values[channel]
                cumulative[channel][0] += upload
                cumulative[channel][1] += download
                if metric == "rate":
                    values[channel] = MetricValue(upload / effective_seconds, download / effective_seconds)
                elif metric == "cumulative":
                    values[channel] = MetricValue(*cumulative[channel])
                else:
                    values[channel] = MetricValue(float(upload), float(download))
            points.append(
                TrafficSeriesPoint(
                    bucket=actual_end if metric == "cumulative" else cursor,
                    bucket_start=cursor,
                    bucket_end=actual_end,
                    effective_seconds=effective_seconds,
                    campus=values["campus"],
                    hotspot=values["hotspot"],
                    fallback=values["fallback"],
                )
            )
            cursor = nominal_end

        return TrafficSeries(
            metric=metric,
            range_key=range_key,
            range_start=spec.range_start,
            range_end=current,
            source_granularity=spec.source_granularity,
            bucket_seconds=spec.bucket_seconds,
            bucket_label=spec.bucket_label,
            points=tuple(points),
            campus_total=MetricValue(*raw_totals["campus"]),
            hotspot_total=MetricValue(*raw_totals["hotspot"]),
            fallback_total=MetricValue(*raw_totals["fallback"]),
        )


def _range_spec(range_key: ChartRange, now: datetime) -> _RangeSpec:
    if range_key == "today":
        return _RangeSpec(
            range_start=now.replace(hour=0, minute=0, second=0, microsecond=0),
            source_granularity="minute",
            bucket_seconds=5 * 60,
            bucket_label="5 分钟",
        )
    if range_key == "7d":
        return _RangeSpec(
            range_start=(now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0),
            source_granularity="hour",
            bucket_seconds=60 * 60,
            bucket_label="1 小时",
        )
    return _RangeSpec(
        range_start=(now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0),
        source_granularity="day",
        bucket_seconds=24 * 60 * 60,
        bucket_label="1 天",
    )


def _floor_bucket(value: datetime, bucket_seconds: int) -> datetime:
    if bucket_seconds == 5 * 60:
        return value.replace(minute=(value.minute // 5) * 5, second=0, microsecond=0)
    if bucket_seconds == 60 * 60:
        return value.replace(minute=0, second=0, microsecond=0)
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("chart time must include a timezone")
    return value


__all__ = [
    "ChartMetric",
    "ChartRange",
    "MetricValue",
    "TrafficSeries",
    "TrafficSeriesBuilder",
    "TrafficSeriesPoint",
]
