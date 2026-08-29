from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from dualflow.constants import MIB
from dualflow.fallback import FallbackError, FallbackManager
from dualflow.ledger import TrafficDelta
from dualflow.types import FallbackLimit


UTC = timezone.utc


def delta(
    observed_at: datetime,
    *,
    connection_id: str,
    total: int,
    channel: str = "fallback",
    chains: tuple[str, ...] = ("DUALFLOW-CAMPUS-POLICY", "Biuuu"),
) -> TrafficDelta:
    return TrafficDelta(
        connection_id=connection_id,
        observed_at=observed_at,
        elapsed_seconds=1.0,
        process_name="video.exe",
        process_path=r"C:\Apps\video.exe",
        host="video.example.com",
        destination_ip="203.0.113.1",
        chains=chains,
        channel=channel,  # type: ignore[arg-type]
        upload_bytes=0,
        download_bytes=total,
    )


def test_time_lease_persists_and_expires_by_wall_clock(tmp_path) -> None:
    database = tmp_path / "state.db"
    now = datetime(2026, 8, 27, 9, 0, tzinfo=UTC)
    manager = FallbackManager(database)
    lease = manager.start(FallbackLimit("time", 5), now=now)
    assert manager.desired_policy() == "Biuuu"
    manager.close()

    with FallbackManager(database) as recovered:
        active = recovered.active_lease()
        assert active is not None and active.lease_id == lease.lease_id
        assert recovered.tick(now=now + timedelta(minutes=4, seconds=59)) is None
        result = recovered.tick(now=now + timedelta(minutes=5))
        assert result is not None and result.reason == "time-limit"
        assert recovered.desired_policy() == "DUALFLOW-CAMPUS-DIRECT"


def test_data_quota_counts_only_campus_policy_to_biuuu(tmp_path) -> None:
    now = datetime(2026, 8, 27, 10, 0, tzinfo=UTC)
    with FallbackManager(tmp_path / "state.db") as manager:
        manager.start_data(1, now=now)
        assert manager.tick(
            [
                delta(
                    now,
                    connection_id="codex",
                    total=10 * MIB,
                    channel="proxy",
                    chains=("Biuuu",),
                ),
                delta(now, connection_id="campus-app", total=MIB - 1),
            ],
            now=now,
        ) is None
        active = manager.active_lease()
        assert active is not None and active.consumed_bytes == MIB - 1

        result = manager.tick(
            [delta(now + timedelta(seconds=1), connection_id="campus-app", total=1)],
            now=now + timedelta(seconds=1),
            active_connection_ids={"campus-app", "codex"},
        )
        assert result is not None and result.reason == "data-limit"
        assert result.closed_connection_ids == ("campus-app",)


def test_campus_restore_stops_and_filters_stale_connection_ids(tmp_path) -> None:
    now = datetime(2026, 8, 27, 11, 0, tzinfo=UTC)
    with FallbackManager(tmp_path / "state.db") as manager:
        manager.start_time(15, now=now)
        manager.tick(
            [
                delta(now, connection_id="still-active", total=10),
                delta(now, connection_id="already-closed", total=10),
            ],
            now=now,
        )
        result = manager.tick(
            now=now + timedelta(seconds=1),
            campus_up=True,
            active_connection_ids={"still-active"},
        )
        assert result is not None and result.reason == "campus-restored"
        assert result.closed_connection_ids == ("still-active",)


def test_limits_and_start_guard(tmp_path) -> None:
    with FallbackManager(tmp_path / "state.db") as manager:
        with pytest.raises(FallbackError):
            manager.start_time(0)
        with pytest.raises(FallbackError):
            manager.start_data(2049)
        with pytest.raises(FallbackError):
            manager.start_time(5, campus_up=True)
        manager.start_time(5)
        with pytest.raises(FallbackError):
            manager.start_time(5)

