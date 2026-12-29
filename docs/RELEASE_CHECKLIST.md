# Private beta release checklist

**NO GO.** Local development and simulation only. See [evidence](BUILD_STATUS.md).

- [ ] Owner resolves [write availability](SAFETY_REVIEW.md) and approves release scope.
- [ ] Verify the exact candidate cannot issue writes through any supported entry point.
- [x] Complete native and legacy suites and smoke the local image with isolated HOME.
- [ ] Repeat on clean target systems with the approved candidate and investigate UI timing outliers.
- [ ] Verify X11, Wayland, HiDPI, FUSE and extraction on clean Ubuntu 24.04 and Omarchy.
- [ ] Review third-party inventory, license texts, corresponding sources and redistribution rights.
- [ ] Record human-controlled read-only physical results and explicit compatibility scope.
- [ ] Owner reviews pilot handoff, remaining risks and artifact provenance before distribution.

A checksum detects changes relative to a trusted digest. It does not identify
the publisher. No release upload, signing, tag, telemetry or automatic update.

## Dependency and distribution review

- The Python package declares MIT in pyproject.toml. There is no root license
  file in this checkout. Obtain owner confirmation of intended native licensing
  and verify code, data, artwork and documentation rights before distribution.
- The compiler archive digest is pinned in CI. Packaging copies the installed
  Blood license, third-party and Unicode notices. Confirm exact compiler and
  runtime provenance and retain corresponding source references.
- Verify the extracted image's `usr/share/doc/roadscan/bundled.sha256` relative
  to its root. Inspect Qt libraries, platform and graphics plugins, SQLite,
  ICU, double-conversion, libb2 and md4c if present. The build copies available
  distribution notices. Missing texts, source availability, relinking terms
  and distribution obligations still require review for the exact binaries.
- AppImage tool and runtime asset digests live in
  `packaging/appimage-inputs.sha256`. Retain runtime license and source
  provenance. The build tool itself is separate from the runtime. Verify
  host dependencies on each target, including glibc and display libraries.
- CI uses read-only repository permissions and disables persisted checkout
  credentials. It builds locally on the runner without a publish job.
  Record exact action revisions, dependency versions, host and clean-OS smoke
  evidence for the eventual authorized artifact. No signing key is required
  or accessed by this preview.
