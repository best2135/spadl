# 006: HTTP/WebSocket API, dashboard and the `docker compose up` demo

- **Status:** draft (decisions approved 2026-10-21)
- **Milestone:** v0.4 · **Requirements:** FR-10, FR-11, NFR-3, NFR-5 (revised), NFR-6, NFR-7, NFR-8, NFR-11, NFR-12
- **Research:** `docs/research/005-api-dashboard.md`
- **Builds on:** spec 003 (`ACTIONS`, `replay`), spec 005 (`MATCHES`, `MATCH_STATE`, `INSIGHTS`, `serve`)

## Problem
v0.4 is done when "the demo runs from a clean checkout with one command" (`DESIGN.md` §3). Processed matches live in NATS, but nothing serves them over HTTP/WebSocket or shows them in a browser. And `.state` snapshots carry the whole timeline (102 MB per match, research 005 §3), too much to stream to browsers.

## Scope
- `.state` messages become deltas (decision 2); `MATCH_STATE` keeps the full snapshot.
- `spadlstream.api`: a Starlette app with HTTP endpoints, a WebSocket per match, and the static dashboard; run by `serve` next to the processors.
- The dashboard: one static page (HTML + SVG + plain JavaScript, no build step, no CDN).
- `spadlstream demo`: download a StatsBomb open-data match and replay it.
- `Dockerfile` and `compose.yaml` services for the one-command demo.
- NFR-5 revised in `DESIGN.md` (decision 3).

## Out of scope
API keys, TLS, `/metrics` (v0.7), the Python client (v0.5), corrections (v0.6), dashboard controls for pause/seek, several `serve` instances, publishing the image to a registry, a browser test in CI (decision 5), `INSIGHTS` retention limits.

## Interface

### `.state` deltas (changes spec 005)
Subject `spadl.v1.match.<game_id>.state`, header `Nats-Msg-Id: <game_id>:state:<seq>` as before. Payload: the `MATCH_STATE` value without `timeline`, plus the timeline entry this action added:
```json
{"schema": "v1", "game_id": "3869685", "seq": 2140, "actions": 2140,
 "score": {"779": 3, "771": 3}, "shots": {...}, "xt": {...},
 "entry": [2, 1834.2, "779", 0.021]}
```
`entry` is `null` when the action isn't rated. A client holding a snapshot with `seq` = S applies deltas with `seq` > S, in order: totals are replaced, `entry` is appended to `timeline`. `MATCH_STATE` is unchanged (full snapshot, the idempotency marker).

### HTTP (`API.md` §4)
All JSON, `Content-Type: application/json`. Errors: `{"error": {"code", "message"}}` with codes `not_found` (404), `invalid_game_id` (400, game IDs must match `[A-Za-z0-9_-]+`), `unavailable` (503, NATS unreachable).

| Endpoint | Response |
|---|---|
| `GET /v1/matches` | `{"matches": [<MATCHES value>, ...]}`, sorted by `game_id` |
| `GET /v1/matches/{id}` | the `MATCHES` value |
| `GET /v1/matches/{id}/state` | the `MATCH_STATE` value (full snapshot); 404 until the first action is processed |
| `GET /v1/matches/{id}/actions` | `{"actions": [<ACTIONS payload + "seq">, ...]}`, stream order |
| `GET /healthz` | `{"status": "ok"}` (200) or 503 when NATS is disconnected |
| `GET /` | the dashboard (static files packaged in `spadlstream/api/static/`) |

### WebSocket `WS /v1/live/{id}`
Server → client, JSON text frames, each with a `type`:
1. `{"type": "hello", "schema": "v1", "match": <MATCHES value>, "state": <MATCH_STATE value or null>}`, first, once.
2. `{"type": "action", "seq": N, "key", "action": {...}}`, every action of the match so far, then live, in stream order (payload as `ACTIONS`).
3. `{"type": "state", ...delta}`, every delta with `seq` > the `hello` state's `seq`.

- **Gapless join** (research 005 §3): the server subscribes to the match's `.state` first (`DeliverPolicy.NEW`), then reads `MATCH_STATE`, then sends `hello`; deltas already in the snapshot are dropped by `seq`.
- Unknown match → close with code 4404 after accepting; invalid ID → 4400.
- **Slow clients:** each connection has a bounded queue (1000 messages); when it overflows, the server closes with 1013 ("try again later") and the client reconnects, getting a fresh `hello`.
- Client → server frames are ignored. A connection ends when the client goes away or `serve` stops (research 005 §2: a receiver task watches for disconnect, so shutdown never waits on an idle match).

### Dashboard
At `/`, `?match=<id>` (default: the first match of `/v1/matches`); a match picker lists the others. Shows team names, score, the match clock (period and time of the last action), shots, xT totals, the last 25 actions on an SVG pitch in team colours (SPADL `y` flipped for the screen), and a cumulative xT line per team. Reconnects with backoff when the WebSocket closes. Readable at phone width; light and dark colour schemes.

