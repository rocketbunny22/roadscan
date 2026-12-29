# RoadScan build status • 2026-12-29

**Release blocked. Experimental local builds for simulation only.** The owner
chose to leave existing write availability unchanged and block release pending
review. No owner-authorized hardware testing, public release or license change.

## 1. Baseline

- Main at `cfdd98a7355e37013e827082075647cfd7932761`. Started with local gauge
  edits to README, screenshot, native Makefile, main, protocol, Qt, Blood UI,
  tests/native_ui.cpp and native_ui.sh, plus native/gauges.blood and gauges.h.
  Four untracked planning files were left in place. Parallel worktrees started
  from a local snapshot including the gauges, with the original tree as integrator.
- Omarchy Linux 7.3.6-17 x86-64, Blood 0.0.19, Clang 23.1.5, Qt 6.12.1,
  SQLite 3.54.1, Python 3.14.10. Separate temporary HOME, Qt offscreen.
- PASS `make -C native test` on snapshot. 27 native Blood tests, check, lint,
  six integration and six guarded simulation tests, Qt demo and socket-pair CAN.
  PASS `PYTHONPATH=src .venv/bin/python -m pytest -q` (60), Ruff check and
  format check, `git diff --check`.
- Reference build first failed because the existing venv has no setuptools.
  PASS with installed system setuptools 84.2.1 via
  `PYTHONPATH=/usr/lib/python3.14/site-packages .venv/bin/python -m build --no-isolation`
  against the isolated snapshot. Both sdist and wheel built. No global changes.
- Existing features include ELM, SocketCAN, replay, CLI and Qt workers, bounded
  gauge plots, SQLite history and raw exports. Gaps include demo history access,
  unrestricted polling selection, partial-scan messaging and report privacy.
- Next steps in parallel are transport fixtures, desktop lifecycle, SQLite
  hardening and report generation. Integration owns CLI, packaging and evidence.

## 2. Integration checkpoint

- Native CLI now validates a distinct selection of one to four catalog PIDs
  before opening any monitor transport. Monitor observations include UTC time.
  Added report selection by scan ID and explicit full-VIN export consent.
- Temporary integration build combining the CLI with in-progress transport and
  storage worktrees built. Seven of eight CLI tests passed. The conflict warning
  assertion failed pending the service change. Keep this assertion and retest.
- Upstream GitHub release asset metadata and downloaded SHA-256 hashes matched
  for appimagetool asset 715388534 and runtime asset 657374641. The old local
  tools had other hashes. Use the verified pair for the candidate.
- Next integrate worker/UI, check exports and repeat all negative cases.
  Release remains blocked per owner. No real device was opened.

## 3. Integrated simulation and package trial

- PASS isolated `make -C native test` including 40 Blood tests, check, lint,
  8 CLI (conflict assertion now passes), 8 PTY, 8 storage, 6 guarded simulations,
  CAN and offscreen Qt. Updated docs/native-dashboard.png from synthetic data.
- Integrated native/{io.c,transports,protocol,service}, selection, timestamps,
  worker lifecycle and bounded plots in Qt, private history and export handling,
  masked report preview, file save and local history search. No Python changes.
- AppImage assembly succeeded but smoke exited 1. Investigate before handoff.
  Independent review found delayed gauge freshness, ambiguous DTC counts,
  incomplete history, insertion limits and redaction gaps. Repair and retest
  in parallel. Leave existing clearing availability unchanged per owner.

## 4. Review fixes

- Smoke check originally relied on optional Qt debug logging. Checking loaded
  bundled platform plugins via Linux procfs instead passed offscreen at 1.5x.
  Added Blood toolchain notices. Rebuild after final changes before hashing.
- PASS integrated native rerun including 9 CLI, 10 PTY, 11 storage, Qt, CAN
  and 6 guarded simulations. Covered selected polling through termination,
  port reuse, counted replies, per-reading expiry, table-only monitoring,
  malformed reports, metadata keys, oversized inserts and history triggers.
  Reject trigger/view SQL through SQLite's authorizer on the native connection.
- No local Ubuntu Docker image or /dev/fuse. Next measure the offline demo,
  test the final image, repeat reference checks and document the limits.

