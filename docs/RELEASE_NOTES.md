# RoadScan native Linux • local preview, December 29, 2026

**Release blocked. No hardware pilot or redistribution.** This build retains
the existing guarded clearing workflow. Use only explicit demo arguments.
The [safety review](SAFETY_REVIEW.md) records the outstanding decision.

## What changed

- Native Blood and Qt remain the primary app. The original Python client and
  the shared SQLite schema remain in place. Both can coexist under separate names.
- Selected numeric gauges display recent trends, minimum, maximum, observation
  time and measured batch rate. Missing or conflicting values leave gaps.
  Text-only devices use a table. Stop before changing selection.
- Serial and CAN handling checks lengths, request matching and conflicting
  replies. Unavailable code groups and incomplete scans are labeled separately.
- Native history can be filtered. Save a masked text report for a scan or a
  selected record. Native CSV and JSON exports now also mask VINs by default.
  Existing full-identity consumers must explicitly request `--include-vin`.
  Fields for sensor time and source are optional. Scan and history stay private.

## Local demo walkthrough

1. Follow [installation and checksum instructions](../README.md). Launch
   `./RoadScan-native-x86_64.AppImage --appimage-extract-and-run --demo`.
2. Confirm the offline label, scan, check the stored P0133 fixture and review
   the other code groups. The check-engine display comes from the fixture.
3. Select one then four signals, start and stop monitoring for each selection.
   Watch the values change, filter by RPM, and compare with the original scan.
4. Preview the scan report. If saving, use a new local file. Check the mask,
   warnings and scope. History should remain empty and clearing disabled.
5. Record reproduction steps and backend via the [sanitized feedback form](../.github/ISSUE_TEMPLATE/adapter-report.md).
   Do not send diagnostics or identifiers.

[Dashboard screenshot](native-dashboard.png) · [Evidence](BUILD_STATUS.md) ·
[Known limits](compatibility.md) · [Release gates](RELEASE_CHECKLIST.md)

Diagnostics are generic. Missing data and adapter-specific formats may
prevent interpretation. Codes do not establish the failed component. No
telemetry, cloud login, remote lookup or automatic updates were added.
Recording, comparison, profiles and additional diagnostic services are deferred.
