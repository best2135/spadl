# 005: Match metadata, xT and match-state processors

- **Status:** implemented (approved 2026-10-20 with the recommended decisions)
- **Milestone:** v0.3 · **Requirements:** FR-8, FR-9, NFR-2, NFR-12
- **Research:** `docs/research/004-xt.md` §5–§6 (and 003 §4 for JetStream)
- **Builds on:** spec 003 (`ACTIONS`, `replay`), spec 004 (`models.xt`)

## Problem
v0.3 is done when "live xT equals the Python reference" (`DESIGN.md` §3). Live xT needs each match's home team, which the stream doesn't carry (research 004 §6), and match state needs totals that stay exact under JetStream's at-least-once redelivery (NFR-2).

## Scope
- **Match metadata:** `replay` writes the match's teams to the KV bucket `MATCHES` before its first action.
- **xT processor:** rates every action with an xT model and publishes the value to `INSIGHTS`.
- **Match-state processor:** keeps score, shots and xT per team plus an xT timeline in the KV bucket `MATCH_STATE`, and publishes each new snapshot to `INSIGHTS`.
- `spadlstream serve`: runs both processors until Ctrl-C.
- Integration tests on a real server, including a processor crash.

## Out of scope
HTTP/WebSocket (v0.4, also in `serve`), corrections (v0.6), possession (not in SPADL; research 004 §5), VAEP, multiple processor instances per consumer (one `serve` at a time).

## Interface

### KV `MATCHES` (written by `replay`)
Key `<game_id>`, value JSON:
```json
{"schema": "v1", "game_id": "7584", "provider": "statsbomb",
 "home_team_id": "782", "away_team_id": "778",
 "teams": [{"team_id": "782", "name": "Belgium", "ground": "home"}, {"team_id": "778", "name": "Japan", "ground": "away"}]}
```
From kloppy metadata (`Ground.HOME` / `Ground.AWAY`). `replay` puts it before publishing (idempotent `put`).

### Stream `INSIGHTS`
Subjects `spadl.v1.match.*.xt` and `spadl.v1.match.*.state`; file storage; 6 h dedup window (as `ACTIONS`).
- `.xt` payload: `{"key", "revision": 0, "model": "<model version>", "xt": float | null}`, header `Nats-Msg-Id: <game_id>:<key>:xt:<model version>`. `xt` is `null` for actions xT doesn't rate.
- `.state` payload: the `MATCH_STATE` value below; header `Nats-Msg-Id: <game_id>:state:<seq>`.

### KV `MATCH_STATE` (written by the match-state processor)
Key `<game_id>`, value JSON (numbers illustrative):
```json
{"schema": "v1", "game_id": "7584", "seq": 2140, "actions": 2140,
 "score": {"782": 3, "778": 2}, "shots": {"782": 24, "778": 11}, "xt": {"782": 4.12, "778": 2.87},
 "timeline": [[1, 63.4, "782", 0.021], ...]}
```
- `score`: research 004 §5 rule (successful shots of any kind + own goals for the other team, periods 1–4).
- `shots`: `shot`, `shot_penalty`, `shot_freekick` in periods 1–4.
- `xt`: sum of rated xT per team. `timeline`: `[period, time_seconds, team_id, xt]` per rated action.
- `seq`: the `ACTIONS` stream sequence of the last applied action (the idempotency marker).

### Processing rules
- Both processors: durable pull consumers on `spadl.v1.match.*.action` (`xt`, `state`), explicit ack, `ack_wait` 30 s.
- **Missing metadata:** if `MATCHES` has no entry for the action's match, the message is terminated with one warning per match. `replay` writes `MATCHES` before its first action, so missing metadata never appears later (e.g. matches published before this spec).
- **xT processor** (stateless): orient the action with the home team (`play_left_to_right`), `xt.rate`, publish, then ack. Redelivery republishes the same `Nats-Msg-Id`, which dedup drops.
- **Match-state processor** (decision 3): read `MATCH_STATE` (value + KV revision). If the message's stream seq ≤ `seq`, it was already applied: ack and skip. Otherwise apply, write with `kv.update(..., last=revision)` (compare-and-set), publish the snapshot, then ack. A crash at any point leaves the KV either before or after the action, never twice.
- It computes xT itself with the same model (decision 2), rather than consuming `.xt`.

