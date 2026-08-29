from __future__ import annotations

import json
import shutil
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .alerts import HighUsageAlertEngine
from .config import (
    MISSING_FILE_HASH,
    atomic_write_text,
    load_config,
    save_config_atomic,
    sha256_path,
)
from .constants import CAMPUS_DIRECT, CAMPUS_POLICY, INTERNAL_PRODUCT_ID, PRODUCT_NAME, PROXY_POLICY
from .fallback import FallbackError, FallbackManager
from .ledger import TrafficLedger
from .migration import LegacyMigrator
from .mihomo import MihomoAdapter, MihomoError
from .policy import PolicyCompiler
from .presets import default_enabled_preset_ids
from .types import (
    ApplyResult,
    ChangePlan,
    DualFlowConfig,
    FallbackLease,
    FallbackLimit,
    FallbackResult,
    StatusSnapshot,
    TrafficCandidate,
)
from .windows import WindowsAdapter


@dataclass(frozen=True, slots=True)
class ControllerPaths:
    data_root: Path
    settings: Path
    database: Path
    backup_root: Path
    managed_override: Path
    override_registry: Path


@dataclass(frozen=True, slots=True)
class PollResult:
    observed_at: datetime
    connection_count: int
    delta_count: int
    campus_up: bool
    candidates: tuple[TrafficCandidate, ...]
    fallback_result: FallbackResult | None


