# 0005: All Python, with kloppy for loading provider data

- **Status:** accepted
- **Date:** 2026-10-20
- **Supersedes:** 0001. **Amends:** 0002, 0003.

## Context
- socceraction, the reference SPADL implementation, is unmaintained: last release v1.5.3 (2024-08), no code changes since early 2025, and its kloppy → SPADL path breaks from kloppy 3.17 onward.
- kloppy (PySport, BSD-3-Clause) is actively maintained and loads 14 providers (incl. StatsBomb, Opta F24, Wyscout v2/v3) into one standard event model, handling details like StatsBomb coordinate fidelity correctly. It does not produce SPADL.
- The Go plan meant re-porting a large, changing Python library for users who work in Python. Football event volumes (~4k events/match) don't need Go's performance. The maintainer is experienced in Python.

## Decision
- **Python for everything.** Package `spadlstream` (src layout, `uv`, `ruff`, `mypy`, `pytest`).
- **Loading:** kloppy. We don't write provider parsers; we contribute fixes to kloppy when needed.
- **SPADL:** our own maintained kloppy → SPADL converter producing socceraction-compatible DataFrames (same columns and IDs), so existing VAEP/xT code keeps working.
- **Reference for tests:** socceraction's kloppy converter with two documented patches (kloppy's `CustomCoordinateSystem`; `STATIC_HOME_AWAY` orientation), run on the same kloppy version we depend on (research 002).
- **Live service:** Python (`nats-py`, FastAPI for HTTP/WebSocket). The NATS server runs as a separate process/container, so "single binary" is replaced by `pip install` + `docker compose up`.

## Consequences
- Much less code: no provider parsers. Adding a provider is free once kloppy supports it.
- A maintained kloppy → SPADL converter fills a real gap left by socceraction.
- One toolchain. The Go work (branch `feat/001-spadl-statsbomb`) is abandoned.
- We depend on kloppy's API stability; pin a minimum version and test against the latest in CI.
