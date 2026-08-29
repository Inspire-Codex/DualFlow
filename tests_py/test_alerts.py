from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from dualflow.alerts import AlertEngine
from dualflow.ledger import TrafficDelta


UTC = timezone.utc


def delta(
    observed_at: datetime,
    *,
    connection_id: str = "c1",
    total: int = 100,
    elapsed: float = 1.0,
    process_name: str = "download.exe",
    process_path: str = r"C:\Apps\download.exe",
    host: str = "downloads.example.com",
    destination_ip: str = "203.0.113.8",
    channel: str = "proxy",
    chains: tuple[str, ...] = ("Biuuu",),
) -> TrafficDelta:
    return TrafficDelta(
        connection_id=connection_id,
        observed_at=observed_at,
        elapsed_seconds=elapsed,
        process_name=process_name,
        process_path=process_path,
        host=host,
        destination_ip=destination_ip,
        chains=chains,
        channel=channel,  # type: ignore[arg-type]
        upload_bytes=0,
        download_bytes=total,
    )


def test_sustained_rate_emits_once_per_day_and_browser_uses_domain(tmp_path) -> None:
    start = datetime(2026, 8, 27, 5, 0, tzinfo=UTC)
    with AlertEngine(
        tmp_path / "alerts.db",
        rate_threshold_bps=100,
        rate_duration_seconds=3,
        daily_threshold_bytes=10_000,
        local_timezone=UTC,
    ) as engine:
        values = dict(process_name="chrome.exe", process_path=r"C:\Chrome\chrome.exe")
        assert engine.evaluate([delta(start, **values)], now=start) == ()
        assert engine.evaluate(
            [delta(start + timedelta(seconds=1), **values)], now=start + timedelta(seconds=1)
        ) == ()
        emitted = engine.evaluate(
            [delta(start + timedelta(seconds=2), **values)], now=start + timedelta(seconds=2)
        )
        assert len(emitted) == 1
        assert emitted[0].entity_type == "domain"
        assert emitted[0].entity_value == "downloads.example.com"
        assert emitted[0].recommended_rule == (
            "DOMAIN-SUFFIX,downloads.example.com,DUALFLOW-CAMPUS-POLICY"
        )
        assert engine.evaluate(
            [delta(start + timedelta(seconds=3), **values)], now=start + timedelta(seconds=3)
        ) == ()


def test_daily_trigger_process_recommendation_and_proxy_only_filter(tmp_path) -> None:
    now = datetime(2026, 8, 27, 6, 0, tzinfo=UTC)
    with AlertEngine(
        tmp_path / "alerts.db",
        rate_threshold_bps=10_000,
        rate_duration_seconds=60,
        daily_threshold_bytes=200,
        local_timezone=UTC,
    ) as engine:
        assert engine.evaluate(
            [
                delta(
                    now,
                    connection_id="campus",
                    total=1_000,
                    channel="campus",
                    chains=("DUALFLOW-CAMPUS-DIRECT", "DUALFLOW-CAMPUS-POLICY"),
                ),
                delta(
                    now,
                    connection_id="fallback",
                    total=1_000,
                    channel="fallback",
                    chains=("Biuuu", "DUALFLOW-CAMPUS-POLICY"),
                ),
            ],
            now=now,
        ) == ()
        emitted = engine.evaluate([delta(now + timedelta(seconds=1), total=200)], now=now + timedelta(seconds=1))
        assert len(emitted) == 1
        assert emitted[0].entity_type == "process"
        assert emitted[0].recommended_rule == (
            r"PROCESS-PATH,C:\Apps\download.exe,DUALFLOW-CAMPUS-POLICY"
        )


def test_ip_candidate_has_no_automatic_rule(tmp_path) -> None:
    now = datetime(2026, 8, 27, 7, 0, tzinfo=UTC)
    with AlertEngine(
        tmp_path / "alerts.db",
        rate_threshold_bps=1,
        rate_duration_seconds=1,
        daily_threshold_bytes=1,
        local_timezone=UTC,
    ) as engine:
        emitted = engine.evaluate(
            [
                delta(
                    now,
                    process_name="chrome.exe",
                    process_path=r"C:\Chrome\chrome.exe",
                    host="203.0.113.9",
                    destination_ip="203.0.113.9",
                    total=10,
                )
            ],
            now=now,
        )
        assert emitted[0].entity_type == "ip"
        assert emitted[0].recommended_rule is None


def test_temporary_and_permanent_ignore_survive_database_reopen(tmp_path) -> None:
    database = tmp_path / "alerts.db"
    now = datetime(2026, 8, 27, 8, 0, tzinfo=UTC)
    engine = AlertEngine(
        database,
        rate_threshold_bps=1,
        rate_duration_seconds=1,
        daily_threshold_bytes=1,
        local_timezone=UTC,
    )
    engine.ignore("process", r"C:\Apps\download.exe", now=now, hours=24)
    assert engine.is_ignored("process", r"C:\Apps\download.exe", now=now + timedelta(hours=23))
    assert not engine.is_ignored("process", r"C:\Apps\download.exe", now=now + timedelta(hours=25))
    engine.ignore("domain", "forever.example", now=now, permanent=True)
    engine.close()

    with AlertEngine(database, local_timezone=UTC) as reopened:
        assert reopened.is_ignored("domain", "forever.example", now=now + timedelta(days=500))
        ignores = reopened.list_ignores(now=now + timedelta(days=500))
        assert [(item.entity_type, item.entity_value, item.permanent) for item in ignores] == [
            ("domain", "forever.example", True)
        ]
        assert reopened.remove_ignore("domain", "forever.example")
        assert reopened.list_ignores(now=now + timedelta(days=500)) == ()


