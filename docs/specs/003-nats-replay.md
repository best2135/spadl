# 003: NATS backbone, match replay and `consume`

- **Status:** implemented (approved 2026-10-20 with the recommended decisions)
- **Milestone:** v0.2 · **Requirements:** FR-4, FR-5, FR-7, NFR-2 (ingest side), NFR-4 (measure), NFR-6, NFR-8
- **Research:** `docs/research/003-streaming-nats.md` §4
- **Builds on:** spec 002 (`StreamingConverter`, stable keys)

## Problem
v0.2 is done when "a replayed match streams end to end and survives restart without duplicates" (`DESIGN.md` §3). We have the streaming converter; we need the stream, a publisher that replays a stored match, and a way to read it back.

## Scope
- `compose.yaml`: NATS server with JetStream, bound to localhost.
- `spadlstream.stream`: stream setup, message encoding, publish, read.
- `spadlstream replay`: stored match → `StreamingConverter` → NATS, timed by match clock; resumes after a crash.
- `spadlstream consume`: print one match's actions as JSON lines.
- Integration tests against a real NATS server (CI starts one).

## Out of scope
Processors (xT, match state: v0.3), `serve`/HTTP/WebSocket (v0.4), corrections (v0.6, `revision` stays 0), live provider feeds, the `INSIGHTS` stream and `MATCH_STATE` KV (created by v0.3), auth/TLS (v0.7).

## Interface

### Infrastructure
- `compose.yaml`: `nats:2.15.1` with `-js` and a named volume for JetStream storage; port `127.0.0.1:4222:4222` (localhost only, NFR-8).
- Dependency: `nats-py>=2.16` (the version verified in research 003).
- Every command takes `--nats URL` (default `nats://localhost:4222`, env `SPADLSTREAM_NATS`).

### Stream `ACTIONS`
Created idempotently by `replay` (and by `spadlstream.stream.ensure_streams`):
- subjects `spadl.v1.match.*.action`, `spadl.v1.match.*.correction`; file storage;
- `duplicate_window` = 6 h (a match plus margin; research 003 §4: default 120 s is too short).

### Messages (`API.md` §3)
- Subject `spadl.v1.match.<game_id>.action`; `game_id` must match `[A-Za-z0-9_-]+` (NATS subject token).
- Headers: `Nats-Msg-Id: <game_id>:<key>:<revision>`, `Spadl-Schema: v1`. (The game ID is needed because dedup is stream-wide: without it, replaying a match under a new `--game-id`, decision 1, would be rejected as duplicates.)
- Payload JSON: `{"key", "provider", "revision": 0, "action": {...}}`. `action` holds the `StreamedAction` fields minus `key`, with **SPADL names instead of IDs** (`"type": "pass"`, `"result"`, `"bodypart"`), `null` for missing values.
- `spadlstream.stream.encode(action, provider) -> (headers, bytes)` and `decode(bytes) -> StreamedAction` round-trip exactly.

### `replay`
```
spadlstream replay --provider statsbomb --events FILE --lineups FILE --game-id ID
                   [--speed 1|10|max] [--start PERIOD:MM:SS] [--nats URL]
```
- Converts with `StreamingConverter` and publishes each finished action in order, waiting until its match time at `--speed` (relative to the first published action; no wait between periods).
- **Seek:** `--start` skips (doesn't publish) actions before that match time. **Pause:** stop the process (Ctrl-Z / `kill -STOP`); resuming continues the schedule. A dashboard control is v0.4.
- **Resume / dedup (decision 2):** before publishing, read the match subject's last message (`get_last_msg`). If there is one, convert from the start but publish only after that key; with the 6 h window, any overlap is also rejected as a duplicate. A finished match publishes nothing and exits 0 with a log line.
- Logs (stderr, structured): published, duplicate and skipped counts, game ID.
- Exit codes as `convert` (0 / 1 runtime incl. NATS unreachable / 2 usage).

### `consume`
```
spadlstream consume --match ID [--from-start] [--nats URL]
```
- Ordered consumer on `spadl.v1.match.<ID>.action`: `--from-start` → `DeliverPolicy.ALL`, else `NEW`. Prints one decoded message per line (the JSON payload) until interrupted (Ctrl-C → exit 0).

## Acceptance criteria
- [x] `encode`/`decode` round-trip on every action of a golden match; payload uses names, not IDs.
- [x] Integration: `replay --speed max` of match 7584 → the subject holds exactly the `StreamingConverter` output, in order (`to_frame(decoded) == from_kloppy`).
- [x] Integration: replay interrupted after N actions, then run again → same result, no duplicate messages (stream message count == action count).
- [x] Integration: running `replay` again on a complete match publishes nothing.
- [x] Integration: `consume --from-start` prints the match's actions in order.
- [x] Timing: with an injected clock, `--speed 10` waits `Δmatch_time / 10` between actions; `--start 2:00:00` publishes nothing from period 1.
- [x] `game_id` with a `.` or `*` → usage error (exit 2).
- [x] CI: integration tests run against `nats:2.15.1 -js` started in a workflow step; locally they skip when no server is reachable (`SPADLSTREAM_NATS`).
- [x] NFR-4 measured and recorded: actions/s for `replay --speed max` (and conversion alone, ≈ 20k/s today).
- [ ] Verifier green locally and in CI.

## Edge cases
- NATS unreachable → exit 1 with a clear message (no traceback).
- A replay crash between publish and log: the next run resumes from the stored last key, so nothing is lost or doubled.
- `--start` beyond the end → nothing published, exit 0.
- Two concurrent replays of the same match: dedup keeps the stream correct; order is still per-publisher. Not supported, documented.

## Decisions (approved 2026-10-20)
1. **Replay identity** (recommended: **same game ID = same match**). Replaying a match that's already in the stream resumes or does nothing; to watch it again *live*, replay under a new `--game-id` (e.g. `7584-demo2`); consumers re-read history with `consume --from-start`. Research 003 §4: purging doesn't reset dedup, so "replay again under the same ID" would need a run ID in every message key, which breaks the "one key per action" model downstream.
2. **Resume via last stored key + 6 h dedup window** (recommended), rather than only a long window (no protection after 6 h) or only resume (no protection against overlap).
3. **Names in message payloads, IDs in DataFrames**, as `API.md` §3 already says (readable, ID-order independent).

## Sources
- Research 003 §4 (JetStream behaviour on nats-server 2.15.1 / nats-py 2.16.0: dedup, ordering, redelivery, `get_last_msg`, ordered consumers, purge vs dedup).
- nats-py 2.16.0 source: `js.publish`, `StreamConfig.duplicate_window`, `get_last_msg`, `subscribe(ordered_consumer=…, deliver_policy=…)`, `DeliverPolicy`.

## Open questions
- Lowest nats-py that has everything used (only 2.16.0 verified).
- Throughput vs NFR-4 (50k actions/s): measure; profile conversion (kloppy load and transform likely dominate).

## Changelog
- 2026-10-20: draft from research 003.
- 2026-10-20: approved (recommended decisions) and implemented. Changes while building: `Nats-Msg-Id` includes the game ID (see Messages); `spadl.stream_dataset(dataset, game_id)` helper; `stream.connect` adds its own timeout because nats-py retries an unreachable server forever even with `max_reconnect_attempts=0`. Measured: `replay --speed max` ≈ 2.5k actions/s on 7584 incl. loading (each publish waits for its ack), far below NFR-4's 50k; pipelined publishing is a follow-up.
