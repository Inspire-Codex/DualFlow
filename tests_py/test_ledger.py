from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone

from dualflow.ledger import TrafficLedger, classify_channel
from dualflow.types import ConnectionSnapshot


UTC = timezone.utc


def snapshot(
    connection_id: str,
    observed_at: datetime,
    *,
    started_at: datetime | None = None,
    upload: int = 0,
    download: int = 0,
    process_path: str = r"C:\Apps\video.exe",
    process_name: str = "video.exe",
    host: str = "video.example.com",
    destination_ip: str = "203.0.113.10",
    chains: tuple[str, ...] = ("Biuuu",),
) -> ConnectionSnapshot:
    return ConnectionSnapshot(
        connection_id=connection_id,
        observed_at=observed_at,
        started_at=started_at or observed_at - timedelta(seconds=10),
        process_name=process_name,
        process_path=process_path,
        host=host,
        destination_ip=destination_ip,
        destination_port=443,
        network="tcp",
        rule="MATCH",
        rule_payload="",
        chains=chains,
        upload_bytes=upload,
        download_bytes=download,
    )


def test_first_frame_is_baseline_then_deltas_are_aggregated(tmp_path) -> None:
    database = tmp_path / "ledger.sqlite3"
    start = datetime(2026, 8, 27, 2, 0, tzinfo=UTC)
    with TrafficLedger(database, local_timezone=UTC) as ledger:
        connection_started = start - timedelta(seconds=10)
        assert ledger.ingest(
            [snapshot("a", start, started_at=connection_started, upload=100, download=200)]
        ) == ()

        deltas = ledger.ingest(
            [
                snapshot(
                    "a",
                    start + timedelta(seconds=1),
                    started_at=connection_started,
                    upload=125,
                    download=275,
                )
            ]
        )
        assert len(deltas) == 1
        assert deltas[0].upload_bytes == 25
        assert deltas[0].download_bytes == 75
        assert deltas[0].total_bytes == 100
        assert deltas[0].channel == "proxy"

        trend = ledger.query_trend("minute", channel="proxy")
        assert len(trend) == 1
        assert trend[0].total_bytes == 100
        assert ledger.daily_bytes("total", channel="proxy", on_date=start.date()) == 100

        processes = ledger.top_entities("process", channel="proxy")
        domains = ledger.top_entities("domain", channel="proxy")
        assert [(item.entity_value, item.total_bytes) for item in processes] == [
            (r"C:\Apps\video.exe", 100)
        ]
        assert [(item.entity_value, item.total_bytes) for item in domains] == [
            ("video.example.com", 100)
        ]


def test_counter_rollback_and_started_at_change_create_new_baselines(tmp_path) -> None:
    start = datetime(2026, 8, 27, 3, 0, tzinfo=UTC)
    connection_started = start - timedelta(seconds=10)
    with TrafficLedger(tmp_path / "ledger.db", local_timezone=UTC) as ledger:
        ledger.ingest([snapshot("reuse", start, started_at=connection_started, upload=100)])
        assert ledger.ingest(
            [snapshot("reuse", start + timedelta(seconds=1), started_at=connection_started, upload=110)]
        )[0].total_bytes == 10

        # A lifetime counter rollback must not be charged as fresh traffic.
        assert ledger.ingest(
            [snapshot("reuse", start + timedelta(seconds=2), started_at=connection_started, upload=2)]
        ) == ()
        assert ledger.ingest(
            [snapshot("reuse", start + timedelta(seconds=3), started_at=connection_started, upload=7)]
        )[0].total_bytes == 5

        changed_start = start + timedelta(seconds=3)
        assert ledger.ingest(
            [snapshot("reuse", start + timedelta(seconds=4), started_at=changed_start, upload=20)]
        ) == ()


def test_channel_classification_is_order_independent() -> None:
    assert classify_channel(("Biuuu",)) == "proxy"
    assert classify_channel(("DUALFLOW-CAMPUS-DIRECT", "DIRECT")) == "campus"
    assert classify_channel(("Biuuu", "DUALFLOW-CAMPUS-POLICY")) == "fallback"
    assert classify_channel(("DUALFLOW-CAMPUS-POLICY", "Biuuu")) == "fallback"
    assert classify_channel(("DIRECT",)) == "other"


def test_retention_export_clear_and_size(tmp_path) -> None:
    database = tmp_path / "ledger.db"
    now = datetime(2026, 8, 27, 4, 0, tzinfo=UTC)
    with TrafficLedger(database, local_timezone=UTC) as ledger:
        old = (now - timedelta(days=400)).timestamp()
        with ledger._connection:  # Seed deterministic old aggregate fixtures.
            ledger._connection.execute(
                """
                INSERT INTO traffic_aggregates VALUES
                    ('minute', ?, 'total', '', 'proxy', 1, 2),
                    ('hour', ?, 'total', '', 'proxy', 3, 4),
                    ('day', ?, 'total', '', 'proxy', 5, 6)
                """,
                (old, old, old),
            )
        ledger.prune(now=now)
        assert ledger.query_trend("minute") == ()
        assert ledger.query_trend("hour") == ()
        assert ledger.query_trend("day")[0].total_bytes == 11

        destination = ledger.export_csv(tmp_path / "daily.csv", dataset="day")
        with destination.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        assert rows[0][:4] == ["bucket_epoch", "entity_type", "entity_value", "channel"]
        assert len(rows) == 2
        assert ledger.database_size_bytes() > 0

        ledger.clear()
        assert ledger.query_trend("day") == ()
