# Repository Guidelines

## Project Structure & Module Organization

Application code lives under `src/roadscan/`. Keep protocol decoding in `protocol.py`, orchestration in `service.py`, persistence in `storage.py`, and desktop behavior in `ui.py`. Hardware implementations belong in `src/roadscan/transports/`; each must implement the interface from `transports/base.py`. Adapter discovery is isolated in `adapters.py`. Tests mirror these modules under `tests/` using names such as `test_protocol.py`. AppImage assets and scripts live in `packaging/`, while hardware validation notes belong in `docs/compatibility.md`.

## Build, Test, and Development Commands

Create a development environment and install editable dependencies:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
```

Run `pytest -q` for the complete suite. Use `ruff check .` for linting and `ruff format --check .` to verify formatting. Launch deterministic examples with `roadscan demo` or `roadscan gui --demo`. Build a wheel with `python -m build`. Build the standalone application with `APPIMAGETOOL=/path/to/appimagetool ./packaging/build-appimage.sh`; output is placed in `dist/`.

## Coding Style & Naming Conventions

Target Python 3.11 or newer, use four-space indentation, type annotations, and a 100-character line limit. Follow Ruff formatting and import ordering. Use `snake_case` for functions and modules, `PascalCase` for classes, and descriptive transport names such as `SocketCanTransport`. Keep hardware I/O behind transport interfaces and GUI updates on the Qt main thread.

## Testing Guidelines

Tests use pytest and must be deterministic. Name tests `test_<behavior>` and add regression coverage with every bug fix. Mock serial/CAN devices or use `ReplayTransport`; never require a vehicle in automated tests. Set Qt tests to the offscreen platform. Run tests, lint, formatting checks, and `git diff --check` before submitting.

## Commit & Pull Request Guidelines

Use short, imperative commit subjects consistent with history, for example `Filter USB picker to OBD adapters`. Keep commits focused. Pull requests should explain behavior changes, list verification performed, link relevant issues, and include screenshots for visible GUI changes. Document tested adapter, baud rate, platform, and sanitized results for hardware-related changes.

## Safety & Hardware Validation

RoadScan is read-only. Do not add fault clearing, actuator control, programming, or arbitrary CAN transmission without a separately reviewed safety design. Test hardware only on a safely parked vehicle, and remove VINs or other identifying data from fixtures and reports.
