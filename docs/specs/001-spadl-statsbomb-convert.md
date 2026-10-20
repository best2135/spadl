# 001: SPADL types and StatsBomb → SPADL converter

- **Status:** draft (awaiting maintainer approval)
- **Milestone:** v0.1 · **Requirements:** FR-1, FR-2, FR-3, NFR-1, NFR-11
- **Research:** `docs/research/001-spadl-statsbomb.md`

## Problem
Everything downstream consumes SPADL (ADR 0003). We need a Go SPADL package and a StatsBomb converter whose output is verifiably identical to the reference implementation, `socceraction` 1.5.3.

## Scope
- `spadl`: types, enums, pitch constants, CSV/JSON writers (`API.md` §1).
- `providers/statsbomb`: raw event JSON + home team ID → `[]spadl.Action`, reproducing the full pipeline in research §2.
- CLI `spadlstream convert statsbomb` (`API.md` §2).
- Golden harness comparing against `socceraction`.

## Out of scope
Opta/Wyscout, Atomic-SPADL, streaming conversion, NATS, xT, reading match metadata (user passes `--home-team`), 360 data.

## Design

### Files
```
spadl/                 spadl.go, enums.go, csv.go, json.go
providers/statsbomb/   event.go (ReadEvents), convert.go, location.go,
                       mapping.go (per-type parsers), postprocess.go
cmd/spadlstream/       main.go, convert.go (cobra)
testdata/              hand-written synthetic fixtures only
tools/golden/          Python (uv): download match, run socceraction, diff
```

### Event
Flattened like socceraction's `_flatten_id`: nested `{id, name}` objects become `*_id`/`*_name`; other nested objects stay in `Extra`.
```go
type Event struct {
    GameID    int64
    EventID   string
    PeriodID  int
    Timestamp time.Duration   // "00:01:23.456"
    TypeName  string
    TeamID    int64
    PlayerID  int64           // 0 if absent
    Location  []float64       // len 0, 2 or 3
    Extra     map[string]json.RawMessage // "pass", "shot", "carry", ...
}
```
Per-type details are decoded lazily from `Extra` (`passDetail`, `shotDetail`, …), mirroring upstream's `extra.get(...)` chains.

### Pipeline (`Convert`): pure functions, each unit-tested
1. Infer fidelity, assigned the way socceraction actually assigns it (see Decision).
2. Insert interception actions before interception passes; `sort.SliceStable` by timestamp.
3. Map each event → (type, result, bodypart); convert start/end locations.
4. Drop `non_action`; stable sort by (game, period, time).
5. Flip away-team coordinates.
6. Clearance end = next action's start.
7. Number `ActionID`; add synthetic dribbles; re-sort; renumber.

**Numerics:** float64; same operation order as upstream (`(x - c) / 120 * 105`) so results agree to ≤ 1e-9.
**Errors:** malformed JSON → wrapped error; unknown event types → dropped as `non_action` (like upstream); invalid fidelity option → error.

## Acceptance criteria
- [ ] Enum IDs and names equal socceraction's lists.
- [ ] Coordinate conversion matches research §2.4 incl. clipping, v1/v2 fidelity, 3-value shot end locations.
- [ ] Every branch of upstream's per-type parsers has a table test.
- [ ] Interception passes → interception action followed by the pass.
- [ ] Direction of play, clearance fix and dribble rules match research §2.6–2.9 (synthetic fixtures).
- [ ] `ReadEvents` fuzz test: never panics.
- [ ] **Golden:** match 7584 + 4 more (incl. one v2-fidelity, one with extra time): ints exact, floats ±1e-9.
- [ ] No StatsBomb data or real-match outputs committed; golden tests download at run time and skip offline.
- [ ] `spadlstream convert` works end to end on a downloaded match.

## Decision needed: upstream quirks (research surprises A–C)
1. **Bug-compatible (recommended):** reproduce A–C so golden diffs are zero; document each in code; report upstream.
2. Fix them: golden tests need known-difference allowances.

## Open questions
- Quirk policy (above).
- The 4 extra golden matches.

## Changelog
- 2026-10-20: draft from research 001; merged LLD into spec.
