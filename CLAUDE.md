# tuya-discovery

Finds Tuya devices on the LAN by their UDP broadcasts and writes where each one answers and which
protocol version it speaks, for other services to read. See README.md.

## Data in the repository

Tests use synthetic broadcast results and documentation addresses (192.0.2.0/24). A deployment's
addresses, device ids and product keys never belong in the repository, in code, tests, examples or
commit messages.

## Writing for readers of this repository

Commit messages, comments and docs describe tuya-discovery in its own terms, for someone who has
only this repository and the public repositories it links to.

## Layout

- `src/tuya_discovery/scan.py` holds the merge and the file format; it takes the scanner as an
  argument so the tests never touch the network.
- `src/tuya_discovery/__main__.py` reads the settings and runs the loop.
- The output file never holds local keys or account details; keep it that way.

## Checks

`make check` (lint and tests) must pass before a commit.
