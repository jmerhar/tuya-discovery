"""The scan loop: scan the LAN every ``SCAN_MINUTES``, and keep the file current.

Settings come from the environment:

- ``DISCOVERY_FILE``: where the table is written (default ``/data/lan.json``).
- ``SCAN_MINUTES``: minutes between scans, from 0.1 to 1440 (default 5).

A scan that fails, or runs longer than ``SCAN_TIMEOUT_SECONDS``, is logged and the loop carries on.
The file keeps what it had, so a reader sees the last good answer with its age. A scan that
overruns keeps running in its thread, and no second scan starts until it has finished, so the loop
never holds more than one.

SIGTERM ends the loop, as SIGINT does. A scan in progress is left to its daemon thread: the file is
only ever replaced whole, and leftovers of an interrupted write are removed at the next start.
"""

from __future__ import annotations

import logging
import math
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from tuya_discovery.scan import Scanner, remove_leftovers, scan_once

logger = logging.getLogger("tuya_discovery")
DEFAULT_FILE = "/data/lan.json"
DEFAULT_MINUTES = 5.0
MIN_MINUTES = 0.1
MAX_MINUTES = 1440.0
#: How long one scan may take before the loop reports it and moves on.
SCAN_TIMEOUT_SECONDS = 180.0


def tinytuya_scanner() -> Mapping[str, Mapping[str, Any]]:
    """One scan with TinyTuya's discovery: its broadcast probe, and the announcements it hears.

    The discovery also connects to each device it hears, to read its version.
    """
    import tinytuya

    return tinytuya.deviceScan(verbose=False, maxretry=6)


class _Scan:
    """Runs scans one at a time, each in a thread that can be waited on for a bounded time."""

    def __init__(
        self, path: Path, scanner: Scanner, clock: Callable[[], float]
    ) -> None:
        self._path = path
        self._scanner = scanner
        self._clock = clock
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        """Start a scan, unless the previous one is still running; False when it was not started."""
        if self._thread is not None and self._thread.is_alive():
            return False
        self._thread = threading.Thread(target=self._scan, name="scan", daemon=True)
        self._thread.start()
        return True

    def wait(self, seconds: float) -> None:
        """Wait for the running scan up to ``seconds``; a scan that is still running is reported."""
        if self._thread is not None:
            self._thread.join(seconds)
            if self._thread.is_alive():
                logger.warning("scan still running after %d s", seconds)

    def _scan(self) -> None:
        try:
            count = scan_once(self._path, self._scanner, self._clock)
            logger.info("scan: %d device(s) answered", count)
        except Exception as error:  # noqa: BLE001 - the loop must survive any failed scan
            logger.warning("scan failed: %s", type(error).__name__)


def run(
    path: Path,
    interval_seconds: float,
    scanner: Scanner,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    cycles: int | None = None,
    timeout_seconds: float = SCAN_TIMEOUT_SECONDS,
) -> None:
    """Scan, then wait, until ``cycles`` scans have run (forever when None)."""
    remove_leftovers(path)
    scan = _Scan(path, scanner, clock)
    done = 0
    while cycles is None or done < cycles:
        if scan.start():
            scan.wait(timeout_seconds)
        else:
            logger.warning("the previous scan is still running; this one is skipped")
        done += 1
        if cycles is None or done < cycles:
            sleep(interval_seconds)


def settings(environ: Mapping[str, str]) -> tuple[Path, float]:
    """The file and the interval in seconds from the environment, checked.

    A value that is not a finite number in range is refused at start, rather than failing later in
    the loop.
    """
    path = Path(environ.get("DISCOVERY_FILE") or DEFAULT_FILE)
    raw = environ.get("SCAN_MINUTES") or str(DEFAULT_MINUTES)
    try:
        minutes = float(raw)
    except ValueError as error:
        raise SystemExit(f"SCAN_MINUTES must be a number, not {raw!r}") from error
    if not math.isfinite(minutes) or not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise SystemExit(
            f"SCAN_MINUTES must be from {MIN_MINUTES:g} to {MAX_MINUTES:g}, not {raw!r}"
        )
    return path, minutes * 60


def _stop(signum: int, _frame: object) -> None:
    """End the process on a stop signal. As PID 1 in a container, a SIGTERM without a handler is
    ignored, and the container is killed when its stop timeout runs out."""
    logger.info("stopping on %s", signal.Signals(signum).name)
    raise SystemExit(0)


def main() -> int:
    """Start the loop with the settings from the environment, until SIGTERM or SIGINT."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    path, interval = settings(os.environ)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    run(path, interval, tinytuya_scanner)
    return 0


if (
    __name__ == "__main__"
):  # pragma: no cover - the entry point, run as a module in the container
    sys.exit(main())
