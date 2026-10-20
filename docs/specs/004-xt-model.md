# 004: xT model, training and the shipped grid

- **Status:** implemented (approved 2026-10-20, decisions 2–4 as recommended)
- **Milestone:** v0.3 · **Requirements:** FR-8, FR-16 (v0.3 part), NFR-10, NFR-11
- **Research:** `docs/research/004-xt.md`

## Problem
Live xT (v0.3) needs a versioned model file and a rating function that equal the Python reference. socceraction's xT can't be a dependency (pins pandas < 3, Python < 3.13; interpolation broken on SciPy ≥ 1.14; research 004 §2), and nothing trains, evaluates or documents a model yet.

## Scope
- `spadlstream.models.xt`: xT ported from socceraction 1.5.3 (MIT), solve vectorised; `fit`, `rate`, `save`, `load`.
- `spadl.play_left_to_right(actions, home_team_id)` (needed by xT; same as socceraction's).
- `spadlstream train-xt`: download StatsBomb open data → convert → orient → fit → evaluate → write `xt_grid.json` + model card.
- **The shipped grid** (maintainer decision 2026-10-20): `src/spadlstream/models/data/xt_grid.json` + `xt_model_card.md`, packaged with the wheel; `xt.load()` with no path loads it.
- Golden test: port == socceraction on real data.

## Out of scope
Interpolated xT (socceraction's is broken; revisit with `RectBivariateSpline` if needed). Processors and the stream (spec 005). VAEP, experiment tracking servers (MLflow), retraining automation (v0.8).

## Interface

### Library
```python
from spadlstream.models import xt

model = xt.fit(actions_ltr)  # actions oriented left-to-right per acting team
values = xt.rate(model, actions_ltr)  # np.ndarray, NaN except successful pass/cross/dribble
xt.save(model, "xt_grid.json", trained_on=[...], metrics={...})
model = xt.load()  # the shipped grid; xt.load(path) for another file
```
- `XTModel`: frozen dataclass `l=16, w=12, grid: np.ndarray (w, l)`, `version`, `trained_on`, `metrics`. Same grid convention as socceraction (row 0 = top, research 004 §1).
- `fit(actions, l=16, w=12, eps=1e-5)`: socceraction's inputs and stopping rule; the 4-loop solve replaced by `T @ grid.ravel()` (research 004 §3).
- `rate(model, actions)`: `grid[end] − grid[start]` for successful passes, crosses and dribbles; `NaN` otherwise.
- `spadl.play_left_to_right(actions, home_team_id)`: mirrors the away team's coordinates (`x → 105−x`, `y → 68−y`); returns a copy.

### Model file (`API.md` §6)
```json
{"version": "xt-1", "l": 16, "w": 12, "grid": [[...12 rows of 16...]],
 "trained_on": {"source": "StatsBomb open data", "competitions": [...], "matches": 128},
 "metrics": {"heldout": "...", "brier": 0.0, "brier_constant": 0.0, "skill": 0.0},
 "spadlstream": "0.x.y", "kloppy": "3.x.y"}
```
`load` rejects files whose `grid` shape doesn't match `l`/`w`.

### `train-xt`
```
spadlstream train-xt --train 43/3 [--train 43/106 ...] --heldout 43/106
                     [--out DIR] [--current FILE] [--min-skill 0.0] [--margin 0.005]
```
- Competitions as `competition_id/season_id` from StatsBomb open data; downloads cached like the golden tests (`~/.cache/spadlstream`).
- Evaluation (research 004 §4): start-cell xT as a prediction of "acting team scores within its next 10 actions (same game and period)"; Brier vs a constant-rate baseline from the training set; skill = 1 − Brier/Brier_constant.
- **Gate:** exit 3 and write nothing if skill ≤ `--min-skill`, or if `--current` is given and the candidate's skill on the same held-out set is lower by more than `--margin`.
- Writes `xt_grid.json` and `xt_model_card.md` (data, method, metrics, StatsBomb attribution, intended use, limitations).

### The shipped grid (decision 1)
Gate run: train on World Cup 2018 + La Liga 2015/16, evaluate on the held-out World Cup 2022. If it passes, refit on all three for the shipped file; the card reports the gate run's metrics (decision 3). The model card and `NOTICE` credit StatsBomb, state the source matches, and say the grid is derived from StatsBomb open data and subject to its user agreement (non-commercial).

## Acceptance criteria
- [x] **Golden:** on WC 2018 (downloaded), `fit` grid == socceraction's `ExpectedThreat().fit` grid within 1e-12, and `rate` == socceraction's `rate` (NaN positions equal, values within 1e-12). Runs in the isolated reference environment like spec 001's golden tests.
- [x] Synthetic: grid cell indexing (corners, clipping at 105/68), only successful pass/cross/dribble rated, NaN coordinates ignored in counts.
- [x] `play_left_to_right`: away mirrored, home unchanged, input not modified.
- [x] `save`/`load` round-trip; wrong shape → `ValueError`; `load()` returns the packaged grid (present in the built wheel).
- [x] `train-xt` on a small synthetic set writes both files; the gate rejects (exit 3, no files) when skill ≤ min-skill and when worse than `--current` by > margin.
- [x] The shipped model card's metrics match a re-run of its `train-xt` command (golden-marked).
- [x] Verifier green locally and in CI.

## Edge cases
- Cells with no actions: probabilities 0 (socceraction's `_safe_divide`).
- Coordinates exactly 105 or 68: clipped into the last cell.
- Shots/moves without coordinates: excluded from counts (and the `_count` quirk, research 004 Unknowns, gets a test).

## Decisions (approved 2026-10-20)
1. **Ship a trained grid** — decided by the maintainer (2026-10-20), with attribution and the non-commercial note. Not yet verified against the StatsBomb Public Data User Agreement; revisit if StatsBomb objects.
2. **Port xT** (recommended) instead of running socceraction in an isolated environment at training time: one dependency set, works on pandas 3 / Python 3.13 / NumPy 2, and the golden test proves equality.
3. **Training data for the shipped grid** (recommended): gate on WC 2018 + La Liga 2015/16 → held-out WC 2022; ship the refit on all three. Alternative: World Cups only (smaller, faster: 128 matches).
4. **No experiment-tracking server** (recommended): metrics live in the model file and card; MLflow (`mlruns/` in `.gitignore`) only if v0.8 needs it.

## Sources
- socceraction 1.5.3 `xthreat.py` (`_get_cell_indexes`, `_count`, `scoring_prob`, `action_prob`, `move_transition_matrix`, `ExpectedThreat.__solve/fit/rate/save_model`), `spadl/utils.py` (`play_left_to_right`).
- Research 004 §1–§4.

## Open questions
- StatsBomb agreement and derived statistics (decision 1).
- La Liga 2015/16 has 380 matches (~16 min to convert at 2.5 s/match); acceptable for a one-off training run, measured in this spec.

## Changelog
- 2026-10-20: draft from research 004; maintainer decided to ship a trained grid.
- 2026-10-20: approved and implemented. Changes while building: the xT golden test uses the 5 golden matches (not all of WC 2018) to keep CI light; `train-xt --refit-with-heldout` implements decision 3; `--jobs` converts matches in parallel; skill is `NaN` (gate fails) when the constant baseline is perfect; the reproducibility test is marked `training` and deselected by default (run with `pytest -m training`). Shipped grid: gate skill +0.0359 on WC 2022 (trained on WC 2018 + La Liga 2015/16), refit on 508 matches; reproduces exactly from its card's command.
