# Research 005: HTTP/WebSocket API, dashboard and the compose demo

- **Date:** 2026-10-21
- **Feeds:** v0.4 spec (006 API, dashboard, `docker compose up` demo)
- **Checked:** PyPI metadata (fastapi 0.156.3, starlette 1.9.0, uvicorn 0.54.0, websockets 17.3, kloppy releases); a prototype in the session scratchpad (Starlette + uvicorn embedded with the spec 005 processors, Python 3.13, nats-server 2.15.1); installed sources of uvicorn (`server.py`) and nats-py 2.16.0 (`js/kv.py`); a headless browser (Playwright) against the prototype; a prototype image on `python:3.13-slim` + uv 0.11.32. Latency runs used a fresh NATS server (the dev server's durable consumers had a backlog of old test matches, which measured the backlog, not latency).

## Questions
1. Which web framework, and does it resolve on Python 3.10 and 3.13?
2. Can the API run inside `serve` next to the processors (one process, one event loop)?
3. What should the WebSocket send, and how does a client join mid-match without gaps?
4. Is NFR-3 (event → dashboard p99 < 100 ms) met?
5. What does the dashboard need, and can it be built without a frontend toolchain?
6. What does the container image and `docker compose up` demo take?

## Findings

### 1. Framework
| | Python 3.10 resolves | Extra deps | RSS of the prototype (idle, processors loaded) |
|---|---|---|---|
| Starlette + uvicorn | starlette 1.7.0 (1.8+ needs 3.11), websockets 16.1.1 | anyio, h11, click | 94 MB |
| FastAPI + uvicorn | fastapi 0.156.3, starlette 1.7.0 | + pydantic, pydantic-core, opentelemetry-api, annotated-doc, typing-inspection | 107 MB |

Both work. The API is four GET endpoints and one WebSocket that pass JSON through from NATS: no request bodies to validate. FastAPI's gains are OpenAPI docs and pydantic models, at 5 more packages and +13 MB. `DESIGN.md` names FastAPI.

### 2. Embedding uvicorn in `serve`
- `uvicorn.Server.serve()` runs inside an existing event loop, but it replaces SIGINT/SIGTERM handlers with `signal.signal` and **re-raises the captured signals when it exits** (`capture_signals`). With our own handlers (spec 005), a subclass that makes `capture_signals` a no-op, plus `server.should_exit = True` when our stop event fires, gives a clean exit 0 (verified).
- A port in use makes uvicorn call `sys.exit(3)` inside the task (`SystemExit: 3`, verified on a taken port). `serve` must turn that into exit 1 with a clear message.
- **Shutdown hang (found in the prototype):** a WebSocket handler waiting on NATS for the match's next message never notices that the client left, and uvicorn waits for open handlers at shutdown, so SIGTERM didn't stop the process. Fix, verified: each connection runs a receiver task that ends on `websocket.disconnect` (uvicorn also closes the connections on shutdown), and the handler stops at the first of sender and receiver. With a browser connected, exit after 1 s.

### 3. What the WebSocket sends
- **`.state` snapshots grow quadratically.** Each one carries the whole xT timeline. Match 7584: 2140 snapshots, mean 34.5 kB, up to 68 kB. One match writes **102 MB** to `INSIGHTS` (measured on the 2022 final; the dev server's `INSIGHTS` is 2.4 GB for ~130k messages), and `INSIGHTS` has no retention limit (`max_bytes`/`max_age` unset). Forwarded as is, every dashboard downloads ~74 MB per match.
- Without the timeline, a snapshot is ~200 bytes (`seq`, `actions`, `score`, `shots`, `xt`). A delta (totals + the applied action's timeline entry) is enough for a client that has the starting snapshot: prototype messages were 270 bytes on average.
- **Gapless join, verified:** subscribe to the match's updates first (ordered consumer, `DeliverPolicy.NEW`), then read `MATCH_STATE` (full snapshot with `seq`), send it, then forward only updates with `seq` > the snapshot's. Updates published between subscribe and read are buffered, not lost.
- **Pitch data:** `.state` and `.xt` carry no locations. The dashboard also needs the actions; an ordered consumer on `spadl.v1.match.<id>.action` from the start reads a full match (2140 actions) in **37 ms**, and the `.xt` history in 48 ms. So "send the match so far, then live" is cheap.
- KV watch (`kv.watch(key)`) also gives latest + updates, but each update is the full value (the same 74 MB problem), and its queue is 256 entries with `await put` in the subscription callback, so a slow client would stall the watcher.

### 4. Latency (NFR-3)
`replay` publish (the `ACTIONS` message timestamp) → processors → `INSIGHTS` → API → WebSocket client receive, on one laptop:

| Run | Messages | Mean size | p50 | p95 | p99 | max |
|---|---|---|---|---|---|---|
| 10× speed, first 60 s, full snapshots | 272 | 4.4 kB | 6.8 ms | 12.1 ms | 16.9 ms | 18.0 ms |
| 10× speed, first 60 s, timeline stripped | 272 | 270 B | 6.8 ms | 12.9 ms | 19.5 ms | 22.2 ms |
| 60× speed, whole match, full snapshots | 2140 | 34.5 kB | 9.6 ms | 18.7 ms | 26.4 ms | 38.5 ms |

NFR-3 holds with a 4× margin at live and 60× rates. It doesn't hold under a backlog: the match-state processor's ~340 actions/s (spec 005) is the limit, so `replay --speed max` makes the dashboard lag. Per action late in a match: `xt_value` 2.0 ms (it builds a one-row pandas DataFrame), `apply` 1.5 ms (deep copy of a 2000-entry timeline), `json.dumps` 0.5 ms. A scalar xT lookup and not copying the timeline would remove most of it.

### 5. Dashboard
A single static page (HTML + inline SVG + plain JavaScript, no build step, no npm, no CDN) served by the API was enough for the prototype: score, team names (from `/v1/matches`), the last 25 actions on an SVG pitch in team colours, and a cumulative xT line per team. In a headless browser it updated live during a replay; the only console error was a missing favicon. SPADL coordinates (105 × 68, home attacking left to right) map to SVG with `y → 68 − y`. Testing it: the API contract can be integration-tested with a real uvicorn on a free port and a `websockets` client (done in the prototype); the page itself needs a browser (Playwright in CI is heavy).

### 6. Container image and demo
- `python:3.13-slim` + uv 0.11.32 (`COPY --from=ghcr.io/astral-sh/uv:0.11.32`), `uv sync --locked`: builds in 53 s; `spadlstream --version` and `convert` work as `nobody`.
- **kloppy 3.19 ships its test files.** The wheel went from 0.3 MB (3.18.0) to 28.7 MB (3.19.0, 3.19.1): `kloppy/tests/files` is 217 MB installed, with sample files of many providers (Opta, StatsBomb, Second Spectrum, SkillCorner, PFF, …). That's 217 of the venv's 393 MB, and an image built from it ships provider data, which NFR-11 rules out for release artifacts. Deleting `site-packages/kloppy/tests` after install is safe: conversion of 7584 gives the same 2140 actions without it. Worth an upstream issue.
- The image was 1.19 GB, with a 759 MB dependency layer for a 393 MB venv; a uv cache mount (`--mount=type=cache`) or a multi-stage build should remove the difference (not measured).
- Demo shape: `nats` + `spadlstream serve` (API on `127.0.0.1:8000`) + a one-shot `demo` service that downloads a StatsBomb open-data match at run time into a volume (never into the image, NFR-11) and runs `replay --speed 10`. Inside compose, services reach NATS as `nats://nats:4222`. `replay` resumes after the last stored action, so a second `docker compose up` with the same game ID replays nothing (the dashboard shows the finished match).

## Surprises
- **L.** `.state` snapshots carry the whole timeline: 102 MB per match in `INSIGHTS`, unbounded retention (§3). It's spec 005's approved interface.
- **M.** kloppy 3.19's wheel bundles 217 MB of provider sample files (§6).
- **N.** Idle RSS is already 86 MB before any web framework: importing pandas alone takes a fresh Python from 11 MB to 66 MB (numpy alone 30 MB, nats-py 39 MB, starlette 22 MB, fastapi 39 MB; each measured in its own process). NFR-5's 50 MB idle target can't be met while `serve` imports pandas.
- **O.** uvicorn re-raises captured signals and exits the process with `SystemExit(3)` on a bind error; embedding needs care (§2).
- **P.** A WebSocket handler blocked on NATS prevents shutdown (§2).

## Implications
- **Spec 006:** `spadlstream.api` (framework per decision), mounted in `serve` (`--http HOST:PORT`, default `127.0.0.1:8000`); `GET /v1/matches`, `/v1/matches/{id}`, `/v1/matches/{id}/state`, `/v1/matches/{id}/actions`, `/healthz`; `WS /v1/live/{id}` sending a snapshot, the match's actions so far, then live actions and state deltas; errors `{"error": {"code", "message"}}`; the static dashboard at `/`; a Dockerfile and a compose demo.
- **Changing `.state` to a delta** (totals + the applied action's timeline entry) breaks spec 005's interface: needs a decision. `MATCH_STATE` keeps the full snapshot. Optionally a `max_age` on `INSIGHTS` (it can be rebuilt from `ACTIONS`).
- **Processor speed:** a scalar xT lookup and a timeline that isn't deep-copied are a behaviour-preserving fix (same outputs, existing tests); it makes `replay --speed max` usable with the dashboard.
- **NFR-5** needs revising (or `serve` must stop importing pandas): a decision for the maintainer.
- The image must drop `kloppy/tests`; an upstream kloppy issue is the maintainer's call.

## Open questions
- Is a Playwright smoke test worth adding to CI, or is a manual check per release enough?
- Demo match: 7584 (Belgium–Japan, 2018, used by the golden tests) or the 2022 final (3–3, penalties)?
