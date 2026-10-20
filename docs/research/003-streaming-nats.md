# Research 003: streaming conversion and NATS JetStream

- **Date:** 2026-10-20
- **Feeds:** v0.2 specs (002 streaming converter, 003 NATS replay/ingest/consume)
- **Checked:** nats-py 2.16.0 (installed source: `nats/js/client.py`, `api.py`, `manager.py`, `kv.py`); NATS server 2.15.1 (`docker.io/library/nats:2.15.1 -js`, run locally); our `from_kloppy` and `base.py`; `kloppy.domain.DatasetTransformer` (3.17.0, 3.19.1); kloppy 3.19.1 on the 5 golden matches (spec 001).

## Questions
1. What does a streaming converter need to produce exactly the batch output (FR-6)?
2. Does kloppy deliver events in the order the batch converter sorts them?
3. Which JetStream features cover dedup (FR-7), per-match ordering, crash recovery (NFR-2) and match state, and how do they behave?
4. What in `DESIGN.md` / `API.md` is stale or wrong for this?

## Findings

### 1. Batch pipeline dependencies (`from_kloppy`, `base.py`)
- **Sort** by (game, period, time), stable. **Drop** `non_action`.
- **Clearance end** = next *action's* start, across period boundaries. Only the match's very last action keeps its own start (`next_actions[-1:] = actions[-1:]`).
- **Dribble** between actions k and k+1 needs only those two (same team, 3–60 m, < 10 s, same period, next not a foul, next not a shot and not headed: socceraction#953).
- `action_id` is positional; everything else depends on at most the next action.

⇒ A **one-action lookahead** is enough: when action k+1 arrives, finalize k (clearance end), emit k, then emit the dribble (k, k+1) if any. At the end of the match, emit the last action with its own start as clearance end.

### 2. Event order (kloppy 3.19.1, golden matches)
| Match | Events | Actions | Actions out of batch-sort order | Max lateness |
|---|---|---|---|---|
| 7584 | 3783 | 2106 | 0 | 0 s |
| 3869685 | 4549 | 2527 | 0 | 0 s |
| 8656 | 4259 | 2224 | 0 | 0 s |
| 19820 | 3461 | 1904 | 0 | 0 s |
| 266310 | 4002 | 2264 | 0 | 0 s |

kloppy's event order already equals the batch sort order, so **replay needs no reorder buffer**. A live provider feed could deliver events late; that's out of v0.2 scope (replay only), but the converter should detect out-of-order input rather than silently diverge.

### 3. Period boundaries break "flush at period end"
`DESIGN.md` says the streaming converter emits "once the next arrives (or the period ends)". Flushing at period end is **not** identical to batch when a period's last action is a clearance: batch takes the end from the next period's first action.

Golden set, last action per period: one case, 3869685 period 4 ends with a **clearance**; batch sets its end to the start of the first penalty kick. Options:
- **Wait across periods:** identical to batch; the period's last action is delayed until play restarts (~15 min at half-time, a few minutes before extra time or penalties).
- **Flush at period end:** live, but differs from batch, unless batch changes too (a rule change vs the reference, i.e. a golden allowance).
- **Flush, then correct** when the next period starts (needs corrections, v0.6).

### 4. JetStream behaviour (verified on server 2.15.1 with nats-py 2.16.0)
- **Publish:** `js.publish(subject, payload, headers=...)` → `PubAck(stream, seq, duplicate)`.
- **Dedup:** a second publish with the same `Nats-Msg-Id` inside the stream's `duplicate_window` returns the **same seq** with `duplicate=True`; a new ID (`…:1`) is stored. The **default window is 120 s** (`StreamConfig.duplicate_window`, read back from a stream created without it).
  - A replay longer than the window (any full match) re-sent after a crash is **not** deduplicated by the server alone.
  - Replaying the **same match twice** inside the window publishes nothing the second time.
- **Ordering:** one stream over `spadl.v1.match.*.action`; a durable pull consumer with `filter_subject="spadl.v1.match.7584.action"` received only that match, in stream order.
- **Crash recovery:** messages fetched but not acked before the consumer went away were redelivered after `ack_wait` (`metadata.num_delivered == 2`); acked ones weren't. Processors therefore see each message *at least once* and must be idempotent (DESIGN.md already says so).
- **Resume ingest:** `js.get_last_msg(stream, subject)` returns the last stored message for a match (seq, data, headers): ingest can resume after it instead of relying on the dedup window.
- **Ordered consumer:** `js.subscribe(subject, ordered_consumer=True, deliver_policy=DeliverPolicy.ALL)` delivered one match's messages in order (`DeliverPolicy`: `ALL`, `LAST`, `NEW`, `BY_START_SEQUENCE`, `BY_START_TIME`, `LAST_PER_SUBJECT`). Fits `consume`.
- **Purge doesn't reset dedup:** `js.purge_stream(name, subject=…)` removed one match's messages, but re-publishing a purged `Nats-Msg-Id` inside the window still returned `duplicate=True`. With a match-length window, "purge and replay again" publishes nothing.
- **KV:** `js.create_key_value(bucket=...)`, `put` → revision, `get` → `.value`, `.revision`. Fits `MATCH_STATE`.

### 5. Per-event coordinate transform
`kloppy.domain.DatasetTransformer(from_coordinate_system=…, from_orientation=…, to_coordinate_system=…, to_orientation=…).transform_event(event)` is public in kloppy 3.17.0 and 3.19.1. On 3869685 (4549 events) it gives exactly the coordinates of `dataset.transform(...)`, so a streaming converter can transform events one at a time. `Provider.STATSBOMB.value == "statsbomb"` in both versions (for keys).

### 6. Stale docs
- `API.md` §3 keys mention inserted interceptions (`…#interception`). That came from socceraction's *direct* StatsBomb converter; the kloppy path inserts no interceptions (research 002 §1). Only synthetic dribbles need a derived key.
- `DESIGN.md` "one-action lookahead … (or the period ends)": see §3.

## Surprises
- **G.** The batch converter links a period's last clearance to the next period's first action (§3). A literal reading of FR-6 forces cross-period waiting.
- **H.** The server's 120 s dedup window is far shorter than a match; FR-7 needs ingest-side resume (or a longer window), and repeated replays need distinct IDs or subjects.

## Implications
- **Spec 002 (streaming converter):** a pure library class fed kloppy events one at a time, yielding finished actions with stable keys; acceptance = identical to `from_kloppy` on the golden set. Decide the period-boundary rule (§3).
- **Spec 003 (NATS):** stream config (`duplicate_window` sized for a match, or resume via `get_last_msg`), replay identity (a run ID in the key or subject, or purge before replay), durable consumers with explicit acks, `MATCH_STATE` KV.
- Fix `API.md` keys and the `DESIGN.md` lookahead note when spec 002 is decided.
- Per-event transform via `DatasetTransformer.transform_event` (§5).

## Unknowns
- Whether other providers (Opta, Wyscout via kloppy) also deliver events in sorted order (v0.6).
- JetStream memory/disk use of a long `duplicate_window` at season-replay rates (NFR-4); measure in spec 003.
- FastAPI/WebSocket details: v0.4, not researched here.
