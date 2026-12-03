"""The merge, the file and the loop, against synthetic announcements; nothing touches the network."""

from __future__ import annotations

import json
import logging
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
        run(tmp_path / "lan.json", 1.0, scanner, sleep=_no_wait, cycles=1)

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


def test_the_tinytuya_scanner_passes_the_discovery_limit_it_was_written_with(
    monkeypatch,
):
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


@pytest.fixture
def signal_handlers():
    """Restores the SIGTERM and SIGINT handlers that main() installs."""
    import signal

    saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


def test_main_runs_the_loop_with_the_settings_from_the_environment(
    tmp_path, monkeypatch, signal_handlers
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


def test_sigterm_while_the_loop_waits_ends_main_with_status_zero(
    tmp_path, monkeypatch, signal_handlers, caplog
):
    import os
    import signal
    import threading
    import time

    from tuya_discovery import __main__ as entry

    monkeypatch.setenv("DISCOVERY_FILE", str(tmp_path / "lan.json"))
    monkeypatch.setenv("SCAN_MINUTES", "0.1")  # a 6 s wait after the first scan
    monkeypatch.setattr(entry, "tinytuya_scanner", dict)
    sender = threading.Timer(0.5, os.kill, (os.getpid(), signal.SIGTERM))

    started = time.monotonic()
    sender.start()
    try:
        with (
            caplog.at_level(logging.INFO, logger="tuya_discovery"),
            pytest.raises(SystemExit) as stopped,
        ):
            entry.main()
    finally:
        sender.cancel()
    assert stopped.value.code == 0
    assert time.monotonic() - started < 3  # the wait was cut short, not slept out
    assert "stopping on SIGTERM" in caplog.text
    assert signal.getsignal(signal.SIGINT) is entry._stop


def test_an_entry_keeps_only_its_own_fields_on_the_next_write(tmp_path):
    # An earlier file, or an older writer, may have put more in an entry; it must not persist.
    path = tmp_path / "lan.json"
    path.write_text(
        json.dumps(
            {
                "updated_at": 1.0,
                "devices": {
                    DEVICE_B: {
                        "ip": "192.0.2.6",
                        "version": "3.5",
                        "product_key": "p",
                        "seen_at": 1.0,
                        "localKey": "SECRET-LOCAL-KEY",
                        "uid": "ACCOUNT-UID",
                    }
                },
            }
        )
    )
    scan_once(path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0)

    text = path.read_text()
    assert "SECRET-LOCAL-KEY" not in text and "ACCOUNT-UID" not in text
    assert set(json.loads(text)["devices"][DEVICE_B]) == {
        "ip",
        "version",
        "product_key",
        "seen_at",
    }


def test_a_bad_update_time_is_reset_and_the_scan_still_writes(tmp_path):
    path = tmp_path / "lan.json"
    path.write_text(json.dumps({"updated_at": "yesterday", "devices": {}}))
    assert (
        scan_once(
            path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0
        )
        == 1
    )
    assert json.loads(path.read_text())["updated_at"] == 100.0


def test_a_damaged_table_is_kept_aside_and_a_fresh_one_written(tmp_path):
    path = tmp_path / "lan.json"
    path.write_text("{oops")
    scan_once(path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0)
    assert (tmp_path / "lan.json.damaged").read_text() == "{oops"
    assert DEVICE_A in json.loads(path.read_text())["devices"]


def test_a_table_that_cannot_be_read_is_not_overwritten(tmp_path):
    path = tmp_path / "lan.json"
    path.mkdir()  # reading a directory fails, and the table must not be replaced on that account
    with pytest.raises(OSError):
        scan_once(
            path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0
        )
    assert path.is_dir()


def test_a_failed_scan_leaves_the_file_exactly_as_it_was(tmp_path):
    path = tmp_path / "lan.json"
    scan_once(path, lambda: {"192.0.2.5": announcement(DEVICE_A)}, clock=lambda: 100.0)
    before = path.read_text()

    def failing():
        raise RuntimeError("no broadcast")

    with pytest.raises(RuntimeError):
        scan_once(path, failing, clock=lambda: 200.0)
    assert path.read_text() == before


def _no_wait(seconds: float) -> None:
    return None


def test_leftovers_of_a_crashed_write_are_removed_at_start(tmp_path):
    from tuya_discovery.scan import TEMP_PREFIX

    leftover = tmp_path / (TEMP_PREFIX + "abc123")
    leftover.write_text("partial")
    run(tmp_path / "lan.json", 1.0, dict, cycles=0)
    assert not leftover.exists()


def test_announcements_that_are_not_usable_are_skipped():
    found = {
        "192.0.2.1": "not an object",
        "192.0.2.2": {"gwId": 12345},
        "192.0.2.3": {"gwId": "   "},
        "192.0.2.4": {"version": "3.5"},
        "192.0.2.5": announcement(DEVICE_A),
    }
    assert set(merge({}, found, now=100.0)["devices"]) == {DEVICE_A}


@pytest.mark.parametrize(
    "value", ["nan", "inf", "-inf", "1e308", "0.01", "-1", "0", "1441"]
)
def test_a_scan_interval_that_is_not_finite_or_in_range_is_refused(value):
    with pytest.raises(SystemExit):
        settings({"SCAN_MINUTES": value})


@pytest.mark.parametrize("value", ["0.1", "1440"])
def test_the_scan_interval_limits_are_accepted(value):
    assert settings({"SCAN_MINUTES": value})[1] == float(value) * 60


def test_a_scan_that_overruns_is_reported_and_no_second_scan_starts_beside_it(
    tmp_path, caplog
):
    import threading

    release = threading.Event()
    calls = []

    def blocked():
        calls.append(1)
        release.wait(5)
        return {}

    with caplog.at_level("WARNING"):
        run(
            tmp_path / "lan.json",
            0.0,
            blocked,
            sleep=_no_wait,
            cycles=3,
            timeout_seconds=0.05,
        )
    release.set()
    assert calls == [
        1
    ]  # the later cycles found the first scan still running and skipped
    assert "still running" in caplog.text and "skipped" in caplog.text


def test_merge_writes_only_each_entrys_own_fields_even_from_an_unreduced_table():
    table = {
        "devices": {
            DEVICE_B: {
                "ip": "192.0.2.6",
                "localKey": "SECRET-LOCAL-KEY",
                "uid": "ACCOUNT-UID",
            }
        }
    }
    merged = merge(table, {}, now=100.0)
    assert "SECRET-LOCAL-KEY" not in json.dumps(
        merged
    ) and "ACCOUNT-UID" not in json.dumps(merged)
    assert set(merged["devices"][DEVICE_B]) == {
        "ip",
        "version",
        "product_key",
        "seen_at",
    }


def read_table_from(data):
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "lan.json"
        path.write_text(json.dumps({"updated_at": 1.0, **data}))
        return read_table(path)


def test_an_entry_with_an_unreadable_time_keeps_the_rest_of_its_fields():
    table = read_table_from(
        {
            "devices": {
                DEVICE_B: {"ip": "192.0.2.6", "version": "3.5", "seen_at": "soon"}
            }
        }
    )
    assert table["devices"][DEVICE_B] == {
        "ip": "192.0.2.6",
        "version": "3.5",
        "product_key": "",
        "seen_at": 0.0,
    }
