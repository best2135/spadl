# spadlstream

**Real-time football analytics in Python.** spadlstream turns match-event data from providers like StatsBomb into [SPADL](https://github.com/ML-KULeuven/socceraction) actions, streams them through NATS JetStream, and computes live analytics such as expected threat (xT), for a dashboard or a notebook.

> **Status: early development.** The v0.1 converter and CLI work from a source checkout; not on PyPI yet. See the [roadmap](docs/DESIGN.md#3-roadmap) and [current status](docs/STATUS.md).

## Why
- **SPADL is the common language of football action-value models** (VAEP, xT), but its reference library, [socceraction](https://github.com/ML-KULeuven/socceraction), is no longer maintained. Its [kloppy](https://github.com/PySport/kloppy) converter crashes on kloppy ≥ 3.17 and mirrors second-half coordinates on every version ([research 002](docs/research/002-kloppy-spadl.md)).
- **kloppy is maintained and loads 14 providers** into one event model, but doesn't produce SPADL.
- **SPADL tooling is batch-only:** load a finished match, analyse it afterwards. We know of no open pipeline that keeps SPADL and its metrics correct *while* a match is happening, including when the provider corrects events.

spadlstream fills both gaps: a maintained kloppy → SPADL converter, and a streaming pipeline built on it.

## Features
| Feature | Milestone |
|---|---|
| kloppy → SPADL converter, output-compatible with socceraction (same columns and IDs) | v0.1 |
| `spadlstream convert` CLI: match file → CSV / JSON | v0.1 |
| Streaming through NATS JetStream; replay stored matches at any speed | v0.2 |
| Live xT and match state; exact totals after crashes and provider corrections | v0.3 |
| Browser dashboard and WebSocket API; `docker compose up` demo | v0.4 |
| Python client: live or stored matches straight into pandas | v0.5 |
| Opta and Wyscout via kloppy; Parquet archive | v0.6 |

## Usage
Not on PyPI yet. From a checkout: `uv sync`, then prefix commands with `uv run`. Interface: [spec 001](docs/specs/001-spadl-kloppy.md).

```python
from kloppy import statsbomb
from spadlstream import spadl

dataset = statsbomb.load(event_data="7584.json", lineup_data="7584_lineups.json")
actions = spadl.from_kloppy(dataset, game_id=7584)  # pandas DataFrame, socceraction columns
actions = spadl.add_names(actions)  # + type_name, result_name, bodypart_name
```

```console
$ spadlstream convert --provider statsbomb --events 7584.json --lineups 7584_lineups.json \
      --game-id 7584 > 7584.csv          # or --format json, --out FILE
```

Value actions with expected threat (v0.3; grid trained on StatsBomb open data and shipped with the package):
```python
from spadlstream.models import xt

values = xt.rate(xt.load(), spadl.play_left_to_right(actions, home_team_id="782"))
```

Stream a match through NATS (v0.2):
```console
$ docker compose up -d                               # NATS with JetStream on localhost:4222
$ spadlstream replay --provider statsbomb --events 7584.json --lineups 7584_lineups.json \
      --game-id 7584 --speed 10 &                    # match time, 10x faster
$ spadlstream consume --match 7584 --from-start      # one JSON action per line
$ spadlstream serve                                  # live xT + match state (v0.3)
```

## Architecture
An event-driven pipeline. The `ACTIONS` stream is the source of truth; everything derived from it can be rebuilt by replaying it.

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

Details, requirements and design decisions: [DESIGN.md](docs/DESIGN.md) and the [ADRs](docs/adr/).

## Repository layout
```
src/spadlstream/   the package: spadl/ (v0.1), ingest/, replay/, processors/, api/, cli.py
tests/             unit tests on synthetic data; golden tests on downloaded matches
tools/golden/      reference runner (socceraction + documented patches)
training/          offline model training (xT, VAEP)
notebooks/         analysis notebooks
docs/              design, API, status, ADRs, specs, research
```
Folders appear as their milestone lands; full layout in [DESIGN.md](docs/DESIGN.md#repository-layout).

## Documentation
| Doc | What's in it |
|---|---|
| [DESIGN.md](docs/DESIGN.md) | Requirements (FR/NFR), architecture, roadmap |
| [API.md](docs/API.md) | Library, CLI, message and HTTP interfaces |
| [STATUS.md](docs/STATUS.md) | What's done, what's next |
| [adr/](docs/adr/) | Architecture decision records |
| [specs/](docs/specs/) · [research/](docs/research/) | Feature specs and the research behind them |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Workflow, git, bug process |

## How it's built
Spec-anchored, AI-assisted development with Claude Code: research → approved spec → tests → code. The maintainer approves every spec and reviews every change, and CI decides when something is done. Correctness is measured against socceraction on a set of real matches (ints exact, floats ±1e-9). See [CONTRIBUTING.md](CONTRIBUTING.md).

## Data
spadlstream ships **no provider data**. Tests and examples download [StatsBomb open data](https://github.com/statsbomb/open-data) at run time; its user agreement forbids redistribution and commercial use and requires crediting StatsBomb in published analysis. See [NOTICE](NOTICE).

## Acknowledgements
- [socceraction](https://github.com/ML-KULeuven/socceraction) (KU Leuven, MIT): SPADL definitions and conversion rules.
- [kloppy](https://github.com/PySport/kloppy) (PySport, BSD-3-Clause): provider data loading.
- [StatsBomb](https://statsbomb.com/) for the open data.

## License
[Apache-2.0](LICENSE). Third-party attribution in [NOTICE](NOTICE).
