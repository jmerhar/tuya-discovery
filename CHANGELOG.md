# Changelog

## Unreleased

### Fixed

- SIGTERM stops the loop at once, so `docker stop` no longer waits out its timeout and kills the
  container.

## 0.1.1 — 2026-11-30

### Fixed

- A file that holds more than its own fields, or a damaged or unreadable time, no longer breaks or
  leaks into later writes; a damaged table is kept beside the file.
- A scan that hangs no longer stops the loop: it is reported, and no second scan starts beside it.
- An interval that is not a finite number from 0.1 to 1440 minutes is refused at start.
- A failed scan leaves the file as it was, and crash leftovers are removed at start.

## 0.1.0 — 2026-11-30

### Added

- First version: finds Tuya devices on the local network from their UDP broadcasts, and writes each
  one's address, protocol version and product key to a JSON file every few minutes.
