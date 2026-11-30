"""The scan loop: scan the LAN every ``SCAN_MINUTES``, and keep the file current.

Settings come from the environment:

- ``DISCOVERY_FILE``: where the table is written (default ``/data/lan.json``).
- ``SCAN_MINUTES``: how often to scan, a number above zero (default 5).

A scan that fails is logged by its exception type and the loop carries on; the file keeps what it
had, so a reader sees the last good answer with its age.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from tuya_discovery.scan import Scanner, scan_once

logger = logging.getLogger("tuya_discovery")
DEFAULT_FILE = "/data/lan.json"
DEFAULT_MINUTES = 5.0


def tinytuya_scanner() -> Mapping[str, Mapping[str, Any]]:
    """One scan with TinyTuya's discovery: its broadcast probe, and the announcements it hears."""
    import tinytuya

    return tinytuya.deviceScan(verbose=False, maxretry=6)


def run(
    path: Path,
    interval_seconds: float,
    scanner: Scanner,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    cycles: int | None = None,
) -> None:
    """Scan, then wait, until ``cycles`` scans have run (forever when None)."""
    done = 0
    while cycles is None or done < cycles:
        try:
            count = scan_once(path, scanner, clock)
            logger.info("scan: %d device(s) answered", count)
        except Exception as error:  # noqa: BLE001 - the loop must survive any failed scan
            logger.warning("scan failed: %s", type(error).__name__)
        done += 1
        if cycles is None or done < cycles:
            sleep(interval_seconds)


def settings(environ: Mapping[str, str]) -> tuple[Path, float]:
    """The file and the interval from the environment, checked."""
    path = Path(environ.get("DISCOVERY_FILE") or DEFAULT_FILE)
    raw = environ.get("SCAN_MINUTES") or str(DEFAULT_MINUTES)
    try:
        minutes = float(raw)
    except ValueError as error:
        raise SystemExit(f"SCAN_MINUTES must be a number, not {raw!r}") from error
    if minutes <= 0:
        raise SystemExit("SCAN_MINUTES must be above zero")
    return path, minutes * 60


def main() -> int:
    """Start the loop with the settings from the environment."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    path, interval = settings(os.environ)
    run(path, interval, tinytuya_scanner)
    return 0


if __name__ == "__main__":
    sys.exit(main())