## 5. Final local gate • NO GO for distribution

- Integrated in the working tree on main. No new repository commit, push,
  signing, upload, schema migration or changes under src/roadscan. The local
  reference sdist and wheel were built separately in a temporary directory.
- PASS `SCREENSHOT="$PWD/docs/native-dashboard.png" make -C native test`
  with isolated HOME and offscreen Qt. 45 Blood tests on the native engine,
  9 CLI, 10 pseudo-terminal, 11 storage, synthetic CAN, Qt and 6 isolated
  guarded simulations. Includes seeded malformed frames, replay boundaries,
  delayed batches, no-poll-after-stop, text fallback, report identity after
  filtering, rapid cancellation and close. The refreshed synthetic screenshot
  is 1366×768. The Qt test timeout was increased from 15 to 30 seconds after
  one concurrent run timed out. No failure was suppressed.
- PASS `blood test` (45), `blood check`, `blood lint` (zero findings) in native.
  PASS `PYTHONPATH=src .venv/bin/python -m pytest -q` (60), Ruff check and
  format check (42 files), Bash syntax checks and `git diff --check`.
  PASS reference build as in baseline using current README and src, and
  wheel demo with the wheel on PYTHONPATH. Reviewed changed paths and the
  new dashboard image. CI configuration updated but hosted jobs not run.
- PASS `./packaging/build-native-appimage.sh`, sidecar checksum and all 36
  entries in extracted usr/share/doc/roadscan/bundled.sha256. Local artifact
  `dist/RoadScan-native-x86_64.AppImage` SHA-256
  `8cebffa56c670bb9f1b8f8eaf0ba2fd50d0ad283a3398a4411fde56957aef4c6`.
  Pinned tool and runtime. PNG generated from repository SVG to fix missing
  .DirIcon. AppStream catalog metadata warning remains. No store publication.
- PASS `ROADSCAN_TEST_X11=1 ROADSCAN_TEST_WAYLAND=1 ./packaging/smoke-native.sh dist/RoadScan-native-x86_64.AppImage`
  on the Omarchy host. Extract-and-run JSON, bundled library resolution, actual
  offscreen (1.5x), xcb and Wayland plugin startup with fresh HOME. Extracted
  AppRun demo also passed with only dirname on PATH. These are startup checks,
  not full interactive desktop testing or a fresh distribution installation.

### Measurements on synthetic data

`python3 tests/native_metrics.py` and the offscreen Qt test, nearest rank.
Timing includes process startup for CLI and host scheduling for GUI.

| Measurement | Samples | p50 | p95 |
| --- | ---: | ---: | ---: |
| CLI demo scan with process startup | 20 | 10.64 ms | 13.44 ms |
| Four-signal batch interval | 20 | 500.21 ms | 500.42 ms |
| Monitor resident set | 21 | 16,792 KiB | 16,792 KiB |
| Worker CPU per interval at OS tick resolution | 20 | 0% | 0% |
| Qt timer interval, requested 25 ms | 173 | 25 ms | 25 ms |

Mean worker CPU including startup was 0.097% of one core. Short interval
measurements fell below tick resolution. Final Qt maximum 44 ms. An earlier
run recorded a 4,455 ms maximum with p95 26 ms. Added stage diagnostics for
delays over 250 ms. Cause unconfirmed. Repeat on an idle clean host before
pilot use. These numbers do not estimate vehicle performance.

### Outstanding gates and next action

- BLOCKED by owner decision. Existing clearing availability stays unchanged.
  The binary is write-capable. Resolve the preflight decoder discrepancy and
  review a capability-level read-only boundary before any release.
- NOT TESTED on physical adapters or vehicles. No authorization requested
  for a hardware session. Use the human checklist only after approval.
- NOT TESTED with FUSE, clean Ubuntu 24.04, clean Omarchy, a separate native
  Xorg session or hosted CI. The X11 check used the available display in a
  Wayland session. Next engineering action is an isolated clean-OS runner
  job and repeated UI latency measurements under controlled load.
- Review redistribution, licenses and inventory before distributing any
  artifact. P1 remains deferred. See RELEASE_CHECKLIST.md and SAFETY_REVIEW.md.
