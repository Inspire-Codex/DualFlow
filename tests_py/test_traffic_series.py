from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dualflow.ledger import TrafficLedger
from dualflow.traffic_series import TrafficSeriesBuilder


UTC = timezone.utc


def seed_total(
    ledger: TrafficLedger,
    granularity: str,
    bucket: datetime,
    channel: str,
    upload: int,
    download: int,
) -> None:
    with ledger._connection:
        ledger._connection.execute(
            """
            INSERT INTO traffic_aggregates (
                granularity, bucket_epoch, entity_type, entity_value, channel,
                upload_bytes, download_bytes
            ) VALUES (?, ?, 'total', '', ?, ?, ?)
            """,
            (granularity, bucket.timestamp(), channel, upload, download),
        )


def test_today_series_exposes_real_rate_bucket_and_cumulative_values(tmp_path) -> None:
    ledger = TrafficLedger(tmp_path / "traffic.db", local_timezone=UTC)
    now = datetime(2026, 8, 27, 0, 12, tzinfo=UTC)
    try:
        seed_total(ledger, "minute", datetime(2026, 8, 27, 0, 0, tzinfo=UTC), "campus", 60, 240)
        seed_total(ledger, "minute", datetime(2026, 8, 27, 0, 1, tzinfo=UTC), "campus", 60, 240)
        seed_total(ledger, "minute", datetime(2026, 8, 27, 0, 5, tzinfo=UTC), "proxy", 100, 500)

        builder = TrafficSeriesBuilder(ledger)
        rate = builder.build("rate", "today", now=now)
        bucket = builder.build("bucket", "today", now=now)
        cumulative = builder.build("cumulative", "today", now=now)

        assert rate.bucket_seconds == 300
        assert rate.bucket_label == "5 分钟"
        assert len(rate.points) == 3
        assert rate.points[0].campus.total == pytest.approx(2.0)
        assert rate.points[0].campus.upload == pytest.approx(0.4)
        assert rate.points[0].campus.download == pytest.approx(1.6)
        assert rate.points[1].hotspot.total == pytest.approx(2.0)
        assert rate.points[2].effective_seconds == 120

        assert bucket.points[0].campus.total == 600
        assert bucket.points[1].hotspot.total == 600
        assert len(cumulative.points) == 4
        assert cumulative.points[0].campus.total == 0
        assert cumulative.points[1].campus.total == 600
        assert cumulative.points[2].campus.total == 600
        assert cumulative.points[2].hotspot.total == 600
        assert cumulative.points[3].hotspot.total == 600
    finally:
        ledger.close()


def test_thirty_day_series_uses_calendar_days_and_fills_empty_buckets(tmp_path) -> None:
    ledger = TrafficLedger(tmp_path / "traffic.db", local_timezone=UTC)
    now = datetime(2026, 8, 30, 12, 0, tzinfo=UTC)
    try:
        seed_total(ledger, "day", datetime(2026, 8, 1, 0, 0, tzinfo=UTC), "fallback", 10, 90)
        seed_total(ledger, "day", datetime(2026, 8, 30, 0, 0, tzinfo=UTC), "campus", 20, 180)

        series = TrafficSeriesBuilder(ledger).build("cumulative", "30d", now=now)

        assert series.bucket_label == "1 天"
        assert len(series.points) == 31
        assert series.points[0].bucket == datetime(2026, 8, 1, 0, 0, tzinfo=UTC)
        assert series.points[0].fallback.total == 0
        assert series.points[1].fallback.total == 100
        assert series.points[11].fallback.total == 100
        assert series.points[-1].campus.total == 200
        assert series.points[-1].fallback.total == 100
        assert series.points[-1].effective_seconds == 12 * 60 * 60
    finally:
        ledger.close()


def test_seven_day_window_uses_seven_local_calendar_dates_and_rejects_naive_now(tmp_path) -> None:
    ledger = TrafficLedger(tmp_path / "traffic.db", local_timezone=UTC)
    now = datetime(2026, 8, 27, 10, 30, tzinfo=UTC)
    try:
        series = TrafficSeriesBuilder(ledger).build("bucket", "7d", now=now)

        assert series.range_start == datetime(2026, 8, 21, 0, 0, tzinfo=UTC)
        assert series.points[0].bucket.date().isoformat() == "2026-08-21"
        assert series.points[-1].bucket.date().isoformat() == "2026-08-27"
        with pytest.raises(ValueError, match="timezone"):
            TrafficSeriesBuilder(ledger).build("rate", "today", now=datetime(2026, 8, 27, 10, 30))
    finally:
        ledger.close()
