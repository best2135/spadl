# Research 001: SPADL definitions and the StatsBomb converter

- **Date:** 2026-10-20
- **Feeds spec:** spec 001 (Go draft, superseded; now `docs/specs/001-spadl-kloppy.md`)
- **Note:** written under the Go plan (ADR 0001, superseded). Since ADR 0005 we load data with kloppy and don't read raw StatsBomb JSON ourselves; the findings about socceraction's SPADL definitions and rules still apply.
- **Upstream checked:** `socceraction` 1.5.3, commit `93a1242d46c104889205753accaabadb00c45c6d` (2026-01-07), MIT license. StatsBomb open-data `LICENSE.pdf` (master).

## Questions
1. What exactly is a SPADL action (fields, enums, IDs, coordinates)?
2. How does `socceraction` turn StatsBomb events into SPADL, including post-processing?
3. What input does the converter really consume?
4. What do the StatsBomb open-data terms allow us to do in this repo?

## Findings

### 1. SPADL definition (`socceraction/spadl/config.py`, `schema.py`)
- Pitch: **105 × 68 m**, origin bottom-left; every action is expressed with the **home team attacking left → right** (see post-processing).
- IDs are **list indexes**, so order matters and must be copied exactly:
  - `actiontypes` (0–22): pass, cross, throw_in, freekick_crossed, freekick_short, corner_crossed, corner_short, take_on, foul, tackle, interception, shot, shot_penalty, shot_freekick, keeper_save, keeper_claim, keeper_punch, keeper_pick_up, clearance, bad_touch, non_action, dribble, goalkick
  - `results` (0–5): fail, success, offside, owngoal, yellow_card, red_card
  - `bodyparts` (0–5): foot, head, other, head/other, foot_left, foot_right
- Schema columns: `game_id, original_event_id (nullable), action_id, period_id (1–5), time_seconds (≥0), team_id, player_id, start_x, start_y, end_x, end_y, bodypart_id, type_id, result_id` (+ optional `*_name` columns).
- `time_seconds` is the time **within the period** (StatsBomb `timestamp` resets each period).

### 2. Converter pipeline (`spadl/statsbomb.py`, `spadl/base.py`)
In order:
1. Infer coordinate fidelity (v1 = integer yard cells, v2 = 0.1-yard cells).
2. **Insert interception actions** before passes whose `pass.type.name == "Interception"`; re-sorted by `timestamp` with a stable sort.
3. Map each event to `(type, result, bodypart)` by `type.name`: Pass, Dribble→take_on, Carry→dribble, Foul Committed, Duel (only `Tackle`, others non_action), Interception, Shot, Own Goal Against→bad_touch/owngoal, Goal Keeper, Clearance, Miscontrol→bad_touch/fail; **everything else → non_action**. Full mapping tables are in `statsbomb.py` lines 253–483 and must be ported 1:1.
4. Coordinates: StatsBomb uses a 120 × 80 cell grid; convert with cell centre `x' = (x − c)/120·105`, `y' = 68 − (y − c)/80·68` with `c = 0.5` (v1) or `0.05` (v2), clipped to the pitch. Shot end locations with 3 values (goal frame) always use `0.05` for y. End location comes from `pass`, `shot`, or `carry` `end_location`, else the start location.
5. Drop non_actions; stable sort by `(game_id, period_id, time_seconds)`.
6. **Direction of play:** for non-home-team actions, `x → 105 − x`, `y → 68 − y`.
7. **Clearances:** end location := next action's start location (last action: its own).
8. Number `action_id` 0..n−1.
9. **Synthetic dribbles** inserted between consecutive actions when: same team, gap distance between 3 m and 60 m, time gap < 10 s, same period, plus foul/shot/head conditions (see surprise C). Dribble: player and team of the *next* action, `time_seconds` = midpoint, bodypart foot, result success. Then re-sort and renumber `action_id`.

### 3. Real input
The converter does **not** read raw JSON. `StatsBombLoader.events()` flattens it: any nested `{id, name}` object becomes `<key>_id`/`<key>_name` (`type_name`, `team_id`, `player_id`, `period` → `period_id`, `id` → `event_id`, `match_id` → `game_id`); all other nested objects go into `extra` (e.g. `extra["pass"]`). The Go converter must read raw JSON (`data/events/<match_id>.json`) and reproduce this behavior. `home_team_id` comes from `data/matches/<competition>/<season>.json`.

### 4. StatsBomb data terms (LICENSE.pdf, "Public Data User Agreement")
- 1.2.1: users may **not** "edit, distort, distribute, reproduce, sell or in any way provide the data to any external or third party".
- 1.2.2: **no commercial exploitation** of the data or derived analysis.
- 1.4: publications of analysis must credit StatsBomb **with its logo**.
- StatsBomb asks users to register at statsbomb.com/resource-centre.

## Surprises (things that contradict assumptions)
- **A. Fidelity return values are swapped.** `_infer_xy_fidelity_versions` returns `(shot, xy)` (line 172), but the caller unpacks `(xy, shot)` (line 48).
- **B. Non-shot coordinates use `shot_fidelity_version`** (lines 91–94, 99–102); `xy_fidelity_version` is never used for conversion. Combined with A, data with high-fidelity shots but integer other locations gets a ~0.4 m offset on non-shot actions.
- **C. `not_headed_shot` uses `&`** (`base.py`): it blocks a dribble before *any* shot and before *any* headed action, not only headed shots. Possibly unintended.
- **D. We can't commit StatsBomb data or full-match golden files.** Committing converted SPADL for real matches would likely count as reproducing or distributing the data (1.2.1). Golden comparisons have to download data at test time.
- **E. Upstream tests** load match 7584 (Japan–Belgium, home team 782) from a local copy; we can reference the same match ID in our CI downloads.

## Unknowns
- Whether surprises A–C are known upstream (issues not checked yet).
- `player_id` can be missing on some events; whether any survive the non_action filter.
- Whether the "no commercial use" clause affects users of an Apache-2.0 tool (it binds data users, not our code), but README/NOTICE must state it clearly.
