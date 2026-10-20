# Research 002: kloppy → SPADL

- **Date:** 2026-10-20
- **Feeds:** spec 001 (rewrite for Python, ADR 0005)
- **Checked:** socceraction 1.5.3 `spadl/kloppy.py` (+ `base.py`); kloppy 3.16.0 and 3.19.1 (`kloppy/domain/models/common.py`, StatsBomb deserializer); StatsBomb open-data match 7584 (Japan v Belgium, home 782).
- **Environment:** socceraction 1.5.3 needs `multimethod==1.12`, `pandas==2.2.3` (socceraction#914).

## Questions
1. What exactly does socceraction's kloppy converter do?
2. Why does it break on kloppy ≥ 3.17, and what's the fix?
3. Does kloppy 3.16 → 3.19 change the output?
4. How does the kloppy path compare with the direct StatsBomb converter (research 001)?

## Findings

### 1. Pipeline (`convert_to_actions(dataset, game_id=None)`)
1. `dataset.transform(to_orientation=HOME_AWAY, to_coordinate_system=<bottom-left origin, y bottom→top, metric 0–105 × 0–68, standardized=True>)`.
2. One action per event: `original_event_id`, `period_id = event.period.id`, `time_seconds = event.timestamp.total_seconds()`, team/player ids (None if absent), start = `event.coordinates`, end from `_get_end_location`, then type/result/bodypart from `_parse_event`.
3. Stable sort (mergesort) by `(game_id, period_id, time_seconds)`; drop `non_action`.
4. `_fix_clearances`, number `action_id`, `_add_dribbles` (shared with the direct converter, incl. bug C / socceraction#953).

There is **no interception insertion and no direction-of-play fix** (the orientation transform replaces it).

**End location:** Pass → `receiver_coordinates`; Carry → `end_coordinates`; Shot → `result_coordinates`; otherwise start coordinates; else None.

**Mapping rules** (`EventType` → SPADL; anything not listed → `non_action`):
| kloppy event | SPADL type | result | bodypart |
|---|---|---|---|
| Pass | set piece FREE_KICK → freekick_crossed if CHIPPED/CROSS/HIGH_PASS/LONG_BALL else freekick_short; CORNER_KICK → corner_crossed/short (same test); GOAL_KICK → goalkick; THROW_IN → throw_in (bodypart other); PassType.CROSS → cross; else pass | INCOMPLETE/OUT → fail; OFFSIDE → offside; COMPLETE → success; **anything else (None) → non_action** | `_parse_bodypart`; KEEPER_ARM → other |
| Shot | FREE_KICK → shot_freekick; PENALTY → shot_penalty; else shot. **OWN_GOAL result → bad_touch/owngoal** | GOAL → success; else fail | `_parse_bodypart` |
| TakeOn | take_on | COMPLETE → success; else fail | foot |
| Carry | dribble | success | foot |
| Interception | interception | LOST/OUT → fail; else success | `_parse_bodypart` (default foot) |
| FoulCommitted | foul | FIRST_YELLOW → yellow_card; **SECOND_YELLOW → red_card**; RED → red_card; else fail | foot |
| Duel | tackle if GROUND and not LOOSE_BALL, else non_action | LOST → fail; else success | foot |
| Clearance | clearance | success | `_parse_bodypart` |
| Miscontrol | bad_touch | fail | foot |
| Goalkeeper | SAVE → keeper_save; CLAIM/SMOTHER → keeper_claim; PUNCH → keeper_punch; **PICK_UP → keeper_pick_up** (later checks override earlier); else non_action | success | `_parse_bodypart` (default other) |

`_parse_bodypart(q, default)`: HEAD → head; RIGHT_FOOT → foot_right; LEFT_FOOT → foot_left; CHEST or OTHER → other; HEAD_OTHER → head/other; else default.

### 2. Breakage on kloppy ≥ 3.17
socceraction subclasses `CoordinateSystem` and calls `_SoccerActionCoordinateSystem(pitch_length=…, pitch_width=…)`. In current kloppy, `CoordinateSystem` is an abstract base without that constructor → `TypeError: _SoccerActionCoordinateSystem() takes no arguments`. kloppy 3.19 provides `CustomCoordinateSystem(origin, vertical_orientation, pitch_dimensions)`, which expresses the same system (`MetricPitchDimensions(x_dim=Dimension(0,105), y_dim=Dimension(0,68), pitch_length, pitch_width, standardized=True)`).

### 3. kloppy 3.16.0 vs 3.19.1
With `CustomCoordinateSystem` patched in on 3.19.1, output on match 7584 is **identical** to 3.16.0: 2140 rows, all 14 columns equal (floats within 1e-9).

### 4. kloppy path vs direct converter (match 7584)
- Same number of actions (2140) and same per-type counts. Of 2106 rows matched by event id: 3 type, 4 result, 3 bodypart differences (consistent with the rule differences above).
- **Orientation bug (new):** kloppy's `Orientation.HOME_AWAY` means "home left→right in the *first* period; sides switch at half-time". SPADL requires the home team to attack left→right in **both** periods, i.e. `STATIC_HOME_AWAY`. Result: every second-period coordinate from socceraction's kloppy path is mirrored. Evidence: Belgium's (home) three 2nd-half goals are at x ≈ 4–9 via kloppy vs x ≈ 97–101 via the direct converter.
- With `STATIC_HOME_AWAY`, remaining coordinate differences vs the direct converter: start x median 0.28 m (p95 0.81), y median 0.69 m (p95 1.42). Cause: kloppy's StatsBomb → metric mapping differs from socceraction's linear cell-centre mapping (likely `standardized=True` landmark-based scaling and no cell-centre offset; to confirm).
- A few **end locations** differ much more (max 6.8 m in x, 16.4 m in y). Not yet explained.

## Surprises
- **D. socceraction's kloppy path uses the wrong orientation** (`HOME_AWAY` instead of `STATIC_HOME_AWAY`): second halves mirrored. Not reported upstream.
- **E.** The kloppy path's rules differ from the direct converter's (Second Yellow → red_card, keeper_pick_up, duel rule, interrupted passes, own goals via shot result).
- **F.** Unmodified socceraction + kloppy can't serve as our golden reference: it crashes on kloppy ≥ 3.17 and is wrong on any version (D).

## Implications for spec 001
- Golden reference = socceraction 1.5.3 kloppy converter **with two documented patches** (`CustomCoordinateSystem`, `STATIC_HOME_AWAY`) on the **same kloppy version we depend on**. No need to pin 3.16.
- Coordinates follow kloppy's transform (we build on kloppy); differences vs the direct converter are expected and documented.
- Bug C stays a decision point (#953).

## Unknowns
- Exact cause of the 0.3–0.7 m mapping offsets, and of the large end-location differences.
- The 3 type / 4 result / 3 bodypart row differences, individually.
- Behaviour on other matches (golden set: high-fidelity, extra time, penalties).
