# tuya-discovery

[![CI](https://github.com/jmerhar/tuya-discovery/actions/workflows/ci.yml/badge.svg)](https://github.com/jmerhar/tuya-discovery/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/jmerhar/tuya-discovery/branch/main/graph/badge.svg)](https://app.codecov.io/gh/jmerhar/tuya-discovery)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

Finds Tuya devices on the local network by their UDP broadcasts, and writes where each one answers
and which protocol version it speaks, to a JSON file. Other services read the file; this service
holds no keys and talks to no device directly.

## Output

`DISCOVERY_FILE` (default `/data/lan.json`), replaced on each scan:

```json
{"updated_at": 1796070000.0,
 "devices": {"<device id>": {"ip": "192.0.2.5", "version": "3.5",
                             "product_key": "<key>", "seen_at": 1796070000.0}}}
```

A device not heard in a scan keeps its last entry and its old `seen_at`, so a reader can judge
its age. A device that moves is recorded at its new address on the next scan it answers.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `DISCOVERY_FILE` | `/data/lan.json` | Where the file is written. |
| `SCAN_MINUTES` | `5` | Minutes between scans; a number above zero. |

A failed scan is logged by its exception type, and the file keeps its last good contents.

## Running

The scan uses UDP broadcast, so the container needs host networking: broadcasts do not cross a
bridge network. The service publishes no ports.

## Checks

`make check` runs the lint and the tests. The tests use synthetic announcements and never touch
the network.
