<div align="center">
  <img src="docs/images/logo.svg" alt="spadlstream logo" width="112" height="112">
  <h1>spadlstream</h1>

  <p>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/Events-kloppy%20%E2%86%92%20SPADL-10B981" alt="kloppy to SPADL">
    <img src="https://img.shields.io/badge/Streaming-NATS%20JetStream-27AAE1" alt="NATS JetStream">
    <img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
    <img src="https://img.shields.io/badge/License-Apache--2.0-2563EB" alt="Apache-2.0">
  </p>

  <p>
    <a href="#run-it-locally">Run locally</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="#milestones">Milestones</a> ·
    <a href="#check-a-change">Checks</a> ·
    <a href="#documentation">Docs</a>
  </p>
</div>

spadlstream is a real-time football analytics library and streaming pipeline in Python. It converts match-event data from
providers supported by [kloppy](https://github.com/PySport/kloppy) (such as StatsBomb) into
[SPADL](https://github.com/ML-KULeuven/socceraction) actions, streams them through NATS JetStream, and computes live
action-value analytics such as expected threat (xT) for dashboards and notebooks.

Existing SPADL tooling is batch-only and unmaintained (`socceraction`'s kloppy converter fails on `kloppy >= 3.17` and
mirrors second-half coordinates; see [research 002](docs/research/002-kloppy-spadl.md)). spadlstream provides a
maintained, output-compatible `kloppy -> SPADL` converter alongside a replayable streaming architecture that stays
exact across restarts and provider corrections. Early development (`v0.1` converter and CLI work from source; not on
PyPI yet).

```mermaid
flowchart LR
    P[Provider data<br/>StatsBomb · Opta · replay] --> I[Ingest<br/>kloppy → SPADL<br/>dedup · corrections]
    I --> A[(NATS JetStream<br/>ACTIONS)]
    A --> X[xT processor]
    A --> M[Match state]
    A --> R[Archiver → Parquet]
    X --> N[(INSIGHTS)]
    M --> N
    N --> API[FastAPI<br/>HTTP · WebSocket]
    API --> D[Dashboard]
    API --> C[Python client / notebooks]
```

## Run it locally

You need Python 3.10+, [`uv`](https://docs.astral.sh/uv/), and Docker (for NATS JetStream streaming).

1. Sync dependencies from a source checkout:

   ```bash
   uv sync --locked
   ```

2. Convert a StatsBomb match to SPADL from Python or the CLI (prefix commands with `uv run`):

   ```python
   from kloppy import statsbomb
   from spadlstream import spadl
   from spadlstream.models import xt

   dataset = statsbomb.load(event_data="7584.json", lineup_data="7584_lineups.json")
   actions = spadl.from_kloppy(dataset, game_id=7584)  # pandas DataFrame, socceraction columns
   actions = spadl.add_names(actions)                  # + type_name, result_name, bodypart_name
   values = xt.rate(xt.load(), spadl.play_left_to_right(actions, home_team_id="782"))
   ```

   ```bash
   uv run spadlstream convert --provider statsbomb --events 7584.json --lineups 7584_lineups.json \
     --game-id 7584 > 7584.csv          # or --format json, --out FILE
   ```

3. Stream a match through NATS JetStream (`v0.2` / `v0.3`):

   ```bash
   docker compose up -d                               # NATS with JetStream on localhost:4222
   uv run spadlstream replay --provider statsbomb --events 7584.json --lineups 7584_lineups.json \
     --game-id 7584 --speed 10 &                      # match time, 10x faster
   uv run spadlstream consume --match 7584 --from-start
   uv run spadlstream serve                           # live xT + match state
   ```

## Architecture

The `ACTIONS` JetStream stream is the source of truth; every downstream processor (`xT`, match state, Parquet archive)
can be rebuilt cleanly by replaying it.

```text
src/spadlstream/   package: spadl/, ingest/, replay/, processors/, api/, cli.py
tests/             unit tests on synthetic data; golden tests against downloaded matches
tools/golden/      reference runner (socceraction + documented patches)
docs/              design, API, status, ADRs, feature specs, and research notes
```

## Milestones

| Feature | Milestone |
|---|---|
| `kloppy -> SPADL` converter, output-compatible with `socceraction` (same columns and IDs) | `v0.1` |
| `spadlstream convert` CLI (match file to CSV / JSON) | `v0.1` |
| Streaming through NATS JetStream; replay stored matches at any speed | `v0.2` |
| Live xT and match state; exact totals after crashes and provider corrections | `v0.3` |
| Browser dashboard and WebSocket API; `docker compose up` demo | `v0.4` |
| Python client loading live or stored matches directly into pandas | `v0.5` |
| Opta and Wyscout via kloppy; Parquet archive | `v0.6` |

## Check a change

```bash
uv run ruff check
uv run ruff format --check
uv run mypy
docker compose up -d                                  # NATS JetStream on localhost:4222
SPADLSTREAM_REQUIRE_NATS=1 uv run pytest
```

## Documentation

- [docs/DESIGN.md](docs/DESIGN.md): requirements, architecture, and roadmap
- [docs/API.md](docs/API.md): library, CLI, message, and HTTP interfaces
- [docs/STATUS.md](docs/STATUS.md): current milestone progress
- [docs/adr/](docs/adr/): architecture decision records
- [docs/specs/](docs/specs/) and [docs/research/](docs/research/): feature specifications and background research
- [CONTRIBUTING.md](CONTRIBUTING.md): spec-anchored workflow and golden-test methodology
- [LICENSE](LICENSE) and [NOTICE](NOTICE): Apache-2.0 license and third-party data/library attributions (spadlstream ships no provider data; tests fetch [StatsBomb open data](https://github.com/statsbomb/open-data) at runtime)
