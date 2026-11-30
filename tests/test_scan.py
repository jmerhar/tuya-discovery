"""The merge, the file and the loop, against synthetic announcements; nothing touches the network."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from tuya_discovery.__main__ import run, settings
from tuya_discovery.scan import merge, read_table, scan_once, write_table

DEVICE_A = "bf00000000000000000001"
DEVICE_B = "bf00000000000000000002"


def announcement(device_id: str, version: str = "3.5", **extra) -> dict:
    return {"gwId": device_id, "version": version, "productKey": "product-x", **extra}


def test_each_announcement_is_recorded_with_its_address_version_and_time():
    table = merge({}, {"192.0.2.5": announcement(DEVICE_A)}, now=100.0)

    assert table == {
        "updated_at": 100.0,
        "devices": {
            DEVICE_A: {
                "ip": "192.0.2.5",
                "version": "3.5",
                "product_key": "product-x",
                "seen_at": 100.0,
            }
        },
    }


def test_a_device_not_heard_this_time_keeps_its_last_entry_and_age():
    first = merge({}, {"192.0.2.5": announcement(DEVICE_A)}, now=100.0)
    second = merge(first, {"192.0.2.6": announcement(DEVICE_B)}, now=200.0)

    assert second["devices"][DEVICE_A]["seen_at"] == 100.0
    assert second["devices"][DEVICE_B]["seen_at"] == 200.0


def test_a_device_that_moved_gets_its_new_address():
    first = merge({}, {"192.0.2.5": announcement(DEVICE_A)}, now=100.0)
    second = merge(first, {"192.0.2.9": announcement(DEVICE_A)}, now=200.0)

    assert second["devices"][DEVICE_A]["ip"] == "192.0.2.9"
    assert second["devices"][DEVICE_A]["seen_at"] == 200.0


def test_an_announcement_without_a_device_id_is_ignored():
    table = merge({}, {"192.0.2.5": {"version": "3.5"}}, now=100.0)

    assert table["devices"] == {}


def test_only_address_version_and_product_key_reach_the_file():
    # The device sends more than this; a key-like field in an announcement must not be written.
    found = {
        "192.0.2.5": announcement(
            DEVICE_A, localKey="SECRET-KEY", uuid="u-1", name="Plug"
        )
    }
    table = merge({}, found, now=100.0)

    assert set(table["devices"][DEVICE_A]) == {
        "ip",
        "version",
        "product_key",
        "seen_at",
    }
    assert "SECRET-KEY" not in json.dumps(table)


@pytest.mark.parametrize(
    "content", ["", "{not json", "[]", '{"devices": []}', '{"devices": {"x": 1}}']
)
def test_an_unreadable_or_wrong_file_is_read_as_empty(tmp_path, content):
    path = tmp_path / "lan.json"
    path.write_text(content)

    table = read_table(path)

    assert table["devices"] == {}


def test_a_missing_file_is_read_as_empty(tmp_path):
    assert read_table(tmp_path / "absent.json") == {"updated_at": 0.0, "devices": {}}


def test_scan_once_writes_a_readable_world_readable_file(tmp_path):
    path = tmp_path / "lan.json"
    count = scan_once(
        path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0
    )

    assert count == 1
    assert json.loads(path.read_text())["devices"][DEVICE_A]["ip"] == "192.0.2.5"
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    assert not list(tmp_path.glob(".lan.json.*"))


def test_a_failed_write_leaves_the_previous_file_whole(tmp_path, monkeypatch):
    path = tmp_path / "lan.json"
    write_table(path, merge({}, {"192.0.2.5": announcement(DEVICE_A)}, now=100.0))
    before = path.read_text()

    def broken_dump(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("tuya_discovery.scan.json.dump", broken_dump)
    with pytest.raises(OSError):
        write_table(path, merge({}, {"192.0.2.6": announcement(DEVICE_B)}, now=200.0))

    assert path.read_text() == before
    assert not list(tmp_path.glob(".lan.json.*"))


def test_the_loop_survives_a_failed_scan_and_waits_between_scans(tmp_path):
    path = tmp_path / "lan.json"
    answers = iter(
        [RuntimeError("no broadcast"), {"192.0.2.5": announcement(DEVICE_A)}]
    )
    sleeps = []

    def scanner():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    run(path, 300.0, scanner, sleep=sleeps.append, clock=lambda: 100.0, cycles=2)

    assert sleeps == [300.0]
    assert json.loads(path.read_text())["devices"][DEVICE_A]["ip"] == "192.0.2.5"


def test_the_loop_logs_a_failure_by_its_type_only(tmp_path, caplog):
    secret = "SECRET-IN-MESSAGE"

    def scanner():
        raise RuntimeError(secret)

    with caplog.at_level("WARNING"):
        run(tmp_path / "lan.json", 1.0, scanner, sleep=lambda _: None, cycles=1)

    assert "scan failed: RuntimeError" in caplog.text
    assert secret not in caplog.text


def test_settings_default_and_reject_bad_values(tmp_path):
    assert settings({}) == (Path("/data/lan.json"), 300.0)
    assert settings(
        {"DISCOVERY_FILE": str(tmp_path / "x.json"), "SCAN_MINUTES": "2"}
    ) == (tmp_path / "x.json", 120.0)
    with pytest.raises(SystemExit):
        settings({"SCAN_MINUTES": "soon"})
    with pytest.raises(SystemExit):
        settings({"SCAN_MINUTES": "0"})


def test_the_tinytuya_scanner_asks_for_a_scan_with_retries(monkeypatch):
    import sys
    import types

    from tuya_discovery.__main__ import tinytuya_scanner

    calls = []
    fake = types.ModuleType("tinytuya")

    def device_scan(**kwargs):
        calls.append(kwargs)
        return {"192.0.2.5": announcement(DEVICE_A)}

    fake.deviceScan = device_scan
    monkeypatch.setitem(sys.modules, "tinytuya", fake)

    assert tinytuya_scanner() == {"192.0.2.5": announcement(DEVICE_A)}
    assert calls == [{"verbose": False, "maxretry": 6}]


def test_main_runs_the_loop_with_the_settings_from_the_environment(
    tmp_path, monkeypatch
):
    from tuya_discovery import __main__ as entry

    seen = []
    monkeypatch.setenv("DISCOVERY_FILE", str(tmp_path / "x.json"))
    monkeypatch.setenv("SCAN_MINUTES", "2")
    monkeypatch.setattr(
        entry,
        "run",
        lambda path, interval, scanner: seen.append((path, interval, scanner)),
    )

    assert entry.main() == 0
    assert seen == [(tmp_path / "x.json", 120.0, entry.tinytuya_scanner)]
