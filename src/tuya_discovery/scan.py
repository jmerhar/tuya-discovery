"""Where each Tuya device on the LAN answers, and which protocol version it speaks.

A scan collects the devices' announcements and merges them into a JSON file, keyed by device ID:

    {"updated_at": 1796070000.0,
     "devices": {"<device id>": {"ip": "192.0.2.5", "version": "3.5",
                                 "product_key": "<key>", "seen_at": 1796070000.0}}}

``seen_at`` is the time the scan that heard the device finished, and ``updated_at`` the time of the
last scan that wrote the file. A device a scan does not hear keeps its last entry, so a reader
judges its age from ``seen_at``.

Every entry is rebuilt from its own four fields on each write, so a field from an earlier file, or
from a device's announcement, does not persist. The file is replaced as a whole, so a reader never
sees a partial one. Only one process may write it: it is read, merged and replaced, and two writers
would lose each other's entries.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

logger = logging.getLogger("tuya_discovery")

#: What a scan returns: each responding device's announcement, keyed by its address.
Scanner = Callable[[], Mapping[str, Mapping[str, Any]]]
#: Prefix of the temporary files a write creates, so a crash's leftovers can be found.
TEMP_PREFIX = ".lan.json."
#: The suffix a damaged table is kept under, beside the table.
DAMAGED_SUFFIX = ".damaged"


def _empty() -> dict[str, Any]:
    return {"updated_at": 0.0, "devices": {}}


def _entry(value: Mapping[str, Any]) -> dict[str, Any]:
    """An entry with only its own fields; a missing field is empty, and an unreadable time is zero."""
    try:
        seen_at = float(value.get("seen_at") or 0.0)
    except (TypeError, ValueError):
        seen_at = 0.0
    return {
        "ip": str(value.get("ip") or ""),
        "version": str(value.get("version") or ""),
        "product_key": str(value.get("product_key") or ""),
        "seen_at": seen_at,
    }


def read_table(path: Path) -> dict[str, Any]:
    """The table in the file, with each entry reduced to its own fields.

    A missing file is an empty table. A file that is not a table is moved aside, so the next write
    starts empty and the damaged copy is kept for a person to read. A file that cannot be read at
    all is an error: writing over it would lose whatever it holds.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty()
    try:
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("devices"), dict):
            raise TypeError("not a table")
    except (ValueError, TypeError):
        aside = path.with_name(path.name + DAMAGED_SUFFIX)
        os.replace(path, aside)
        logger.warning("the table was not readable and is kept as %s", aside.name)
        return _empty()
    try:
        updated_at = float(data.get("updated_at") or 0.0)
    except (TypeError, ValueError):
        updated_at = 0.0
    devices = {
        str(k): _entry(v) for k, v in data["devices"].items() if isinstance(v, dict)
    }
    return {"updated_at": updated_at, "devices": devices}


def merge(
    table: Mapping[str, Any], found: Mapping[str, Any], now: float
) -> dict[str, Any]:
    """The table with every usable announcement in ``found`` recorded at ``now``.

    An announcement is ignored unless it is an object with a non-empty string device ID. The
    address is the key it was found at, and each field is read from the announcement, nothing else.
    """
    devices = {k: _entry(v) for k, v in dict(table.get("devices") or {}).items()}
    for address, announcement in found.items():
        if not isinstance(announcement, Mapping):
            continue
        device_id = announcement.get("gwId")
        if not isinstance(device_id, str) or not device_id.strip():
            continue
        devices[device_id] = {
            "ip": str(address),
            "version": str(announcement.get("version") or ""),
            "product_key": str(announcement.get("productKey") or ""),
            "seen_at": now,
        }
    return {"updated_at": now, "devices": devices}


def write_table(path: Path, table: Mapping[str, Any]) -> None:
    """Write the table by replacing the file, so a reader never sees a partial one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=TEMP_PREFIX)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(table, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def remove_leftovers(path: Path) -> None:
    """Delete the temporary files a crash left beside the table.

    Call it before the first scan of a process, when no write of this process can be in progress.
    """
    for leftover in path.parent.glob(TEMP_PREFIX + "*"):
        leftover.unlink(missing_ok=True)


def scan_once(path: Path, scanner: Scanner, clock: Callable[[], float]) -> int:
    """One scan: merge what it hears into the file, and return how many devices answered.

    If the scanner fails, the exception propagates before anything is written, so the file is left
    as it was.
    """
    found = scanner()
    write_table(path, merge(read_table(path), found, clock()))
    return len(found)