### `serve`
```
spadlstream serve [--nats URL] [--model FILE] [--http HOST:PORT]
```
- Runs both processors and the API (uvicorn) in one event loop. `--http` default `127.0.0.1:8000` (NFR-8; the compose service passes `0.0.0.0:8000` inside the container and publishes `127.0.0.1:8000`).
- Ctrl-C / SIGTERM: stop processors and API, close WebSockets, exit 0. Port in use or invalid `--http` → exit 1 with a message (uvicorn's `SystemExit(3)` is caught).

### `demo`
```
spadlstream demo [--match 3869685] [--speed 10] [--game-id ID] [--nats URL]
```
Downloads the StatsBomb open-data events and lineups of `--match` into the cache (`~/.cache/spadlstream`, or `$XDG_CACHE_HOME`), then replays it as `replay` does (`--game-id` default: the match ID). Default match: the 2022 World Cup final (decision 4). Prints the dashboard URL. Running it again on a finished match publishes nothing (spec 003 decision 1).

### Container and compose
- `Dockerfile`: `python:3.13-slim` + uv 0.11.32, `uv sync --locked --no-dev`, runs as an unprivileged user, entrypoint `spadlstream`. Deletes `site-packages/kloppy/tests` (provider sample files in kloppy ≥ 3.19's wheel, research 005 §6; NFR-11). No provider data in the image.
- `compose.yaml`: `nats` (as now), `spadlstream` (`serve --http 0.0.0.0:8000`, port `127.0.0.1:8000:8000`, `SPADLSTREAM_NATS=nats://nats:4222`, restarts until NATS is up), `demo` (one-shot `spadlstream demo`, downloads into a named cache volume).
- `docker compose up` from a clean checkout → open `http://localhost:8000` (NFR-7: clone + one command).

### Dependencies
`starlette>=1.7`, `uvicorn>=0.54`, `websockets>=16.1` (the versions that resolve on Python 3.10, research 005 §1).

## Acceptance criteria
- [ ] Unit: the delta is the new snapshot without `timeline`, plus `entry` (or `null`); applying a match's deltas to its first snapshot gives the final `MATCH_STATE`.
- [ ] Integration (real NATS + uvicorn on a free port): every HTTP endpoint, including 404, 400 and the error shape.
- [ ] Integration, **gapless join:** replay part of match 7584, process it, connect a WebSocket, replay the rest: the client receives every action exactly once in stream order, and its snapshot + deltas equal the final `MATCH_STATE`.
- [ ] Integration: SIGTERM with a WebSocket connected → `serve` exits 0 within 5 s; port in use → exit 1 with a message.
- [ ] Integration: `demo` against a local server publishes the match and writes `MATCHES` (download cached).
- [ ] The dashboard is served at `/` and the page loads without console errors; manual browser check of the demo (score 3–3 for the 2022 final, shoot-out excluded) recorded in the changelog (decision 5).
- [ ] CI builds the image; `spadlstream --version` runs in it, and the image has no `kloppy/tests`.
- [ ] `docker compose up` from a clean clone shows the 2022 final on the dashboard (manual, recorded).
- [ ] NFR-3 measured (publish → WebSocket p99) and NFR-5 measured (idle and one-match RSS of `serve`) and recorded.
- [ ] Spec 005 acceptance tests unchanged and green; verifier green locally and in CI.

## Edge cases
- A match with metadata but no processed actions: `hello.state` is `null`; deltas arrive from the first action.
- A client connecting after the match ended: `hello` + all actions, no deltas.
- `serve` restarted while clients are connected: they reconnect and get a fresh `hello`.
- A `MATCHES` entry for a match whose actions aren't published yet (`replay` writes metadata first): `/actions` is empty.
- Duplicate `.state` deltas after a processor crash: dedup drops them (same `Nats-Msg-Id`); a client also ignores `seq` ≤ its current one.

## Decisions (approved 2026-10-21, all as recommended)
1. **Starlette**, not FastAPI: four read endpoints and a WebSocket passing JSON through; 5 fewer packages, 13 MB less RSS. `DESIGN.md` updated.
2. **`.state` as a delta**, with the full snapshot only in `MATCH_STATE`: ~270 bytes per update instead of up to 68 kB.
3. **NFR-5 revised** to idle RSS < 150 MB and < 200 MB streaming one match with a dashboard connected (research 005: 86 MB is already used by pandas, numpy and nats-py).
4. **Demo match: the 2022 World Cup final** (3869685, 3–3, Argentina won on penalties), also a golden match.
5. **CI tests the API; the dashboard gets a manual browser check per release.**

## Sources
- Research 005 (prototype on Starlette 1.9.0, uvicorn 0.54.0, websockets 17.3, nats-py 2.16.0, nats-server 2.15.1).
- uvicorn 0.54.0 `server.py`: `Server.serve`, `capture_signals` (re-raises captured signals), `should_exit`, `startup` (`sys.exit(STARTUP_FAILURE)` on bind errors).
- Starlette: `Starlette(routes=...)`, `Route`, `WebSocketRoute`, `Mount`, `StaticFiles(directory=..., html=True)`, `JSONResponse`, `WebSocket.accept/send_text/receive/close`.
- StatsBomb open data `data/matches/43/106.json`: 3869685, Argentina 3–3 France (final).

## Open questions
- `capture_signals` is not public uvicorn API; overriding it is the only way found to keep our signal handlers. The shutdown test guards it on every uvicorn the CI resolves.

## Changelog
- 2026-10-21: draft from research 005 and the maintainer's decisions.
