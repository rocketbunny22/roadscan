# Native beta work

The P0 acceptance record is in [BUILD_STATUS](BUILD_STATUS.md). Source material
is the owner's December 29 implementation plan and build prompt.

| Priority | Work | Acceptance evidence |
| --- | --- | --- |
| P0 RS-01, 06 | Reproduce baseline and preserve both implementations | Native tests, Python wheel and tests, safety review |
| P0 RS-02, 03 | Bounded, correlated read requests and explicit partial results | PTY, replay and synthetic frame failures |
| P0 RS-04 | Selected live readings, stale/gap display and cancellation | Qt offscreen interaction and simulated timing |
| P0 RS-05 | Compatible history and private reports | Legacy SQLite fixtures, lock and file errors, redaction |
| P0 RS-07 | Standalone Linux artifact | Verified inputs, clean-home smoke, checksum, desktop and license review |
| P0 RS-08 | Owner-run parked validation | [Compatibility matrix](compatibility.md), blocked pending authorization |

P1 remains deferred until P0 passes. It covers sourced generic descriptions,
bounded recording/replay, comparison and profiles, optional approved links,
and pilot materials. P2 covers additional platforms and transports after review.
No new vehicle services, cloud, billing or license decisions in this sprint.