class DualFlowController:
    """Deep module coordinating policy, runtime leases, and traffic evidence."""

    def __init__(
        self,
        *,
        config: DualFlowConfig,
        paths: ControllerPaths,
        windows: WindowsAdapter,
        mihomo: MihomoAdapter,
        policy: PolicyCompiler,
        ledger: TrafficLedger,
        alerts: HighUsageAlertEngine,
        fallback: FallbackManager,
    ) -> None:
        self.config = config
        self.paths = paths
        self.windows = windows
        self.mihomo = mihomo
        self.policy = policy
        self.ledger = ledger
        self.alerts = alerts
        self.fallback = fallback
        self._plans: dict[str, tuple[ChangePlan, DualFlowConfig]] = {}
        self._lock = threading.RLock()

    def inspect(self) -> StatusSnapshot:
        campus = self.windows.find_interface(self.config.campus_interface_guid)
        campus_alias = campus.alias if campus else None
        campus_up = bool(campus and campus.up)
        mode: str | None = None
        tun_enabled: bool | None = None
        available = False
        rules_loaded = False
        fallback_active = self.fallback.active_lease() is not None
        try:
            configs = self.mihomo.get_configs()
            mode = str(configs.get("mode", "")) or None
            tun = configs.get("tun") or {}
            tun_enabled = bool(tun.get("enable"))
            rules = self.mihomo.get_rules()
            rules_loaded = self._rules_loaded(rules)
            available = True
        except (MihomoError, OSError, ValueError, json.JSONDecodeError):
            pass

        pending_reload = self.paths.managed_override.exists() and not rules_loaded
        if not self.paths.managed_override.exists():
            state, message = "unconfigured", "尚未应用 DualFlow 托管覆写。"
        elif not available:
            state, message = "mihomo-unavailable", "无法读取 Biuuu/Mihomo 运行状态。"
        elif mode != "rule" and not tun_enabled:
            state, message = "unsafe-runtime", "请手动切换 Biuuu 到规则模式并启用 TUN。"
        elif mode != "rule":
            state, message = "unsafe-runtime", "请手动切换 Biuuu 到规则模式。"
        elif not tun_enabled:
            state, message = "unsafe-runtime", "请手动启用 Biuuu TUN。"
        elif not rules_loaded:
            state, message = "waiting-reload", "磁盘配置已更新，等待用户在 Biuuu 中手动重载。"
        elif not campus_up:
            state, message = "campus-offline", "校园以太网未连接；白名单保持失败。"
        elif fallback_active:
            state, message = "fallback-active", "白名单正在使用显式手机回退租约。"
        else:
            state, message = "active", "双网白名单规则已加载。"
        return StatusSnapshot(
            state=state,
            message=message,
            campus_alias=campus_alias,
            campus_up=campus_up,
            mihomo_available=available,
            mode=mode,
            tun_enabled=tun_enabled,
            rules_loaded=rules_loaded,
            pending_reload=pending_reload,
            fallback_active=fallback_active,
        )

    @staticmethod
    def _rules_loaded(rules: list[dict[str, Any]]) -> bool:
        has_campus = any(str(item.get("proxy", "")) == CAMPUS_POLICY for item in rules)
        has_match = any(
            str(item.get("type", "")).casefold() == "match" and str(item.get("proxy", "")) == PROXY_POLICY
            for item in rules
        )
        return has_campus and has_match

    def plan(self, config: DualFlowConfig) -> ChangePlan:
        with self._lock:
            plan = self.policy.plan(
                config,
                {
                    "managedOverride": self.paths.managed_override,
                    "overrideRegistry": self.paths.override_registry,
                },
            )
            self._plans[plan.plan_id] = (plan, config)
            return plan

    def apply(self, plan_id: str) -> ApplyResult:
        with self._lock:
            value = self._plans.pop(plan_id, None)
            if value is None:
                return ApplyResult(False, "unknown-plan", "计划不存在或已经失效。")
            plan, config = value
            backup = self._backup_transaction_inputs()
            result = self.policy.apply(plan)
            if not result.success:
                return result
            try:
                self._ensure_override_registration(config)
                save_config_atomic(self.paths.settings, config)
                self.config = config
                if config.autostart:
                    executable, args = self.windows.default_start_command()
                    self.windows.set_autostart(True, executable, args)
                else:
                    executable, args = self.windows.default_start_command()
                    self.windows.set_autostart(False, executable, args)
            except Exception as exc:
                self._restore_backup(backup)
                return ApplyResult(False, "rollback-required", f"保存设置失败，已恢复文件备份：{exc}")
            changed = tuple(dict.fromkeys((*result.changed_paths, str(self.paths.override_registry), str(self.paths.settings))))
            return ApplyResult(
                True,
                "pending-reload" if result.state != "unchanged" else result.state,
                result.message,
                generation_id=result.generation_id,
                changed_paths=changed,
            )

    def _ensure_override_registration(self, config: DualFlowConfig) -> None:
        expected_hash = sha256_path(self.paths.override_registry)
        model: dict[str, Any] = {"items": []}
        if self.paths.override_registry.exists():
            loaded = yaml.safe_load(self.paths.override_registry.read_text(encoding="utf-8-sig"))
            if loaded is not None:
                if not isinstance(loaded, dict) or not isinstance(loaded.get("items", []), list):
                    raise ValueError("Biuuu override registry has an unsupported shape")
                model = loaded
        items = [item for item in model.get("items", []) if not (isinstance(item, dict) and item.get("id") == config.override_id)]
        items.append(
            {
                "id": config.override_id,
                "name": "DualFlow 双网分流",
                "type": "local",
                "ext": "yaml",
                "global": True,
                "updated": int(datetime.now(tz=timezone.utc).timestamp() * 1000),
            }
        )
        model["items"] = items
        text = yaml.safe_dump(model, allow_unicode=True, sort_keys=False, width=4096)
        atomic_write_text(self.paths.override_registry, text, expected_hash=expected_hash)

    def _backup_transaction_inputs(self) -> Path:
        root = self.paths.backup_root / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
        root.mkdir(parents=True, exist_ok=False)
        for source in (self.paths.settings, self.paths.managed_override, self.paths.override_registry):
            if source.exists():
                shutil.copy2(source, root / source.name)
        return root

    def _restore_backup(self, root: Path) -> None:
        by_name = {path.name: path for path in root.iterdir() if path.is_file()}
        for target in (self.paths.settings, self.paths.managed_override, self.paths.override_registry):
            source = by_name.get(target.name)
            if source is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            elif target.exists():
                target.unlink()

    def start_fallback(self, limit: FallbackLimit) -> FallbackLease:
        status = self.inspect()
        if not status.mihomo_available or not status.rules_loaded:
            raise FallbackError("DualFlow rules are not loaded in Mihomo")
        lease = self.fallback.start(limit, campus_up=status.campus_up)
        try:
            self.mihomo.select_proxy(CAMPUS_POLICY, PROXY_POLICY)
        except Exception:
            self.fallback.stop("selection-failed")
            raise
        return lease

    def stop_fallback(self, reason: str = "manual") -> FallbackResult:
        connections = self.mihomo.get_connections()
        active_ids = tuple(item.connection_id for item in connections)
        result = self.fallback.stop(reason, active_connection_ids=active_ids)
        self.mihomo.select_proxy(CAMPUS_POLICY, CAMPUS_DIRECT)
        for connection_id in result.closed_connection_ids:
            try:
                self.mihomo.close_connection(connection_id)
            except MihomoError:
                continue
        return result

    def recover_safe_policy(self) -> None:
        if self.fallback.active_lease() is None:
            try:
                self.mihomo.get_proxy(CAMPUS_POLICY)
                self.mihomo.select_proxy(CAMPUS_POLICY, CAMPUS_DIRECT)
            except MihomoError:
                pass

    def poll(self, *, now: datetime | None = None) -> PollResult:
        observed = now or datetime.now().astimezone()
        connections = self.mihomo.get_connections(observed)
        deltas = self.ledger.ingest(connections)
        candidates = self.alerts.evaluate(deltas, now=observed)
        campus = self.windows.find_interface(self.config.campus_interface_guid)
        fallback_result = self.fallback.tick(
            deltas,
            now=observed,
            campus_up=bool(campus and campus.up),
            active_connection_ids=(item.connection_id for item in connections),
        )
        if fallback_result is not None:
            self.mihomo.select_proxy(CAMPUS_POLICY, CAMPUS_DIRECT)
            for connection_id in fallback_result.closed_connection_ids:
                try:
                    self.mihomo.close_connection(connection_id)
                except MihomoError:
                    pass
        return PollResult(
            observed,
            len(connections),
            len(deltas),
            bool(campus and campus.up),
            candidates,
            fallback_result,
        )

    def review_candidate(self, candidate_id: str, decision: str) -> ApplyResult:
        candidate = next((item for item in self.alerts.list_candidates() if item.candidate_id == candidate_id), None)
        if candidate is None:
            return ApplyResult(False, "missing-candidate", "高耗候选不存在或已经清理。")
        if decision in {"ignore24h", "ignore-permanent"}:
            self.alerts.ignore_candidate(candidate_id, permanent=decision == "ignore-permanent")
            return ApplyResult(True, "reviewed", "候选已忽略。")
        if decision != "add" or candidate.recommended_rule is None:
            self.alerts.mark_reviewed(candidate_id, "dismissed")
            return ApplyResult(True, "reviewed", "候选未加入白名单。")
        config = DualFlowConfig.from_dict(self.config.to_dict())
        try:
            prefix, payload, target = candidate.recommended_rule.split(",", 2)
        except ValueError:
            return ApplyResult(False, "unsupported-candidate", "建议规则结构无效，无法安全加入白名单。")
        if target != CAMPUS_POLICY:
            return ApplyResult(False, "unsupported-candidate", "建议规则目标不是校园策略，已拒绝写入。")
        if prefix == "DOMAIN-SUFFIX":
            config.direct_domains.append(payload)
        elif prefix == "PROCESS-PATH":
            config.direct_executables.append(payload)
        else:
            return ApplyResult(False, "unsupported-candidate", "该候选不能自动生成安全规则。")
        plan = self.plan(config)
        result = self.apply(plan.plan_id)
        if result.success:
            self.alerts.mark_reviewed(candidate_id, "accepted")
        return result

    def restore_candidate(self, candidate_id: str) -> ApplyResult:
        if not self.alerts.restore_candidate(candidate_id):
            return ApplyResult(False, "not-restorable", "该提醒不存在、已加入白名单或不是最新处理记录。")
        return ApplyResult(True, "restored", "已恢复提醒；后续可重新处理该候选。")

    def close(self) -> None:
        if self.fallback.active_lease() is not None:
            try:
                self.stop_fallback("application-exit")
            except (MihomoError, FallbackError):
                pass
        self.alerts.close()
        self.ledger.close()
        self.fallback.close()


