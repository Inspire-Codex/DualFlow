from __future__ import annotations

import csv
import ipaddress
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Iterable, Literal, Sequence

from .constants import CAMPUS_DIRECT, CAMPUS_POLICY, PROXY_POLICY
from .types import ConnectionSnapshot


TrafficChannel = Literal["campus", "fallback", "proxy", "other"]
Granularity = Literal["minute", "hour", "day"]


@dataclass(frozen=True, slots=True)
class TrafficDelta:
    """The bytes newly observed for one Mihomo connection.

    The first observation of a connection intentionally produces no delta.  A
    consumer can therefore safely aggregate these values without accidentally
    charging Mihomo's lifetime counters to the current DualFlow run.
    """

    connection_id: str
    observed_at: datetime
    elapsed_seconds: float
    process_name: str
    process_path: str
    host: str
    destination_ip: str
    chains: tuple[str, ...]
    channel: TrafficChannel
    upload_bytes: int
    download_bytes: int

    @property
    def total_bytes(self) -> int:
        return self.upload_bytes + self.download_bytes


@dataclass(frozen=True, slots=True)
class TrafficPoint:
    bucket: datetime
    upload_bytes: int
    download_bytes: int

    @property
    def total_bytes(self) -> int:
        return self.upload_bytes + self.download_bytes


@dataclass(frozen=True, slots=True)
class TrafficRanking:
    entity_type: Literal["process", "domain", "ip"]
    entity_value: str
    upload_bytes: int
    download_bytes: int

    @property
    def total_bytes(self) -> int:
        return self.upload_bytes + self.download_bytes


@dataclass(slots=True)
class _Baseline:
    started_at_epoch: float
    observed_at_epoch: float
    upload_bytes: int
    download_bytes: int
    session_key: str


def classify_channel(chains: Sequence[str]) -> TrafficChannel:
    """Classify a Mihomo chain without relying on its display order."""

    route = {str(item).casefold() for item in chains}
    campus_policy = CAMPUS_POLICY.casefold() in route
    proxy = PROXY_POLICY.casefold() in route
    direct = CAMPUS_DIRECT.casefold() in route
    if campus_policy and proxy:
        return "fallback"
    if direct or campus_policy:
        return "campus"
    if proxy:
        return "proxy"
    return "other"


