from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from .constants import (
    CAMPUS_DIRECT,
    CAMPUS_POLICY,
    MAX_FALLBACK_MIB,
    MAX_FALLBACK_MINUTES,
    MIB,
    PROXY_POLICY,
)
from .ledger import TrafficDelta
from .types import FallbackLease, FallbackLimit, FallbackResult


class FallbackError(ValueError):
    """A requested temporary fallback cannot be started."""


class FallbackManager:
    """Persist and account an explicit campus-policy-to-mobile lease.

    This class deliberately does not call Mihomo itself.  The controller uses
    :meth:`desired_policy` to select the policy group and closes the connection
    IDs returned by :meth:`stop`/``tick``.  That keeps recovery and tests purely
    deterministic while preserving fail-closed as the default state.

    ``FallbackLimit(kind="time", value=N)`` uses minutes; ``kind="data"`` uses
    MiB, matching the UI presets and the public constants.
    """

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.database, timeout=10.0, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._configure()
        self._create_schema()

    def _configure(self) -> None:
        with self._connection:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA busy_timeout = 10000")
            if self.database != ":memory:":
                self._connection.execute("PRAGMA journal_mode = WAL")
                self._connection.execute("PRAGMA synchronous = NORMAL")

    def _create_schema(self) -> None:
        with self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS fallback_leases (
                    lease_id TEXT PRIMARY KEY,
                    limit_kind TEXT NOT NULL,
                    limit_value INTEGER NOT NULL,
                    started_at REAL NOT NULL,
                    expires_at REAL,
                    byte_limit INTEGER,
                    consumed_bytes INTEGER NOT NULL DEFAULT 0,
                    state TEXT NOT NULL,
                    stopped_at REAL,
                    stop_reason TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS ux_fallback_single_active
                    ON fallback_leases(state) WHERE state = 'active';

                CREATE TABLE IF NOT EXISTS fallback_lease_connections (
                    lease_id TEXT NOT NULL,
                    connection_id TEXT NOT NULL,
                    first_seen_at REAL NOT NULL,
                    PRIMARY KEY(lease_id, connection_id),
                    FOREIGN KEY(lease_id) REFERENCES fallback_leases(lease_id) ON DELETE CASCADE
                );
                """
            )

    def start(
        self,
        limit: FallbackLimit,
        *,
        now: datetime | None = None,
        campus_up: bool = False,
    ) -> FallbackLease:
        """Create a lease; the caller then selects ``Biuuu`` in Mihomo.

        Starting while campus Ethernet is up is rejected: temporary mobile
        fallback exists only to bridge a campus-link outage, never as an
        automatic alternative to a working campus path.
        """

        if campus_up:
            raise FallbackError("campus interface is up; fallback is not needed")
        self._validate_limit(limit)
        current = _aware(now or datetime.now(timezone.utc))
        with self._lock, self._connection:
            existing = self._active_row()
            if existing is not None:
                raise FallbackError("a fallback lease is already active")
            lease_id = uuid.uuid4().hex
            if limit.kind == "time":
                expires_at = current + timedelta(minutes=limit.value)
                byte_limit = None
            else:
                expires_at = None
                byte_limit = int(limit.value) * MIB
            self._connection.execute(
                """
                INSERT INTO fallback_leases (
                    lease_id, limit_kind, limit_value, started_at, expires_at,
                    byte_limit, consumed_bytes, state
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 'active')
                """,
                (
                    lease_id,
                    limit.kind,
                    int(limit.value),
                    current.timestamp(),
                    expires_at.timestamp() if expires_at else None,
                    byte_limit,
                ),
            )
        return FallbackLease(
            lease_id=lease_id,
            limit=limit,
            started_at=current,
            expires_at=expires_at,
            byte_limit=byte_limit,
            consumed_bytes=0,
        )

    def start_time(
        self,
        minutes: int,
        *,
        now: datetime | None = None,
        campus_up: bool = False,
    ) -> FallbackLease:
        return self.start(FallbackLimit("time", int(minutes)), now=now, campus_up=campus_up)

    def start_data(
        self,
        mebibytes: int,
        *,
        now: datetime | None = None,
        campus_up: bool = False,
    ) -> FallbackLease:
        return self.start(FallbackLimit("data", int(mebibytes)), now=now, campus_up=campus_up)

    def active_lease(self) -> FallbackLease | None:
        with self._lock:
            row = self._active_row()
        return _lease_from_row(row) if row is not None else None

    def desired_policy(self) -> str:
        """Return the Mihomo policy selection required by persisted state."""

        return PROXY_POLICY if self.active_lease() is not None else CAMPUS_DIRECT

    def tick(
        self,
        deltas: Iterable[TrafficDelta] = (),
        *,
        now: datetime | None = None,
        campus_up: bool = False,
        active_connection_ids: Iterable[str] | None = None,
    ) -> FallbackResult | None:
        """Account a frame and stop on restore, wall-clock expiry, or quota.

        Only connections whose chain contains both ``DUALFLOW-CAMPUS-POLICY``
        and ``Biuuu`` consume the data quota.  Ordinary Codex/proxy traffic is
        therefore never charged to a fallback lease.
        """

        current = _aware(now or datetime.now(timezone.utc))
        values = tuple(deltas)
        with self._lock, self._connection:
            row = self._active_row()
            if row is None:
                return None
            lease_id = str(row["lease_id"])

            consumed_delta = 0
            for delta in values:
                if not _is_fallback_delta(delta):
                    continue
                consumed_delta += max(0, delta.total_bytes)
                self._connection.execute(
                    """
                    INSERT OR IGNORE INTO fallback_lease_connections (
                        lease_id, connection_id, first_seen_at
                    ) VALUES (?, ?, ?)
                    """,
                    (lease_id, delta.connection_id, current.timestamp()),
                )
            if consumed_delta:
                self._connection.execute(
                    """
                    UPDATE fallback_leases
                       SET consumed_bytes = consumed_bytes + ?
                     WHERE lease_id = ? AND state = 'active'
                    """,
                    (consumed_delta, lease_id),
                )
                row = self._active_row()
                assert row is not None

            if campus_up:
                reason = "campus-restored"
            elif row["expires_at"] is not None and current.timestamp() >= float(row["expires_at"]):
                reason = "time-limit"
            elif row["byte_limit"] is not None and int(row["consumed_bytes"]) >= int(row["byte_limit"]):
                reason = "data-limit"
            else:
                return None
        # ``stop`` owns its own short transaction and supplies the connection
        # IDs the controller must close after selecting campus DIRECT.
        return self.stop(reason, now=current, active_connection_ids=active_connection_ids)

    # A name that reads naturally from controller startup/recovery code.
    recover = tick

    def stop(
        self,
        reason: str,
        *,
        now: datetime | None = None,
        active_connection_ids: Iterable[str] | None = None,
    ) -> FallbackResult:
        current = _aware(now or datetime.now(timezone.utc))
        with self._lock, self._connection:
            row = self._active_row()
            if row is None:
                return FallbackResult(success=True, reason="not-active", closed_connection_ids=())
            lease_id = str(row["lease_id"])
            rows = self._connection.execute(
                """
                SELECT connection_id FROM fallback_lease_connections
                 WHERE lease_id = ? ORDER BY connection_id
                """,
                (lease_id,),
            ).fetchall()
            connection_ids = {str(item["connection_id"]) for item in rows}
            if active_connection_ids is not None:
                connection_ids.intersection_update(str(item) for item in active_connection_ids)
            self._connection.execute(
                """
                UPDATE fallback_leases
                   SET state = 'stopped', stopped_at = ?, stop_reason = ?
                 WHERE lease_id = ? AND state = 'active'
                """,
                (current.timestamp(), str(reason), lease_id),
            )
        return FallbackResult(
            success=True,
            reason=str(reason),
            closed_connection_ids=tuple(sorted(connection_ids)),
        )

    def stop_for_exit(
        self,
        *,
        now: datetime | None = None,
        active_connection_ids: Iterable[str] | None = None,
    ) -> FallbackResult:
        return self.stop("application-exit", now=now, active_connection_ids=active_connection_ids)

    def seconds_until_expiry(self, *, now: datetime | None = None) -> float | None:
        lease = self.active_lease()
        if lease is None or lease.expires_at is None:
            return None
        current = _aware(now or datetime.now(timezone.utc))
        return max(0.0, (lease.expires_at - current).total_seconds())

    def lease_connection_ids(self, lease_id: str | None = None) -> tuple[str, ...]:
        with self._lock:
            if lease_id is None:
                row = self._active_row()
                if row is None:
                    return ()
                lease_id = str(row["lease_id"])
            rows = self._connection.execute(
                """
                SELECT connection_id FROM fallback_lease_connections
                 WHERE lease_id = ? ORDER BY connection_id
                """,
                (lease_id,),
            ).fetchall()
        return tuple(str(row["connection_id"]) for row in rows)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "FallbackManager":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _active_row(self) -> sqlite3.Row | None:
        return self._connection.execute(
            """
            SELECT lease_id, limit_kind, limit_value, started_at, expires_at,
                   byte_limit, consumed_bytes
              FROM fallback_leases WHERE state = 'active' LIMIT 1
            """
        ).fetchone()

    @staticmethod
    def _validate_limit(limit: FallbackLimit) -> None:
        if limit.kind == "time":
            if not 1 <= int(limit.value) <= MAX_FALLBACK_MINUTES:
                raise FallbackError(f"time fallback must be 1-{MAX_FALLBACK_MINUTES} minutes")
            return
        if limit.kind == "data":
            if not 1 <= int(limit.value) <= MAX_FALLBACK_MIB:
                raise FallbackError(f"data fallback must be 1-{MAX_FALLBACK_MIB} MiB")
            return
        raise FallbackError(f"unsupported fallback kind: {limit.kind}")


def _lease_from_row(row: sqlite3.Row) -> FallbackLease:
    return FallbackLease(
        lease_id=str(row["lease_id"]),
        limit=FallbackLimit(row["limit_kind"], int(row["limit_value"])),
        started_at=datetime.fromtimestamp(float(row["started_at"]), timezone.utc),
        expires_at=(
            datetime.fromtimestamp(float(row["expires_at"]), timezone.utc)
            if row["expires_at"] is not None
            else None
        ),
        byte_limit=int(row["byte_limit"]) if row["byte_limit"] is not None else None,
        consumed_bytes=int(row["consumed_bytes"]),
    )


def _is_fallback_delta(delta: TrafficDelta) -> bool:
    chains = {str(item).casefold() for item in delta.chains}
    return (
        delta.channel == "fallback"
        and CAMPUS_POLICY.casefold() in chains
        and PROXY_POLICY.casefold() in chains
    )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