def create_default_controller() -> DualFlowController:
    windows = WindowsAdapter()
    data_root = windows.data_root()
    data_root.mkdir(parents=True, exist_ok=True)
    settings = windows.settings_path()
    if settings.exists():
        config = load_config(settings)
    else:
        legacy = LegacyMigrator().inspect()
        config = LegacyMigrator.seed_config(legacy.legacy_settings) if legacy.settings_exists else DualFlowConfig()
        config.enabled_presets = default_enabled_preset_ids(
            biuuu_executable=config.biuuu_executable,
            tool_root=Path(__file__).resolve().parent,
        )
    campus = windows.find_interface(config.campus_interface_guid)
    campus_alias = campus.alias if campus else "以太网 3"
    paths = ControllerPaths(
        data_root=data_root,
        settings=settings,
        database=windows.database_path(),
        backup_root=windows.backup_root(),
        managed_override=config.biuuu_data_root / "override" / f"{config.override_id}.yaml",
        override_registry=config.biuuu_data_root / "override.yaml",
    )
    ledger = TrafficLedger(paths.database)
    alerts = HighUsageAlertEngine(
        paths.database,
        rate_threshold_bps=config.usage_rate_threshold_bps,
        rate_duration_seconds=config.usage_rate_duration_seconds,
        daily_threshold_bytes=config.usage_daily_threshold_bytes,
        daily_bytes_provider=ledger.daily_bytes,
    )
    controller = DualFlowController(
        config=config,
        paths=paths,
        windows=windows,
        mihomo=MihomoAdapter(config.controller_pipe),
        policy=PolicyCompiler(campus_interface_alias=campus_alias, tool_root=Path(__file__).resolve().parent),
        ledger=ledger,
        alerts=alerts,
        fallback=FallbackManager(paths.database),
    )
    controller.recover_safe_policy()
    return controller
