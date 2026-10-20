# 0001: Go for the live pipeline, Python for models and analysis

- **Status:** superseded by 0005
- **Date:** 2026-10-20

## Context
The project serves two audiences: backend engineering (a real-time, always-on pipeline) and sports data analysis (models, notebooks). The SPADL ecosystem already lives in Python (`socceraction` provides converters, xT and VAEP).

## Decision
- **Go** for everything on the live path: converters, ingest, stream processing, replay, API, dashboard. Shipped as one static binary.
- **Python** for offline model training (with `socceraction`), analysis notebooks, and a client library (`spadlstream-py`).
- Models cross the boundary as files: xT as a JSON grid, VAEP as ONNX.
- Go reimplements only what the live path needs (converters, xT lookup), validated against `socceraction` output. We do not port all of `socceraction`.

## Consequences
- Two toolchains (Go + `uv`) in CI and docs.
- Converter logic exists in two languages; golden-file tests keep them consistent.
- Analysts use familiar Python tools; the live service gets Go's concurrency and simple deployment.
