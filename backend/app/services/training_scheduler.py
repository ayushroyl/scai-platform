"""Configurable idle-time background scheduler for automatic ML candidate retraining."""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, time as dt_time, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.db.database import SessionLocal
from app.models.ml_lifecycle import TrainingJob, utcnow
from app.services.ml_lifecycle import (
    RETRAINABLE_MODELS,
    get_or_create_scheduler_config,
    run_candidate_training,
)

logger = logging.getLogger(__name__)

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover
    psutil = None


def _default_resource_probe() -> tuple[float, float]:
    if psutil is not None:
        return float(psutil.cpu_percent(interval=None)), float(psutil.virtual_memory().percent)
    return 10.0, 30.0


class IdleTrainingScheduler:
    """Thread-safe, DB-coordinated idle-time training scheduler."""

    def __init__(
        self,
        *,
        resource_probe: Callable[[], tuple[float, float]] | None = None,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self._resource_probe = resource_probe or _default_resource_probe
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self._last_api_activity_ts: float = 0.0
        self.run_count: int = 0
        self.last_run_at: str | None = None
        self.last_postponement_reason: str | None = None

    def record_api_activity(self) -> None:
        self._last_api_activity_ts = datetime.now(timezone.utc).timestamp()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._state_lock:
            if self.is_running:
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="scai-idle-ml-trainer",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    @staticmethod
    def _within_window(now_dt: datetime, start_str: str, end_str: str, tz_name: str) -> bool:
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        local_t = now_dt.astimezone(tz).time()
        sh, sm = (int(x) for x in start_str.split(":"))
        eh, em = (int(x) for x in end_str.split(":"))
        start_t = dt_time(sh, sm)
        end_t = dt_time(eh, em)
        if start_t <= end_t:
            return start_t <= local_t <= end_t
        return local_t >= start_t or local_t <= end_t

    def run_once(
        self,
        session_factory=SessionLocal,
        *,
        idle_seconds_override: float | None = None,
        models_to_check: tuple[str, ...] = tuple(sorted(RETRAINABLE_MODELS)),
    ) -> dict[str, Any]:
        with session_factory() as db:
            cfg = get_or_create_scheduler_config(db)
            cfg.last_check_at = utcnow()
            now_dt = self._now_provider()

            def _postpone(reason: str) -> dict[str, Any]:
                cfg.last_postponement_reason = reason
                db.commit()
                with self._state_lock:
                    self.last_postponement_reason = reason
                return {"started": False, "postponed": True, "reason": reason}

            if not cfg.training_enabled:
                return _postpone("Automatic training is disabled in configuration.")

            if not self._within_window(now_dt, cfg.start_time, cfg.end_time, cfg.timezone):
                return _postpone(
                    f"Outside configured training window ({cfg.start_time}-{cfg.end_time} {cfg.timezone})."
                )

            cpu_pct, ram_pct = self._resource_probe()
            if cpu_pct >= cfg.cpu_threshold_pct:
                return _postpone(
                    f"CPU usage {cpu_pct:.1f}% exceeds threshold {cfg.cpu_threshold_pct:.1f}%."
                )
            if ram_pct >= cfg.ram_threshold_pct:
                return _postpone(
                    f"RAM usage {ram_pct:.1f}% exceeds threshold {cfg.ram_threshold_pct:.1f}%."
                )

            idle_elapsed = (
                idle_seconds_override
                if idle_seconds_override is not None
                else (
                    999999.0
                    if self._last_api_activity_ts == 0.0
                    else (now_dt.timestamp() - self._last_api_activity_ts)
                )
            )
            if idle_elapsed < cfg.min_idle_seconds:
                return _postpone(
                    f"Application idle duration {idle_elapsed:.0f}s below minimum {cfg.min_idle_seconds}s."
                )

            running = db.scalars(
                select(TrainingJob).where(TrainingJob.status == "RUNNING")
            ).all()
            if len(running) >= cfg.max_concurrent_jobs:
                return _postpone("Maximum concurrent training jobs already running.")

            cfg.last_postponement_reason = None
            db.commit()

            jobs: list[dict[str, Any]] = []
            for m in models_to_check:
                job = run_candidate_training(
                    db,
                    model_name=m,
                    trigger_type="SCHEDULED",
                )
                jobs.append({"model_name": m, "job_code": job.job_code, "status": job.status})
                # Respect max_concurrent_jobs=1 sequentially
            with self._state_lock:
                self.run_count += 1
                self.last_run_at = utcnow().isoformat()
                self.last_postponement_reason = None
            return {"started": True, "postponed": False, "jobs": jobs}

    def _loop(self) -> None:
        while True:
            interval = int(os.getenv("SCAI_TRAINING_CHECK_INTERVAL_SECONDS", "300"))
            if self._stop_event.wait(max(1, interval)):
                break
            try:
                self.run_once()
            except Exception as exc:
                logger.exception("Idle training scheduler tick failed: %s", exc)

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "running": self.is_running,
                "run_count": self.run_count,
                "last_run_at": self.last_run_at,
                "last_postponement_reason": self.last_postponement_reason,
            }


training_scheduler = IdleTrainingScheduler()
