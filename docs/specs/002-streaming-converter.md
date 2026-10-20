# 002: Streaming kloppy → SPADL converter

- **Status:** implemented (approved 2026-10-20 with the recommended decisions)
- **Milestone:** v0.2 · **Requirements:** FR-6 (and the stable keys FR-7/FR-14 build on)
- **Research:** `docs/research/003-streaming-nats.md`

## Problem
`from_kloppy` needs the whole match. Live use needs actions as events arrive, with output identical to batch (FR-6) and a stable key per action, since `action_id` is positional (`DESIGN.md` §2).

## Scope
- `spadl.StreamingConverter`: fed kloppy events one at a time, returns finished actions.
- `spadl.StreamedAction`: one action plus its stable key.
- `spadl.to_frame(actions)`: streamed actions → the DataFrame `from_kloppy` returns.
- Golden test: streaming == batch on the 5 golden matches.
- Fix the stale key and lookahead notes in `API.md` §3 and `DESIGN.md` §2.

## Out of scope
NATS, replay timing, CLI (spec 003). Out-of-order or corrected input (live feeds, v0.6). Providers other than StatsBomb.

## Interface
```python
from spadlstream import spadl

conv = spadl.StreamingConverter(dataset.metadata, game_id=7584)
streamed = []
for event in dataset.events:  # delivery order
    streamed += conv.push(event)  # 0..2 finished actions
streamed += conv.close()  # end of match: flushes the last action

actions = spadl.to_frame(streamed)  # == spadl.from_kloppy(dataset, game_id=7584)
```
- `StreamingConverter(metadata: kloppy Metadata, game_id: str | int | None = None)`: same defaults, provider warning and coordinate system/orientation as `from_kloppy`. Each event is transformed with `kloppy.domain.DatasetTransformer.transform_event` (research 003 §5).
- `push(event) -> list[StreamedAction]`: maps the event (same rules as batch). Non-actions return `[]`. Otherwise it holds the new action and returns the previous one (with its clearance end set) followed by a synthetic dribble between them, if the batch rules insert one.
- `close() -> list[StreamedAction]`: returns the held action (a clearance keeps its own start as end, as in batch). After `close`, `push` raises `RuntimeError`.
- **Out-of-order input** (period or time lower than the held action's) → `ValueError`; batch sorting can't be reproduced without a buffer (research 003 §2).
- `StreamedAction`: frozen dataclass with `key: str` and the SPADL fields of `from_kloppy` except the positional `action_id`.
- **Keys:** `"<provider>:<event_id>"` (e.g. `statsbomb:2a77…`), and `"<provider>:<prev_event_id>><next_event_id>#dribble"` for synthetic dribbles. `provider` is `metadata.provider.value`.
- `to_frame(actions)`: numbers `action_id` 0..n-1 in list order, same columns, order and dtypes as `from_kloppy`; drops `key`.
- **Implementation constraint:** one set of rules. The per-event mapping, clearance rule and dribble rule are shared with `from_kloppy` (refactored out of `base.py`/`kloppy.py`), not copied; `from_kloppy`'s golden tests must stay green.

## Acceptance criteria
- [x] **Golden:** for each golden match, `to_frame(stream)` equals `from_kloppy` exactly (`pd.testing.assert_frame_equal`, no tolerance), on kloppy minimum and latest.
- [x] Keys are unique per match on the golden set; event keys equal `"statsbomb:" + original_event_id`; dribble keys name the two neighbouring actions.
- [x] Synthetic: `push` returns `[]` for the first action and for non-actions; returns `[prev]` or `[prev, dribble]` per the dribble rules (reuse spec 001's dribble cases).
- [x] Synthetic: a clearance followed by an action takes that action's start; a clearance flushed by `close()` keeps its own start.
- [x] Synthetic: period boundary: a period's last action is held until the next period's first action (decision 1).
- [x] Out-of-order event → `ValueError`; `push` after `close` → `RuntimeError`; empty stream → `to_frame([])` equals `from_kloppy` on an empty dataset.
- [x] Verifier green (ruff, mypy strict, pytest incl. golden) locally and in CI.

## Edge cases
- Ties in time: kept in delivery order (batch sort is stable).
- Events without coordinates or player: as batch (`NaN` / `None`).
- Dribble between the held action and the new one is only possible in the same period, so period changes never emit a dribble.

## Decisions (approved 2026-10-20)
1. **Period boundaries: wait for the next action, across periods** (recommended). Identical to batch (FR-6), at the cost of the period's last action arriving when play restarts (~15 min at half-time). Alternatives: flush at period end (live, but differs from batch on 3869685 and needs a golden allowance), or flush and correct later (needs corrections, v0.6). Revisit with corrections in v0.6.
2. **Out-of-order input raises** instead of buffering (recommended): replay input is always ordered (research 003 §2); a bounded reorder buffer comes with live feeds.

## Sources
- Research 003 §1–§5 (pipeline dependencies, event order, period-boundary case, per-event transform).
- kloppy 3.17.0 / 3.19.1 `kloppy/domain/services/transformers/dataset.py` (`DatasetTransformer.__init__`, `transform_event`); `Provider.STATSBOMB.value`.

## Open questions
- None blocking. Other providers' event order: v0.6.

## Changelog
- 2026-10-20: draft from research 003.
- 2026-10-20: approved (recommended decisions) and implemented. The dribble rule and dribble fields are shared with batch (`base._dribble_mask`, `base._dribble`, element-wise on DataFrames or single actions); the clearance rule is one assignment in each path. Found via the synthetic equality tests and fixed in batch: all-integer coordinates made `end_x` int64, and a fractional clearance end raised on pandas 3 (regression test added). Throughput (3869685, laptop): streaming ≈ batch ≈ 20k actions/s, below NFR-4's 50k target; to profile in spec 003.
