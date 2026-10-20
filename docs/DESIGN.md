# Design

What spadlstream must do, how it's structured, and in what order it ships. Interfaces are in `API.md`; decisions and their reasons in `adr/`.

## 1. Requirements

### Users
| Persona | Needs |
|---|---|
| **Analyst** (Python, notebooks, laptop) | Clean SPADL + live metrics in pandas, no infrastructure work |
| **Developer** (Go) | Import SPADL types and converters as a library |
| **Operator** (club/data team) | Run it as a service, observe it, secure it |

### Functional (FR)
| ID | Requirement | Ships |
|---|---|---|
| FR-1 | Go SPADL types identical in IDs and semantics to `socceraction` | v0.1 |
| FR-2 | Convert StatsBomb event JSON to SPADL, matching `socceraction` | v0.1 |
| FR-3 | CLI converts a match file to CSV/JSON SPADL | v0.1 |
| FR-4 | Embedded NATS JetStream; no external services required | v0.2 |
| FR-5 | Replay a stored match at configurable speed, with pause/seek | v0.2 |
| FR-6 | Streaming conversion produces the same actions as batch conversion | v0.2 |
| FR-7 | Deduplicate re-sent provider events | v0.2 |
| FR-8 | xT per action from a versioned model file | v0.3 |
| FR-9 | Live match state (score, shots, possession, xT timeline) | v0.3 |
| FR-10 | Live updates over WebSocket, current state over HTTP | v0.4 |
| FR-11 | Browser dashboard: pitch, xT chart, match state | v0.4 |
| FR-12 | Python client streams actions/insights into pandas | v0.5 |
| FR-13 | Opta F24 → SPADL | v0.6 |
| FR-14 | Provider corrections (edit/delete) update all derived data | v0.6 |
| FR-15 | Archive actions to Parquet for training | v0.6 |
| FR-16 | Train, evaluate (gated), export models with model cards | v0.3 / v0.8 |
| FR-17 | Candidate model runs in shadow mode | v0.8 |

### Non-functional (NFR)
Numbers are **targets until measured**.

| ID | Requirement |
|---|---|
| NFR-1 | Converter output equals `socceraction` on the golden match set (ints exact, floats ±1e-9) |
| NFR-2 | After crash + restart, derived totals equal an uninterrupted run |
| NFR-3 | Event received → dashboard updated: p99 < 100 ms on a laptop |
| NFR-4 | Instant replay of a full season at ≥ 50k actions/s |
| NFR-5 | Idle RSS < 50 MB; < 150 MB streaming one match |
| NFR-6 | Single static binary: Linux, macOS, Windows (amd64, arm64) |
| NFR-7 | Download → replayed match on dashboard in ≤ 2 commands |
| NFR-8 | Localhost by default; optional API keys + TLS; no secrets in logs |
| NFR-9 | Prometheus metrics (throughput, lag, errors); structured logs with match/event IDs |
| NFR-10 | Public Go API documented with examples; CI lint/test/vuln on every PR |
| NFR-11 | No provider data in the repo or release artifacts |
| NFR-12 | Message and API schemas versioned |

**Out of scope:** user accounts/OAuth, multi-tenant hosting, tracking data, commercial use of provider data.

## 2. Architecture

```
                              LIVE  (Go, one binary: spadlstream)
 SOURCES: StatsBomb JSON · Opta F24 XML · Replay of stored matches
                                │
                                ▼
 1. INGEST     provider format → streaming SPADL converter
               Nats-Msg-Id (dedup) · detect corrections
                                │ publish
                                ▼
 2. NATS JETSTREAM (embedded)
      stream ACTIONS    spadl.v1.match.<id>.action / .correction
      stream INSIGHTS   spadl.v1.match.<id>.xt / .state
      KV MATCH_STATE    latest snapshot per match
        │                      │                      │
        ▼                      ▼                      ▼
 3a. xT processor      3b. match state         3c. archiver
     xt_grid.json          score, shots, xT        SPADL → Parquet
        └──────────┬───────────┘                      │
                   ▼                                  │
 4. API   WebSocket /v1/live/<id> → browser dashboard │
          HTTP /v1/matches/...    → Python client     │
═══════════════════════════════════════════════════════│════════
                              OFFLINE  (Python)        ▼
 5. TRAINING   StatsBomb + Parquet → socceraction → xt_grid.json, vaep.onnx
```

| Component | Package |
|---|---|
| SPADL core | `spadl` |
| Converters (batch + streaming) | `providers/statsbomb`, `providers/opta` |
| Ingest, broker setup, processors, replay, API | `internal/{ingest,natsembed,processor,replay,api}` |
| Dashboard | `web/` (go:embed) |
| Client, training, notebooks | `python/` |

### Key decisions
- **Subjects per match**, versioned: ordering guaranteed per match; follow one match or all.
- **Raw vs derived:** `ACTIONS` is the source of truth; `INSIGHTS` can be rebuilt from it after a model upgrade.
- **Stable action keys:** SPADL's `action_id` is positional and shifts when dribbles/interceptions are inserted, so streamed actions carry a stable `key` built from provider event IDs (`API.md` §3).
- **One-action lookahead:** clearance end locations and synthetic dribbles depend on the next action, so the streaming converter emits an action once the next arrives (or the period ends). One event of delay, identical output to batch (FR-6).
- **Corrections:** edits/deletes become correction messages; processors reverse the old contribution and apply the new one.
- **Idempotent processors:** JetStream redelivers after a crash; processors track what they applied (NFR-2).
- **JSON messages** for v1; protobuf only if benchmarks demand it.
- **Security:** localhost by default; optional scoped API keys + TLS; NATS auth for external clients; no user accounts.
- **Observability:** `slog`, Prometheus, OpenTelemetry (v0.7). **Config:** flags > env > YAML.

## 3. Roadmap
Each milestone is a releasable slice.

| Version | Ships | Done when |
|---|---|---|
| **v0.1** | SPADL types, StatsBomb converter, `convert` CLI, CI | Matches `socceraction` on the golden set; binary released |
| **v0.2** | Embedded NATS, ingest, replay, streaming converter, `consume` | Replayed match streams end to end; survives restart without duplicates |
| **v0.3** | Python xT training (tracked, eval-gated, model card); Go xT + match state | Live xT equals the Python reference |
| **v0.4** | WebSocket API, dashboard, `docker compose up` demo | Demo runs from a clean checkout with one command |
| **v0.5** | `spadlstream-py` on PyPI, 2–3 notebooks | A notebook consumes a live replay into pandas |
| **v0.6** | Opta F24, corrections, Parquet archiver | Corrected events produce correct totals (tested) |
| **v0.7** | Metrics, tracing, API keys + TLS, GoReleaser + GHCR, docs site | Grafana shows throughput and lag |
| **v0.8** | VAEP via ONNX, shadow deployment, drift monitoring, retraining | New model promoted only after passing the eval gate |
| Later | Wyscout, Atomic-SPADL, Kafka backend | — |
