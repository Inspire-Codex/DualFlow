from __future__ import annotations

import hashlib
import ipaddress
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path, PureWindowsPath
from typing import Callable, Iterable, Literal, Protocol

from .constants import (
    CAMPUS_POLICY,
    DEFAULT_DAILY_THRESHOLD,
    DEFAULT_RATE_DURATION_SECONDS,
    DEFAULT_RATE_THRESHOLD,
)
from .ledger import TrafficDelta
from .types import TrafficCandidate


EntityType = Literal["process", "domain", "ip"]


class DailyBytesProvider(Protocol):
    def __call__(
        self,
        entity_type: EntityType,
        entity_value: str,
        *,
        on_date: date,
        channel: str,
    ) -> int: ...


@dataclass(slots=True)
class _RateState:
    sustained_seconds: float = 0.0
    last_observed_at: float = 0.0


@dataclass(slots=True)
class _EntityFrame:
    entity_type: EntityType
    entity_value: str
    process_path: str
    host: str
    total_bytes: int = 0
    elapsed_seconds: float = 0.0


@dataclass(frozen=True, slots=True)
class AlertIgnore:
    entity_type: EntityType
    entity_value: str
    ignored_at: datetime
    ignored_until: datetime | None
    permanent: bool


@dataclass(frozen=True, slots=True)
class AlertHistoryItem:
    candidate: TrafficCandidate
    status: str
    ignored_at: datetime | None
    ignored_until: datetime | None
    permanent: bool
    ignore_active: bool
    can_restore: bool


_BROWSER_EXECUTABLES = {
    "arc.exe",
    "brave.exe",
    "chrome.exe",
    "firefox.exe",
    "iexplore.exe",
    "msedge.exe",
    "opera.exe",
    "opera_gx.exe",
    "vivaldi.exe",
}