class TrafficLedger:
    """SQLite-backed traffic accounting fed by Mihomo connection snapshots.

    Session summaries are retained for seven days, minute aggregates for 30
    days, hour aggregates for one year, and day aggregates indefinitely.
    """

    SESSION_RETENTION = timedelta(days=7)
    MINUTE_RETENTION = timedelta(days=30)
    HOUR_RETENTION = timedelta(days=365)

    def __init__(self, database: str | Path, *, local_timezone: tzinfo | None = None) -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self.local_timezone = local_timezone or datetime.now().astimezone().tzinfo or timezone.utc
        self._connection = sqlite3.connect(
            self.database,
            timeout=10.0,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._previous: dict[str, _Baseline] = {}
        self._ingest_count = 0
        self._last_prune_epoch = 0.0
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
                CREATE TABLE IF NOT EXISTS traffic_sessions (
                    session_key TEXT PRIMARY KEY,
                    connection_id TEXT NOT NULL,
                    started_at REAL NOT NULL,
                    first_seen_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL,
                    ended_at REAL,
                    process_name TEXT NOT NULL,
                    process_path TEXT NOT NULL,
                    host TEXT NOT NULL,
                    destination_ip TEXT NOT NULL,
                    destination_port INTEGER NOT NULL,
                    network TEXT NOT NULL,
                    rule TEXT NOT NULL,
                    rule_payload TEXT NOT NULL,
                    chains_json TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    upload_bytes INTEGER NOT NULL DEFAULT 0,
                    download_bytes INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS ix_traffic_sessions_last_seen
                    ON traffic_sessions(last_seen_at);

                CREATE TABLE IF NOT EXISTS traffic_aggregates (
                    granularity TEXT NOT NULL,
                    bucket_epoch REAL NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_value TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    upload_bytes INTEGER NOT NULL DEFAULT 0,
                    download_bytes INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (granularity, bucket_epoch, entity_type, entity_value, channel)
                );
                CREATE INDEX IF NOT EXISTS ix_traffic_aggregates_lookup
                    ON traffic_aggregates(granularity, entity_type, bucket_epoch, channel);
                """
            )

    def ingest(
        self,
        snapshots: Iterable[ConnectionSnapshot],
        *,
        observed_at: datetime | None = None,
    ) -> tuple[TrafficDelta, ...]:
        """Ingest one complete `/connections` frame and return byte deltas.

        Missing connection IDs are considered closed.  Counter rollback or a
        changed ``started_at`` denotes ID reuse and starts a fresh baseline.
        """

        frame = tuple(snapshots)
        if observed_at is not None:
            frame_epoch = _to_epoch(observed_at)
        elif frame:
            frame_epoch = max(_to_epoch(item.observed_at) for item in frame)
        else:
            frame_epoch = _to_epoch(datetime.now(timezone.utc))
        seen: set[str] = set()
        deltas: list[TrafficDelta] = []

        with self._lock, self._connection:
            for snapshot in frame:
                seen.add(snapshot.connection_id)
                observed_epoch = _to_epoch(snapshot.observed_at)
                started_epoch = _to_epoch(snapshot.started_at)
                previous = self._previous.get(snapshot.connection_id)
                reused = (
                    previous is not None
                    and (
                        previous.started_at_epoch != started_epoch
                        or snapshot.upload_bytes < previous.upload_bytes
                        or snapshot.download_bytes < previous.download_bytes
                    )
                )
                if reused and previous is not None:
                    self._end_session(previous.session_key, observed_epoch)
                    previous = None

                if previous is None:
                    session_key = self._session_key(snapshot.connection_id, started_epoch, observed_epoch)
                    self._insert_session(session_key, snapshot, observed_epoch, started_epoch)
                    self._previous[snapshot.connection_id] = _Baseline(
                        started_at_epoch=started_epoch,
                        observed_at_epoch=observed_epoch,
                        upload_bytes=max(0, int(snapshot.upload_bytes)),
                        download_bytes=max(0, int(snapshot.download_bytes)),
                        session_key=session_key,
                    )
                    continue

                elapsed = max(0.001, observed_epoch - previous.observed_at_epoch)
                upload_delta = max(0, int(snapshot.upload_bytes) - previous.upload_bytes)
                download_delta = max(0, int(snapshot.download_bytes) - previous.download_bytes)
                channel = classify_channel(snapshot.chains)
                delta = TrafficDelta(
                    connection_id=snapshot.connection_id,
                    observed_at=_aware(snapshot.observed_at),
                    elapsed_seconds=elapsed,
                    process_name=snapshot.process_name,
                    process_path=snapshot.process_path,
                    host=snapshot.host,
                    destination_ip=snapshot.destination_ip,
                    chains=tuple(snapshot.chains),
                    channel=channel,
                    upload_bytes=upload_delta,
                    download_bytes=download_delta,
                )
                if delta.total_bytes:
                    deltas.append(delta)
                    self._add_aggregates(snapshot, delta, observed_epoch)
                self._update_session(previous.session_key, snapshot, observed_epoch, upload_delta, download_delta)
                self._previous[snapshot.connection_id] = _Baseline(
                    started_at_epoch=started_epoch,
                    observed_at_epoch=observed_epoch,
                    upload_bytes=max(0, int(snapshot.upload_bytes)),
                    download_bytes=max(0, int(snapshot.download_bytes)),
                    session_key=previous.session_key,
                )

            for connection_id in tuple(self._previous):
                if connection_id not in seen:
                    self._end_session(self._previous[connection_id].session_key, frame_epoch)
                    del self._previous[connection_id]

            self._ingest_count += 1
            if frame_epoch - self._last_prune_epoch >= 3600:
                self._prune_locked(frame_epoch)
            if self.database != ":memory:" and self._ingest_count % 300 == 0:
                self._connection.execute("PRAGMA wal_checkpoint(PASSIVE)")
        return tuple(deltas)

    def _insert_session(
        self,
        session_key: str,
        snapshot: ConnectionSnapshot,
        observed_epoch: float,
        started_epoch: float,
    ) -> None:
        self._connection.execute(
            """
            INSERT OR REPLACE INTO traffic_sessions (
                session_key, connection_id, started_at, first_seen_at, last_seen_at, ended_at,
                process_name, process_path, host, destination_ip, destination_port, network,
                rule, rule_payload, chains_json, channel, upload_bytes, download_bytes
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0)
            """,
            (
                session_key,
                snapshot.connection_id,
                started_epoch,
                observed_epoch,
                observed_epoch,
                snapshot.process_name or "",
                snapshot.process_path or "",
                snapshot.host or "",
                snapshot.destination_ip or "",
                max(0, int(snapshot.destination_port)),
                snapshot.network or "",
                snapshot.rule or "",
                snapshot.rule_payload or "",
                json.dumps(tuple(snapshot.chains), ensure_ascii=False),
                classify_channel(snapshot.chains),
            ),
        )

    def _update_session(
        self,
        session_key: str,
        snapshot: ConnectionSnapshot,
        observed_epoch: float,
        upload_delta: int,
        download_delta: int,
    ) -> None:
        self._connection.execute(
            """
            UPDATE traffic_sessions
               SET last_seen_at = ?, process_name = ?, process_path = ?, host = ?,
                   destination_ip = ?, destination_port = ?, network = ?, rule = ?,
                   rule_payload = ?, chains_json = ?, channel = ?,
                   upload_bytes = upload_bytes + ?, download_bytes = download_bytes + ?
             WHERE session_key = ?
            """,
            (
                observed_epoch,
                snapshot.process_name or "",
                snapshot.process_path or "",
                snapshot.host or "",
                snapshot.destination_ip or "",
                max(0, int(snapshot.destination_port)),
                snapshot.network or "",
                snapshot.rule or "",
                snapshot.rule_payload or "",
                json.dumps(tuple(snapshot.chains), ensure_ascii=False),
                classify_channel(snapshot.chains),
                upload_delta,
                download_delta,
                session_key,
            ),
        )

    def _end_session(self, session_key: str, ended_at: float) -> None:
        self._connection.execute(
            "UPDATE traffic_sessions SET ended_at = COALESCE(ended_at, ?) WHERE session_key = ?",
            (ended_at, session_key),
        )

    def _add_aggregates(
        self,
        snapshot: ConnectionSnapshot,
        delta: TrafficDelta,
        observed_epoch: float,
    ) -> None:
        entities: list[tuple[str, str]] = [("total", "")]
        process = (snapshot.process_path or snapshot.process_name or "").strip()
        if process:
            entities.append(("process", process))
        host = _normalise_host(snapshot.host)
        if host:
            entities.append(("ip" if _is_ip(host) else "domain", host))
        elif snapshot.destination_ip:
            entities.append(("ip", snapshot.destination_ip.strip()))

        for granularity in ("minute", "hour", "day"):
            bucket = self._bucket_epoch(observed_epoch, granularity)
            for entity_type, entity_value in dict.fromkeys(entities):
                self._connection.execute(
                    """
                    INSERT INTO traffic_aggregates (
                        granularity, bucket_epoch, entity_type, entity_value, channel,
                        upload_bytes, download_bytes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(granularity, bucket_epoch, entity_type, entity_value, channel)
                    DO UPDATE SET
                        upload_bytes = upload_bytes + excluded.upload_bytes,
                        download_bytes = download_bytes + excluded.download_bytes
                    """,
                    (
                        granularity,
                        bucket,
                        entity_type,
                        entity_value,
                        delta.channel,
                        delta.upload_bytes,
                        delta.download_bytes,
                    ),
                )

    def query_trend(
        self,
        granularity: Granularity,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        channel: TrafficChannel | None = None,
    ) -> tuple[TrafficPoint, ...]:
        _validate_granularity(granularity)
        clauses = ["granularity = ?", "entity_type = 'total'"]
        parameters: list[object] = [granularity]
        if since is not None:
            clauses.append("bucket_epoch >= ?")
            parameters.append(_to_epoch(since))
        if until is not None:
            clauses.append("bucket_epoch < ?")
            parameters.append(_to_epoch(until))
        if channel is not None:
            clauses.append("channel = ?")
            parameters.append(channel)
        sql = f"""
            SELECT bucket_epoch, SUM(upload_bytes) AS upload_bytes,
                   SUM(download_bytes) AS download_bytes
              FROM traffic_aggregates
             WHERE {' AND '.join(clauses)}
             GROUP BY bucket_epoch
             ORDER BY bucket_epoch
        """
        with self._lock:
            rows = self._connection.execute(sql, parameters).fetchall()
        return tuple(
            TrafficPoint(
                bucket=datetime.fromtimestamp(float(row["bucket_epoch"]), timezone.utc).astimezone(
                    self.local_timezone
                ),
                upload_bytes=int(row["upload_bytes"] or 0),
                download_bytes=int(row["download_bytes"] or 0),
            )
            for row in rows
        )

    def top_entities(
        self,
        entity_type: Literal["process", "domain", "ip"],
        *,
        granularity: Granularity = "day",
        since: datetime | None = None,
        until: datetime | None = None,
        channel: TrafficChannel | None = None,
        limit: int = 10,
    ) -> tuple[TrafficRanking, ...]:
        if entity_type not in {"process", "domain", "ip"}:
            raise ValueError(f"unsupported entity type: {entity_type}")
        _validate_granularity(granularity)
        if limit < 1:
            return ()
        clauses = ["granularity = ?", "entity_type = ?"]
        parameters: list[object] = [granularity, entity_type]
        if since is not None:
            clauses.append("bucket_epoch >= ?")
            parameters.append(_to_epoch(since))
        if until is not None:
            clauses.append("bucket_epoch < ?")
            parameters.append(_to_epoch(until))
        if channel is not None:
            clauses.append("channel = ?")
            parameters.append(channel)
        parameters.append(int(limit))
        sql = f"""
            SELECT entity_value, SUM(upload_bytes) AS upload_bytes,
                   SUM(download_bytes) AS download_bytes
              FROM traffic_aggregates
             WHERE {' AND '.join(clauses)}
             GROUP BY entity_value
             ORDER BY (SUM(upload_bytes) + SUM(download_bytes)) DESC, entity_value
             LIMIT ?
        """
        with self._lock:
            rows = self._connection.execute(sql, parameters).fetchall()
        return tuple(
            TrafficRanking(
                entity_type=entity_type,
                entity_value=str(row["entity_value"]),
                upload_bytes=int(row["upload_bytes"] or 0),
                download_bytes=int(row["download_bytes"] or 0),
            )
            for row in rows
        )

    def daily_bytes(
        self,
        entity_type: Literal["process", "domain", "ip", "total"],
        entity_value: str = "",
        *,
        on_date: date | None = None,
        channel: TrafficChannel | None = None,
    ) -> int:
        day = on_date or datetime.now(self.local_timezone).date()
        start_local = datetime(day.year, day.month, day.day, tzinfo=self.local_timezone)
        bucket = _to_epoch(start_local)
        clauses = ["granularity = 'day'", "bucket_epoch = ?", "entity_type = ?", "entity_value = ?"]
        parameters: list[object] = [bucket, entity_type, entity_value]
        if channel is not None:
            clauses.append("channel = ?")
            parameters.append(channel)
        with self._lock:
            row = self._connection.execute(
                f"""
                SELECT COALESCE(SUM(upload_bytes + download_bytes), 0) AS total
                  FROM traffic_aggregates WHERE {' AND '.join(clauses)}
                """,
                parameters,
            ).fetchone()
        return int(row["total"] if row else 0)

    def prune(self, *, now: datetime | None = None) -> None:
        epoch = _to_epoch(now or datetime.now(timezone.utc))
        with self._lock, self._connection:
            self._prune_locked(epoch)

    def _prune_locked(self, epoch: float) -> None:
        self._connection.execute(
            "DELETE FROM traffic_sessions WHERE last_seen_at < ?",
            (epoch - self.SESSION_RETENTION.total_seconds(),),
        )
        self._connection.execute(
            "DELETE FROM traffic_aggregates WHERE granularity = 'minute' AND bucket_epoch < ?",
            (epoch - self.MINUTE_RETENTION.total_seconds(),),
        )
        self._connection.execute(
            "DELETE FROM traffic_aggregates WHERE granularity = 'hour' AND bucket_epoch < ?",
            (epoch - self.HOUR_RETENTION.total_seconds(),),
        )
        self._last_prune_epoch = epoch

    def export_csv(
        self,
        destination: str | Path,
        *,
        dataset: Literal["sessions", "minute", "hour", "day"] = "day",
    ) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if dataset == "sessions":
                rows = self._connection.execute(
                    """
                    SELECT connection_id, started_at, first_seen_at, last_seen_at, ended_at,
                           process_name, process_path, host, destination_ip, destination_port,
                           network, rule, rule_payload, chains_json, channel,
                           upload_bytes, download_bytes
                      FROM traffic_sessions ORDER BY first_seen_at
                    """
                ).fetchall()
            else:
                _validate_granularity(dataset)
                rows = self._connection.execute(
                    """
                    SELECT bucket_epoch, entity_type, entity_value, channel,
                           upload_bytes, download_bytes
                      FROM traffic_aggregates
                     WHERE granularity = ?
                     ORDER BY bucket_epoch, entity_type, entity_value, channel
                    """,
                    (dataset,),
                ).fetchall()
        headers = tuple(rows[0].keys()) if rows else (
            ("connection_id", "started_at", "first_seen_at", "last_seen_at", "ended_at",
             "process_name", "process_path", "host", "destination_ip", "destination_port",
             "network", "rule", "rule_payload", "chains_json", "channel",
             "upload_bytes", "download_bytes")
            if dataset == "sessions"
            else ("bucket_epoch", "entity_type", "entity_value", "channel", "upload_bytes", "download_bytes")
        )
        with target.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(headers)
            writer.writerows(tuple(row[key] for key in headers) for row in rows)
        return target

    def clear(self) -> None:
        with self._lock, self._connection:
            self._connection.execute("DELETE FROM traffic_sessions")
            self._connection.execute("DELETE FROM traffic_aggregates")
            self._previous.clear()
        if self.database != ":memory:":
            with self._lock:
                self._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def database_size_bytes(self) -> int:
        if self.database == ":memory:":
            with self._lock:
                page_count = int(self._connection.execute("PRAGMA page_count").fetchone()[0])
                page_size = int(self._connection.execute("PRAGMA page_size").fetchone()[0])
            return page_count * page_size
        base = Path(self.database)
        return sum(
            candidate.stat().st_size
            for candidate in (base, Path(f"{base}-wal"), Path(f"{base}-shm"))
            if candidate.exists()
        )

    def checkpoint(self, *, truncate: bool = False) -> None:
        if self.database == ":memory:":
            return
        mode = "TRUNCATE" if truncate else "PASSIVE"
        with self._lock:
            self._connection.execute(f"PRAGMA wal_checkpoint({mode})")

    def close(self) -> None:
        with self._lock:
            if self.database != ":memory:":
                self._connection.execute("PRAGMA wal_checkpoint(PASSIVE)")
            self._connection.close()

    def _bucket_epoch(self, observed_epoch: float, granularity: Granularity) -> float:
        local = datetime.fromtimestamp(observed_epoch, timezone.utc).astimezone(self.local_timezone)
        if granularity == "minute":
            bucket = local.replace(second=0, microsecond=0)
        elif granularity == "hour":
            bucket = local.replace(minute=0, second=0, microsecond=0)
        elif granularity == "day":
            bucket = local.replace(hour=0, minute=0, second=0, microsecond=0)
        else:  # pragma: no cover - guarded by internal callers
            raise ValueError(granularity)
        return _to_epoch(bucket)

    @staticmethod
    def _session_key(connection_id: str, started_epoch: float, observed_epoch: float) -> str:
        # ``observed_epoch`` disambiguates malformed snapshots that reuse both ID
        # and start time after their counters reset.
        return f"{connection_id}:{started_epoch:.6f}:{observed_epoch:.6f}"

    def __enter__(self) -> "TrafficLedger":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _to_epoch(value: datetime) -> float:
    return _aware(value).timestamp()


def _normalise_host(host: str) -> str:
    value = (host or "").strip().rstrip(".").casefold()
    if value.startswith("[") and "]" in value:
        return value[1:value.index("]")]
    # Mihomo normally supplies a host without a port, but handle host:port for
    # imported fixtures without damaging IPv6 literals.
    if value.count(":") == 1:
        name, possible_port = value.rsplit(":", 1)
        if possible_port.isdigit():
            value = name
    return value


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _validate_granularity(value: str) -> None:
    if value not in {"minute", "hour", "day"}:
        raise ValueError(f"unsupported granularity: {value}")
