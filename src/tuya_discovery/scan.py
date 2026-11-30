"""Where each Tuya device on the LAN answers, and which protocol version it speaks.

Devices announce themselves by UDP broadcast. A scan collects those announcements and merges them
into a JSON file, keyed by device ID:

    {"updated_at": 1796070000.0,
     "devices": {"<device id>": {"ip": "192.0.2.5", "version": "3.5",
                                 "product_key": "<key>", "seen_at": 1796070000.0}}}

A device that a scan does not hear keeps its last entry, with its old ``seen_at``, so a reader can
tell how fresh it is. The file holds no local keys and no account details. It is written by
replacing the previous file, so a reader never sees a partial one.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

#: What a scan returns: each responding device's announcement, keyed by its address.
Scanner = Callable[[], Mapping[str, Mapping[str, Any]]]


def read_table(path: Path) -> dict[str, Any]:
    """The table already in the file, or an empty one when there is none or it cannot be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"updated_at": 0.0, "devices": {}}
    devices = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(devices, dict):
        return {"updated_at": 0.0, "devices": {}}
    return {
        "updated_at": float(data.get("updated_at") or 0.0),
        "devices": {k: v for k, v in devices.items() if isinstance(v, dict)},
    }


def merge(
    table: Mapping[str, Any], found: Mapping[str, Mapping[str, Any]], now: float
) -> dict[str, Any]:
    """The table with every announcement in ``found`` recorded at ``now``.

    An announcement without a device ID is ignored. Only the address, version and product key are
    kept from it, so nothing else the device sends is written to the file.
    """
    devices = dict(table.get("devices") or {})
    for address, announcement in found.items():
        device_id = str(announcement.get("gwId") or "")
        if not device_id:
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
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(table, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def scan_once(path: Path, scanner: Scanner, clock: Callable[[], float]) -> int:
    """One scan: merge what it hears into the file, and return how many devices answered.

    If the scanner fails, the exception propagates and the file is left as it was.
    """
    found = scanner()
    write_table(path, merge(read_table(path), found, clock()))
    return len(found)