class HighUsageAlertEngine:
    """Detect sustained or daily high usage on the normal proxy path only.

    The engine consumes :class:`~dualflow.ledger.TrafficDelta` values after the
    ledger has ingested a frame.  Campus DIRECT traffic and explicit temporary
    fallback traffic are excluded, so an alert never recommends an already
    allowlisted route.
    """

    def __init__(
        self,
        database: str | Path,
        *,
        rate_threshold_bps: int = DEFAULT_RATE_THRESHOLD,
        rate_duration_seconds: int = DEFAULT_RATE_DURATION_SECONDS,
        daily_threshold_bytes: int = DEFAULT_DAILY_THRESHOLD,
        daily_bytes_provider: DailyBytesProvider | Callable[..., int] | None = None,
        local_timezone: tzinfo | None = None,
    ) -> None:
        if rate_threshold_bps <= 0:
            raise ValueError("rate_threshold_bps must be positive")
        if rate_duration_seconds <= 0:
            raise ValueError("rate_duration_seconds must be positive")
        if daily_threshold_bytes <= 0:
            raise ValueError("daily_threshold_bytes must be positive")
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self.rate_threshold_bps = int(rate_threshold_bps)
        self.rate_duration_seconds = int(rate_duration_seconds)
        self.daily_threshold_bytes = int(daily_threshold_bytes)
        self.daily_bytes_provider = daily_bytes_provider
        self.local_timezone = local_timezone or datetime.now().astimezone().tzinfo or timezone.utc
        self._connection = sqlite3.connect(self.database, timeout=10.0, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._rate_states: dict[tuple[EntityType, str], _RateState] = {}
        self._runtime_daily: dict[tuple[date, EntityType, str], int] = defaultdict(int)
        self._configure()
        self._create_schema()

    def _configure(self) -> None:
        with self._connection:
            self._connection.execute("PRAGMA busy_timeout = 10000")
            if self.database != ":memory:":
                self._connection.execute("PRAGMA journal_mode = WAL")
                self._connection.execute("PRAGMA synchronous = NORMAL")

    def _create_schema(self) -> None:
        with self._connection:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS high_usage_alerts (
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
                    updated_at REAL,
                    status TEXT NOT NULL DEFAULT 'new',
                    UNIQUE(alert_day, entity_type, entity_value)
                );
                CREATE INDEX IF NOT EXISTS ix_high_usage_alerts_created
                    ON high_usage_alerts(created_at DESC);

                CREATE TABLE IF NOT EXISTS high_usage_ignores (
                    entity_type TEXT NOT NULL,
                    entity_value TEXT NOT NULL,
                    ignored_at REAL NOT NULL,
                    ignored_until REAL,
                    permanent INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(entity_type, entity_value)
                );
                """
            )
            columns = {
                str(row["name"])
                for row in self._connection.execute("PRAGMA table_info(high_usage_alerts)")
            }
            if "updated_at" not in columns:
                self._connection.execute("ALTER TABLE high_usage_alerts ADD COLUMN updated_at REAL")
            self._connection.execute(
                "UPDATE high_usage_alerts SET updated_at = created_at WHERE updated_at IS NULL"
            )

    def evaluate(
        self,
        deltas: Iterable[TrafficDelta],
        *,
        now: datetime | None = None,
    ) -> tuple[TrafficCandidate, ...]:
        """Evaluate one polling frame and persist newly emitted candidates."""

        values = tuple(deltas)
        current = _aware(now or (max((item.observed_at for item in values), default=datetime.now(timezone.utc))))
        current_epoch = current.timestamp()
        current_day = current.astimezone(self.local_timezone).date()
        frames: dict[tuple[EntityType, str], _EntityFrame] = {}

        for delta in values:
            # ``proxy`` specifically excludes campus DIRECT and campus-policy
            # fallback, even though both may have Biuuu somewhere in the chain.
            if delta.channel != "proxy" or CAMPUS_POLICY.casefold() in {
                item.casefold() for item in delta.chains
            }:
                continue
            entity_type, entity_value = self._entity_for(delta)
            key = (entity_type, entity_value)
            frame = frames.get(key)
            if frame is None:
                frame = _EntityFrame(
                    entity_type=entity_type,
                    entity_value=entity_value,
                    process_path=delta.process_path,
                    host=_normalise_host(delta.host),
                )
                frames[key] = frame
            frame.total_bytes += max(0, delta.total_bytes)
            frame.elapsed_seconds = max(frame.elapsed_seconds, max(0.001, delta.elapsed_seconds))
            if not frame.process_path and delta.process_path:
                frame.process_path = delta.process_path
            if not frame.host and delta.host:
                frame.host = _normalise_host(delta.host)

        active_keys = set(frames)
        # Calling evaluate for every Mihomo frame makes an empty/missing entity a
        # real break in a sustained-rate run.
        for key in tuple(self._rate_states):
            if key not in active_keys:
                del self._rate_states[key]

        emitted: list[TrafficCandidate] = []
        for key, frame in frames.items():
            self._runtime_daily[(current_day, *key)] += frame.total_bytes
            rate_bps = int(frame.total_bytes / frame.elapsed_seconds)
            state = self._rate_states.setdefault(key, _RateState())
            gap = current_epoch - state.last_observed_at if state.last_observed_at else 0.0
            continuous = not state.last_observed_at or gap <= max(5.0, frame.elapsed_seconds * 2.5)
            if rate_bps >= self.rate_threshold_bps:
                state.sustained_seconds = (
                    state.sustained_seconds + frame.elapsed_seconds if continuous else frame.elapsed_seconds
                )
            else:
                state.sustained_seconds = 0.0
            state.last_observed_at = current_epoch

            daily_bytes = self._daily_bytes(frame.entity_type, frame.entity_value, current_day)
            rate_triggered = state.sustained_seconds >= self.rate_duration_seconds
            daily_triggered = daily_bytes >= self.daily_threshold_bytes
            if not rate_triggered and not daily_triggered:
                continue
            if self.is_ignored(frame.entity_type, frame.entity_value, now=current):
                continue
            candidate = self._persist_candidate(frame, rate_bps, daily_bytes, current)
            if candidate is not None:
                emitted.append(candidate)
        return tuple(emitted)

    def _entity_for(self, delta: TrafficDelta) -> tuple[EntityType, str]:
        host = _normalise_host(delta.host)
        executable = _executable_name(delta.process_path or delta.process_name)
        if executable in _BROWSER_EXECUTABLES:
            if host:
                return ("ip", host) if _is_ip(host) else ("domain", host)
            return "ip", (delta.destination_ip or "unknown").strip().casefold()
        process = (delta.process_path or delta.process_name or "").strip()
        if process:
            return "process", process
        if host:
            return ("ip", host) if _is_ip(host) else ("domain", host)
        return "ip", (delta.destination_ip or "unknown").strip().casefold()

    def _daily_bytes(self, entity_type: EntityType, entity_value: str, day: date) -> int:
        if self.daily_bytes_provider is None:
            return self._runtime_daily[(day, entity_type, entity_value)]
        provider = self.daily_bytes_provider
        try:
            return max(
                0,
                int(
                    provider(
                        entity_type,
                        entity_value,
                        on_date=day,
                        channel="proxy",
                    )
                ),
            )
        except TypeError:
            # A deliberately small compatibility seam for a simple test/UI
            # callable accepting positional ``(type, value, day)``.
            return max(0, int(provider(entity_type, entity_value, day)))

    def _persist_candidate(
        self,
        frame: _EntityFrame,
        rate_bps: int,
        daily_bytes: int,
        created_at: datetime,
    ) -> TrafficCandidate | None:
        alert_day = created_at.astimezone(self.local_timezone).date().isoformat()
        candidate_id = _candidate_id(alert_day, frame.entity_type, frame.entity_value)
        recommended = _recommended_rule(frame.entity_type, frame.entity_value)
        with self._lock, self._connection:
            cursor = self._connection.execute(
                """
                INSERT OR IGNORE INTO high_usage_alerts (
                    candidate_id, alert_day, entity_type, entity_value, process_path,
                    host, rate_bps, daily_bytes, recommended_rule, created_at,
                    updated_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')
                """,
                (
                    candidate_id,
                    alert_day,
                    frame.entity_type,
                    frame.entity_value,
                    frame.process_path,
                    frame.host,
                    max(0, int(rate_bps)),
                    max(0, int(daily_bytes)),
                    recommended,
                    created_at.timestamp(),
                    created_at.timestamp(),
                ),
            )
            if cursor.rowcount == 0:
                self._connection.execute(
                    """
                    UPDATE high_usage_alerts
                       SET process_path = CASE
                               WHEN ? != '' THEN ? ELSE process_path END,
                           host = CASE WHEN ? != '' THEN ? ELSE host END,
                           rate_bps = ?,
                           daily_bytes = MAX(daily_bytes, ?),
                           recommended_rule = COALESCE(?, recommended_rule),
                           updated_at = ?
                     WHERE candidate_id = ? AND status = 'new'
                    """,
                    (
                        frame.process_path,
                        frame.process_path,
                        frame.host,
                        frame.host,
                        max(0, int(rate_bps)),
                        max(0, int(daily_bytes)),
                        recommended,
                        created_at.timestamp(),
                        candidate_id,
                    ),
                )
        if cursor.rowcount == 0:
            return None
        return TrafficCandidate(
            candidate_id=candidate_id,
            entity_type=frame.entity_type,
            entity_value=frame.entity_value,
            process_path=frame.process_path,
            host=frame.host,
            rate_bps=max(0, int(rate_bps)),
            daily_bytes=max(0, int(daily_bytes)),
            recommended_rule=recommended,
            created_at=created_at,
            updated_at=created_at,
        )

    def ignore(
        self,
        entity_type: EntityType,
        entity_value: str,
        *,
        now: datetime | None = None,
        hours: float | None = 24,
        permanent: bool = False,
    ) -> None:
        if entity_type not in {"process", "domain", "ip"}:
            raise ValueError(f"unsupported entity type: {entity_type}")
        if not permanent and (hours is None or hours <= 0):
            raise ValueError("hours must be positive for a temporary ignore")
        current = _aware(now or datetime.now(timezone.utc))
        ignored_until = None if permanent else (current + timedelta(hours=float(hours))).timestamp()
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO high_usage_ignores (
                    entity_type, entity_value, ignored_at, ignored_until, permanent
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(entity_type, entity_value) DO UPDATE SET
                    ignored_at = excluded.ignored_at,
                    ignored_until = excluded.ignored_until,
                    permanent = excluded.permanent
                """,
                (entity_type, entity_value, current.timestamp(), ignored_until, 1 if permanent else 0),
            )

    def ignore_candidate(
        self,
        candidate_id: str,
        *,
        now: datetime | None = None,
        hours: float | None = 24,
        permanent: bool = False,
    ) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT entity_type, entity_value FROM high_usage_alerts WHERE candidate_id = ?",
                (candidate_id,),
            ).fetchone()
        if row is None:
            return False
        self.ignore(
            row["entity_type"],
            row["entity_value"],
            now=now,
            hours=hours,
            permanent=permanent,
        )
        self.mark_reviewed(candidate_id, "ignored")
        return True

    def is_ignored(
        self,
        entity_type: EntityType,
        entity_value: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        current_epoch = _aware(now or datetime.now(timezone.utc)).timestamp()
        with self._lock, self._connection:
            row = self._connection.execute(
                """
                SELECT permanent, ignored_until FROM high_usage_ignores
                 WHERE entity_type = ? AND entity_value = ?
                """,
                (entity_type, entity_value),
            ).fetchone()
            if row is None:
                return False
            if bool(row["permanent"]):
                return True
            until = row["ignored_until"]
            if until is not None and float(until) > current_epoch:
                return True
        return False

    def mark_reviewed(self, candidate_id: str, status: str) -> bool:
        if status not in {"new", "accepted", "ignored", "dismissed"}:
            raise ValueError(f"unsupported alert status: {status}")
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "UPDATE high_usage_alerts SET status = ? WHERE candidate_id = ?",
                (status, candidate_id),
            )
        return cursor.rowcount > 0

    def list_ignores(
        self,
        *,
        now: datetime | None = None,
        include_expired: bool = False,
    ) -> tuple[AlertIgnore, ...]:
        current_epoch = _aware(now or datetime.now(timezone.utc)).timestamp()
        clauses = "" if include_expired else "WHERE permanent = 1 OR ignored_until > ?"
        parameters: tuple[object, ...] = () if include_expired else (current_epoch,)
        with self._lock:
            rows = self._connection.execute(
                f"""
                SELECT entity_type, entity_value, ignored_at, ignored_until, permanent
                  FROM high_usage_ignores {clauses}
                 ORDER BY permanent DESC, COALESCE(ignored_until, 9e99) DESC, entity_value
                """,
                parameters,
            ).fetchall()
        return tuple(
            AlertIgnore(
                entity_type=row["entity_type"],
                entity_value=str(row["entity_value"]),
                ignored_at=datetime.fromtimestamp(float(row["ignored_at"]), timezone.utc),
                ignored_until=(
                    datetime.fromtimestamp(float(row["ignored_until"]), timezone.utc)
                    if row["ignored_until"] is not None
                    else None
                ),
                permanent=bool(row["permanent"]),
            )
            for row in rows
        )

    def remove_ignore(self, entity_type: EntityType, entity_value: str) -> bool:
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "DELETE FROM high_usage_ignores WHERE entity_type = ? AND entity_value = ?",
                (entity_type, entity_value),
            )
        return cursor.rowcount > 0

    def list_candidates(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> tuple[TrafficCandidate, ...]:
        clauses: list[str] = []
        parameters: list[object] = []
        if status is not None:
            clauses.append("status = ?")
            parameters.append(status)
        parameters.append(max(0, int(limit)))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._connection.execute(
                f"""
                SELECT candidate_id, entity_type, entity_value, process_path, host,
                       rate_bps, daily_bytes, recommended_rule, created_at, updated_at
                  FROM high_usage_alerts {where}
                 ORDER BY created_at DESC LIMIT ?
                """,
                parameters,
            ).fetchall()
        return tuple(_candidate_from_row(row) for row in rows)

    def list_history(
        self,
        *,
        now: datetime | None = None,
        limit: int = 200,
    ) -> tuple[AlertHistoryItem, ...]:
        current_epoch = _aware(now or datetime.now(timezone.utc)).timestamp()
        with self._lock:
            rows = self._connection.execute(
                """
                WITH ranked AS (
                    SELECT alerts.*,
                           ROW_NUMBER() OVER (
                               PARTITION BY entity_type, entity_value
                               ORDER BY created_at DESC, candidate_id DESC
                           ) AS entity_rank
                      FROM high_usage_alerts AS alerts
                )
                SELECT ranked.candidate_id, ranked.entity_type, ranked.entity_value,
                       ranked.process_path, ranked.host, ranked.rate_bps,
                       ranked.daily_bytes, ranked.recommended_rule, ranked.created_at,
                       ranked.updated_at, ranked.status, ranked.entity_rank,
                       ignores.ignored_at, ignores.ignored_until, ignores.permanent
                  FROM ranked
                  LEFT JOIN high_usage_ignores AS ignores
                   ON ignores.entity_type = ranked.entity_type
                   AND ignores.entity_value = ranked.entity_value
                 WHERE ranked.status != 'new'
                 ORDER BY ranked.created_at DESC
                 LIMIT ?
                """,
                (max(0, int(limit)),),
            ).fetchall()

        history: list[AlertHistoryItem] = []
        for row in rows:
            ignored_until = (
                datetime.fromtimestamp(float(row["ignored_until"]), timezone.utc)
                if row["ignored_until"] is not None
                else None
            )
            permanent = bool(row["permanent"]) if row["permanent"] is not None else False
            ignore_active = permanent or (
                row["ignored_until"] is not None and float(row["ignored_until"]) > current_epoch
            )
            status = str(row["status"])
            history.append(
                AlertHistoryItem(
                    candidate=_candidate_from_row(row),
                    status=status,
                    ignored_at=(
                        datetime.fromtimestamp(float(row["ignored_at"]), timezone.utc)
                        if row["ignored_at"] is not None
                        else None
                    ),
                    ignored_until=ignored_until,
                    permanent=permanent,
                    ignore_active=ignore_active,
                    can_restore=(
                        int(row["entity_rank"]) == 1 and status in {"ignored", "dismissed"}
                    ),
                )
            )
        return tuple(history)

    def restore_candidate(self, candidate_id: str, *, now: datetime | None = None) -> bool:
        del now  # Reserved for a stable public seam and deterministic callers.
        with self._lock, self._connection:
            row = self._connection.execute(
                """
                SELECT candidate_id, entity_type, entity_value, status
                  FROM high_usage_alerts
                 WHERE candidate_id = ?
                """,
                (candidate_id,),
            ).fetchone()
            if row is None or str(row["status"]) not in {"ignored", "dismissed"}:
                return False
            latest = self._connection.execute(
                """
                SELECT candidate_id
                  FROM high_usage_alerts
                 WHERE entity_type = ? AND entity_value = ?
                 ORDER BY created_at DESC, candidate_id DESC
                 LIMIT 1
                """,
                (row["entity_type"], row["entity_value"]),
            ).fetchone()
            if latest is None or str(latest["candidate_id"]) != candidate_id:
                return False
            self._connection.execute(
                "DELETE FROM high_usage_ignores WHERE entity_type = ? AND entity_value = ?",
                (row["entity_type"], row["entity_value"]),
            )
            cursor = self._connection.execute(
                "UPDATE high_usage_alerts SET status = 'new' WHERE candidate_id = ?",
                (candidate_id,),
            )
        return cursor.rowcount > 0

    def clear(self, *, include_ignores: bool = True) -> None:
        with self._lock, self._connection:
            self._connection.execute("DELETE FROM high_usage_alerts")
            if include_ignores:
                self._connection.execute("DELETE FROM high_usage_ignores")
        self._rate_states.clear()
        self._runtime_daily.clear()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "HighUsageAlertEngine":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# Short alias for controller code and third-party integrations.
AlertEngine = HighUsageAlertEngine


def _candidate_from_row(row: sqlite3.Row) -> TrafficCandidate:
    updated = row["updated_at"] if "updated_at" in row.keys() else row["created_at"]
    return TrafficCandidate(
        candidate_id=str(row["candidate_id"]),
        entity_type=row["entity_type"],
        entity_value=str(row["entity_value"]),
        process_path=str(row["process_path"]),
        host=str(row["host"]),
        rate_bps=int(row["rate_bps"]),
        daily_bytes=int(row["daily_bytes"]),
        recommended_rule=row["recommended_rule"],
        created_at=datetime.fromtimestamp(float(row["created_at"]), timezone.utc),
        updated_at=datetime.fromtimestamp(float(updated), timezone.utc) if updated is not None else None,
    )


def _candidate_id(alert_day: str, entity_type: EntityType, entity_value: str) -> str:
    material = f"{alert_day}\0{entity_type}\0{entity_value.casefold()}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:24]


def _recommended_rule(entity_type: EntityType, entity_value: str) -> str | None:
    if entity_type == "process":
        return f"PROCESS-PATH,{entity_value},{CAMPUS_POLICY}"
    if entity_type == "domain":
        return f"DOMAIN-SUFFIX,{entity_value},{CAMPUS_POLICY}"
    return None


def _executable_name(value: str) -> str:
    cleaned = (value or "").strip().replace("/", "\\")
    return PureWindowsPath(cleaned).name.casefold()


def _normalise_host(value: str) -> str:
    host = (value or "").strip().rstrip(".").casefold()
    if host.startswith("[") and "]" in host:
        return host[1:host.index("]")]
    if host.count(":") == 1:
        candidate, port = host.rsplit(":", 1)
        if port.isdigit():
            return candidate
    return host


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