### `serve`
```
spadlstream serve [--nats URL] [--model FILE]
```
Creates `ACTIONS`, `INSIGHTS`, `MATCHES`, `MATCH_STATE` if missing; runs both processors until Ctrl-C (exit 0). `--model` defaults to the shipped grid. Logs per match: actions processed, skipped as duplicates.

## Acceptance criteria
- [x] **Live xT equals the reference:** replay match 7584 and run `serve`: the `.xt` values equal `xt.rate(xt.load(), play_left_to_right(from_kloppy(...), home))` for every action (exact, `null` ↔ `NaN`).
- [x] Match state after the replay: score equals the official 3–2 (7584) and equals the batch computation; shots and xT totals equal the batch computation.
- [x] **Crash:** stop the processor mid-match (after some KV writes, before some acks), restart: final `MATCH_STATE` equals an uninterrupted run (NFR-2), no duplicate `.xt` messages.
- [x] Unit: score/shots rules (own goal, shoot-out excluded), seq-based skip, metadata-missing path, compare-and-set conflict raises (no silent double apply).
- [x] `replay` writes `MATCHES` before the first action (integration).
- [x] Verifier green locally and in CI.

## Edge cases
- Actions of several matches interleaved: state is per match key; seq order holds per match (one stream, one consumer).
- A match replayed under a new `--game-id`: new keys, independent state.
- `MATCH_STATE` value size: ~2k timeline entries ≈ 60 kB per match, within the default 1 MB message limit.

## Decisions (approved 2026-10-20)
1. **Match metadata in a KV bucket written by `replay`** (recommended) rather than a metadata message on the action subject: processors can look it up at any time, including after a restart, and messages stay one per action.
2. **The match-state processor computes xT itself** (recommended) rather than consuming `.xt`: one consumer, no ordering between two streams; both use the same model, so values are equal.
3. **Idempotency by stream sequence + KV compare-and-set** (recommended), rather than a processed-keys set (unbounded) or relying on dedup alone (doesn't cover KV updates).

## Sources
- nats-py 2.16.0: `KeyValue.get/put/update(last=…)`, `KeyWrongLastSequenceError`, `Msg.ack/nak(delay=…)`, `Msg.metadata.sequence.stream`.
- Research 004 §5 (score rule, verified on 128 matches), §6.

## Open questions
- None blocking.

## Changelog
- 2026-10-20: draft from research 004.
- 2026-10-20: approved and implemented. Changes while building: the match-state consumer delivers one message at a time (`max_ack_pending=1`) so a failed action is retried before later ones (otherwise the seq check would skip it); handler errors `nak(delay=1)`; missing metadata terminates the message at once (retrying stalled the in-order consumer ~10 s per old match); nats-py's `fetch` can raise plain `asyncio.TimeoutError`. Measured: the in-order match-state consumer ≈ 340 actions/s (fine live; a 132k-action backlog took ~6.5 min); per-match parallelism is a follow-up. Demo: WC 2022 final → 3–3, shoot-out excluded.
- 2026-10-21: speed fix (research 005 §4): `xt_value` is a scalar grid lookup (equal to `xt.rate` on `play_left_to_right` frames, tested exactly on 2000 random actions incl. edges) and `apply` no longer deep-copies the timeline. Per action 2.0 ms → 1 µs and 1.5 ms → 4 µs; the match-state processor ≈ 500 actions/s (match 7584 in 4.2 s incl. startup), now bound by NATS round trips (fetch, KV get, KV update, publish, ack).
