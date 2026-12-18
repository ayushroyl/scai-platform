"""Lightweight background scheduler for automatic replenishment monitoring."""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

from app.db.database import SessionLocal
from app.services.replenishment import (
    get_or_create_replenishment_config,
    run_replenishment_monitoring_cycle,
)

logger = logging.getLogger(__name__)


class ReplenishmentMonitorScheduler:
    """Thread-safe, non-overlapping background scheduler for replenishment monitoring."""

    def __init__(self, interval_seconds: int | None = None) -> None:
        default_int = int(os.getenv("SCAI_REPLENISHMENT_INTERVAL_SECONDS", "300"))
        self.interval_seconds = max(1, interval_seconds or default_int)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self.run_count: int = 0
        self.last_run_at: str | None = None
        self.last_error: str | None = None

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
                name="scai-replenishment-monitor",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "Started automatic replenishment monitor (interval=%ss)",
                self.interval_seconds,
            )

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def run_once(self, session_factory=SessionLocal) -> dict[str, Any] | None:
        """Execute a single monitoring tick if auto_monitor_enabled is True."""
        try:
            with session_factory() as db:
                cfg = get_or_create_replenishment_config(db)
                if not cfg.auto_monitor_enabled:
                    return None
                result = run_replenishment_monitoring_cycle(db)
                with self._state_lock:
                    self.run_count += 1
                    self.last_run_at = datetime.now(timezone.utc).isoformat()
                    self.last_error = None
                return result
        except Exception as exc:
            logger.exception("Automatic replenishment monitoring tick failed: %s", exc)
            with self._state_lock:
                self.last_error = str(exc)
            return None

    def _loop(self) -> None:
        while not self._stop_event.wait(self.interval_seconds):
            self.run_once()

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "running": self.is_running,
                "interval_seconds": self.interval_seconds,
                "run_count": self.run_count,
                "last_run_at": self.last_run_at,
                "last_error": self.last_error,
            }


replenishment_scheduler = ReplenishmentMonitorScheduler()