def test_ignored_candidate_remains_in_history_and_can_be_restored(tmp_path) -> None:
    database = tmp_path / "alerts.db"
    now = datetime(2026, 8, 27, 9, 0, tzinfo=UTC)
    with AlertEngine(
        database,
        rate_threshold_bps=1,
        rate_duration_seconds=1,
        daily_threshold_bytes=1,
        local_timezone=UTC,
    ) as engine:
        candidate = engine.evaluate([delta(now, total=10)], now=now)[0]
        assert engine.ignore_candidate(candidate.candidate_id, now=now, permanent=True)

        history = engine.list_history(now=now + timedelta(hours=1))
        assert len(history) == 1
        assert history[0].status == "ignored"
        assert history[0].permanent is True
        assert history[0].ignore_active is True
        assert history[0].can_restore is True

        assert engine.restore_candidate(candidate.candidate_id, now=now + timedelta(hours=1))
        assert not engine.is_ignored("process", r"C:\Apps\download.exe", now=now + timedelta(hours=1))
        assert [item.candidate_id for item in engine.list_candidates(status="new")] == [candidate.candidate_id]
        assert engine.list_history(now=now + timedelta(hours=1)) == ()


def test_expired_temporary_ignore_stays_available_as_history(tmp_path) -> None:
    now = datetime(2026, 8, 27, 10, 0, tzinfo=UTC)
    with AlertEngine(
        tmp_path / "alerts.db",
        rate_threshold_bps=1,
        rate_duration_seconds=1,
        daily_threshold_bytes=1,
        local_timezone=UTC,
    ) as engine:
        candidate = engine.evaluate([delta(now, total=10)], now=now)[0]
        assert engine.ignore_candidate(candidate.candidate_id, now=now, hours=24)

        expired = now + timedelta(hours=25)
        assert not engine.is_ignored("process", r"C:\Apps\download.exe", now=expired)
        history = engine.list_history(now=expired)
        assert len(history) == 1
        assert history[0].ignore_active is False
        assert history[0].can_restore is True
        assert engine.list_ignores(now=expired, include_expired=True)


def test_unhandled_candidate_refreshes_evidence_without_reemitting(tmp_path) -> None:
    now = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)
    with AlertEngine(
        tmp_path / "alerts.db",
        rate_threshold_bps=1,
        rate_duration_seconds=1,
        daily_threshold_bytes=1,
        local_timezone=UTC,
    ) as engine:
        first = engine.evaluate(
            [delta(now, total=10, host="first.example")],
            now=now,
        )[0]

        later = now + timedelta(minutes=5)
        assert engine.evaluate(
            [delta(later, total=50, host="latest.example")],
            now=later,
        ) == ()

        refreshed = engine.list_candidates(status="new")[0]
        assert refreshed.candidate_id == first.candidate_id
        assert refreshed.created_at == first.created_at
        assert refreshed.updated_at == later
        assert refreshed.rate_bps == 50
        assert refreshed.daily_bytes == 60
        assert refreshed.host == "latest.example"

        assert engine.mark_reviewed(first.candidate_id, "dismissed")
        frozen = engine.list_history(now=later)[0].candidate
        engine.evaluate(
            [delta(later + timedelta(minutes=1), total=100, host="ignored.example")],
            now=later + timedelta(minutes=1),
        )
        still_frozen = engine.list_history(now=later + timedelta(minutes=1))[0].candidate
        assert still_frozen.updated_at == frozen.updated_at
        assert still_frozen.daily_bytes == frozen.daily_bytes


def test_existing_alert_database_adds_and_backfills_updated_at(tmp_path) -> None:
    database = tmp_path / "alerts.db"
    created = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)
    connection = sqlite3.connect(database)
    connection.executescript(
        """
        CREATE TABLE high_usage_alerts (
            candidate_id TEXT PRIMARY KEY,
            alert_day TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_value TEXT NOT NULL,
            process_path TEXT NOT NULL,
            host TEXT NOT NULL,
            rate_bps INTEGER NOT NULL,
            daily_bytes INTEGER NOT NULL,
            recommended_rule TEXT,
            created_at REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'new',
            UNIQUE(alert_day, entity_type, entity_value)
        );
        """
    )
    connection.execute(
        """
        INSERT INTO high_usage_alerts VALUES
        ('legacy', '2026-08-28', 'domain', 'legacy.example', '', 'legacy.example',
         10, 20, 'DOMAIN-SUFFIX,legacy.example,DUALFLOW-CAMPUS-POLICY', ?, 'new')
        """,
        (created.timestamp(),),
    )
    connection.commit()
    connection.close()

    with AlertEngine(database, local_timezone=UTC) as engine:
        columns = {row["name"] for row in engine._connection.execute("PRAGMA table_info(high_usage_alerts)")}
        candidate = engine.list_candidates(status="new")[0]

        assert "updated_at" in columns
        assert candidate.updated_at == created
