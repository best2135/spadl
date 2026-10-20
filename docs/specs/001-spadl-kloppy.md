# 001: SPADL definitions and kloppy → SPADL converter

- **Status:** approved (2026-10-20, with the recommended decisions)
- **Milestone:** v0.1 · **Requirements:** FR-1, FR-2, FR-3, NFR-1, NFR-6, NFR-10, NFR-11
- **Research:** `docs/research/002-kloppy-spadl.md` (and 001 for SPADL background)
- **Replaces:** the Go draft of this spec (ADR 0005; in git history and branch `feat/001-spadl-statsbomb`)

## Problem
Everything downstream consumes SPADL (ADR 0003). socceraction's kloppy → SPADL converter is the only one that builds on kloppy, but it crashes on kloppy ≥ 3.17 and mirrors second halves on every version (research 002 §2, §4). We need a maintained converter whose output equals the patched reference.

## Scope
- `spadlstream.spadl`: SPADL constants (pitch size, `actiontypes`, `results`, `bodyparts`, `*_df()` helpers), `add_names`, and `from_kloppy`.
- `from_kloppy`: kloppy `EventDataset` → SPADL DataFrame, reproducing the reference pipeline (research 002 §1) for StatsBomb.
- CLI `spadlstream convert` (CSV/JSON) and `spadlstream --version`.
- Golden harness: the patched reference (research 002, "Implications") vs `from_kloppy` on downloaded matches.
- Project scaffolding: `pyproject.toml` (uv, hatchling), ruff, mypy `--strict`, pytest, GitHub Actions CI.

## Out of scope
Opta/Wyscout (v0.6), Atomic-SPADL, streaming conversion and stable keys (v0.2), Parquet output (v0.6, with the archiver), 360 data, PyPI release automation (separate chore before tagging v0.1), fixing quirks of the reference rules (see Decisions).

## Interface

### Library
```python
from kloppy import statsbomb
from spadlstream import spadl

dataset = statsbomb.load(event_data="7584.json", lineup_data="7584_lineups.json")
actions = spadl.from_kloppy(dataset, game_id=7584)


def from_kloppy(dataset: EventDataset, game_id: str | int | None = None) -> pd.DataFrame: ...
def add_names(
    actions: pd.DataFrame,
) -> pd.DataFrame: ...  # returns a copy with type/result/bodypart_name
```
- `game_id` defaults to `dataset.metadata.game_id` (StatsBomb leaves it `None`).
- **Columns** (this order): `game_id, original_event_id, action_id, period_id, time_seconds, team_id, player_id, start_x, start_y, end_x, end_y, type_id, result_id, bodypart_id`. Names and IDs as socceraction 1.5.3 `spadl.config`.
- **Dtypes:** `action_id, period_id, type_id, result_id, bodypart_id` int64; `time_seconds` and coordinates float64; `original_event_id, team_id, player_id` keep kloppy's values (strings for StatsBomb, `None` if absent); `game_id` as passed. These four are `object` columns on pandas 2 and 3 (pandas 3's default `str` dtype breaks the reference's dribble step, `shift(fill_value=0)`).
- **Coordinates:** metres, origin bottom-left, y bottom → top, 105 × 68, home team attacking left → right in **every** period (kloppy `STATIC_HOME_AWAY`, `CustomCoordinateSystem`, `standardized=True`). Not clipped (the reference doesn't clip).
- **Errors:** `TypeError` if `dataset` isn't a kloppy `EventDataset`. Providers other than StatsBomb: `UserWarning` ("not validated"), conversion still runs.
- **Logging:** `logging.getLogger("spadlstream.spadl")`; one DEBUG record per conversion with `game_id`, provider, event and action counts.

### CLI
```
spadlstream convert --provider statsbomb --events FILE --lineups FILE
                    [--game-id ID] [--format csv|json] [--out FILE]
spadlstream --version
```
- `--lineups` is required for StatsBomb (kloppy's `statsbomb.load` requires `lineup_data`).
- CSV: header row, columns as above. JSON: array of records (`orient="records"`), `None` → `null`.
- Data to stdout unless `--out`; logs to stderr. Exit codes 0 ok, 1 runtime error (e.g. unreadable file), 2 usage error.
- Built on `argparse` (stdlib; no extra dependency).

### Layout
```
src/spadlstream/
  __init__.py          __version__
  spadl/__init__.py    re-exports
  spadl/config.py      constants, name lists, *_df()
  spadl/kloppy.py      from_kloppy, per-event-type parsers
  spadl/base.py        _fix_clearances, _add_dribbles
  spadl/utils.py       add_names
  cli.py
tests/                 unit tests on synthetic kloppy events; golden tests (marked `golden`)
tools/golden/          reference runner with the two documented patches
```
Code ported from socceraction (MIT) keeps an attribution header; `NOTICE` already covers it.

### Dependencies
- Runtime: `kloppy>=3.17` (first version with `CustomCoordinateSystem`; verified in the 3.16.0 / 3.17.0 tags), `pandas>=2.0`. Python ≥ 3.10.
- Dev group: `ruff`, `mypy`, `pytest`, `pandas-stubs`.
- Golden reference: `tools/golden/reference.py` declares its own dependencies inline (PEP 723: `socceraction==1.5.3`, `multimethod==1.12`, `pandas==2.2.3`; Python 3.12) and runs in an isolated `uv run` environment with our kloppy version, because socceraction 1.5.3 caps `pandas<3`, `numpy<2`, `lxml<5` and Python < 3.13.
- CI matrix: Python 3.10 and 3.13; kloppy minimum (3.17.0) and latest.

## Acceptance criteria
- [x] `actiontypes`, `results`, `bodyparts`, `field_length`, `field_width` equal socceraction 1.5.3's `spadl.config` (test hard-codes the expected lists, so it runs without socceraction).
- [x] Each row of the mapping table in research 002 §1 has a parametrized test on a synthetic kloppy event (incl. set-piece variants, `None` pass result → dropped, own goal → bad_touch/owngoal, second yellow → red_card, goalkeeper override order).
- [x] `_parse_bodypart`: every qualifier branch and the default, tested.
- [x] End location: pass → receiver, carry → end, shot → result coordinates, else start, else `None`; tested per type.
- [x] Orientation: a home-team event in period 2 attacking the right goal ends with x > 52.5 (regression test for research 002 surprise D).
- [x] Stable sort by (game, period, time); `non_action` dropped; clearance end = next action's start; `action_id` = 0..n-1 after dribble insertion: synthetic tests per rule.
- [x] Output columns, order and dtypes as in Interface.
- [x] Non-`EventDataset` input → `TypeError`; non-StatsBomb provider → `UserWarning`.
- [x] CLI: synthetic fixture → CSV and JSON parse back to the same DataFrame; missing `--lineups` → exit 2; unreadable file → exit 1 with a message on stderr.
- [x] **Golden:** on the golden match set, `from_kloppy` equals the patched reference on the same kloppy version: same rows in the same order, ints and strings exact, floats ±1e-9 (`NaN` == `NaN`). Runs in CI for kloppy minimum and latest.
- [x] Golden data downloaded at test time into a cache outside the repo (`$XDG_CACHE_HOME/spadlstream`); tests skip when offline. No provider data or real-match output committed (NFR-11).
- [ ] `uv run ruff check`, `uv run ruff format --check`, `uv run mypy` (strict, `src/`), `uv run pytest` pass locally and in CI. *(Locally: yes, on 3.13 + kloppy 3.19.1 and 3.10 + kloppy 3.17.0. CI: not run yet, no GitHub remote.)*

## Edge cases
- Events without coordinates: start and end `None` → `NaN`, kept like the reference.
- Events without a player or team: `None`.
- Extra time (periods 3–4) and penalty shoot-outs (period 5): passed through; covered by the golden set.
- Empty dataset → empty DataFrame with the right columns and dtypes.
- Ties in `time_seconds`: original event order kept (stable sort).
- Synthetic dribbles have no provider event: `original_event_id` is `NaN`, as in the reference.

## Decisions (approved 2026-10-20)
1. **Reference = socceraction's kloppy converter with exactly two patches** (`CustomCoordinateSystem`, `STATIC_HOME_AWAY`), per ADR 0005. All other rules reproduced as-is, including the differences from the direct converter (research 002 surprise E) and bug C (#953). Rule fixes come later as separate specs with their own golden allowances. *Recommended:* zero-diff golden tests are the simplest proof of correctness.
2. **IDs stay as kloppy gives them** (strings for StatsBomb), matching the reference. Casting to int would match socceraction's *direct* converter but diverge from the reference. *Recommended:* keep strings; revisit if VAEP/xT code needs ints.
3. **Parquet dropped from v0.1** (needs `pyarrow`; FR-3 only asks for CSV/JSON). `API.md` updated to match.

## Delivery
~400 lines per PR, so in order: (1) scaffolding + CI + `config.py`; (2) `kloppy.py`/`base.py` + unit tests; (3) golden harness; (4) CLI. Each PR updates `STATUS.md`.

## Sources
- socceraction 1.5.3: `socceraction/spadl/kloppy.py`, `base.py`, `config.py`, `schema.py`, `utils.py` (installed package).
- kloppy 3.19.1: `kloppy/domain/models/common.py` (`CustomCoordinateSystem`, `Orientation.STATIC_HOME_AWAY`, `Metadata.game_id`), `kloppy/_providers/statsbomb.py` (`load` signature), StatsBomb deserializer (`team_id`/`player_id` as `str`). Tags v3.16.0 / v3.17.0 for the minimum version.
- Research 002 for the pipeline, mapping table and kloppy-version results.

## Golden match set
StatsBomb open data, chosen from the competition/match metadata (2026-10-20):
| Match | Why |
|---|---|
| 7584 | World Cup 2018, Belgium v Japan: research 002 baseline |
| 3869685 | World Cup 2022 final, Argentina v France: extra time, penalties (period 5), xy + shot fidelity v2 |
| 8656 | World Cup 2018 semi-final, Croatia v England: extra time, no penalties |
| 19820 | FA WSL 2018/19, Reading v Chelsea: shot fidelity v2 |
| 266310 | La Liga 2015/16, Deportivo v Barcelona 0–8: older data, many away-team goals |

All 5 match the reference on kloppy 3.17.0 and 3.19.1. No coordinate falls outside 0–105 × 0–68 on any of them, so no clipping is needed for now.

## Open questions
- Cause of the 0.3–0.7 m coordinate offsets and large end-location differences vs the direct converter (research 002 unknowns). Doesn't block: we match the kloppy-based reference, not the direct converter.
- Bug C: unchanged until socceraction#953 is answered or v0.1 ships.

## Changelog
- 2026-10-20: rewritten for Python + kloppy (ADR 0005) from research 002; replaces the Go draft.
- 2026-10-20: approved. PR 1 (scaffolding, CI, `config.py`) done; mypy runs per Python version because pandas-stubs ≥ 3 needs ≥ 3.11 typing.
- 2026-10-20: PR 2 (`from_kloppy`, `base.py`, `add_names`) done; ID columns pinned to `object` dtype for pandas 3.
- 2026-10-20: PR 3 (golden harness) done; golden match set chosen; the reference runs as a PEP 723 script instead of a `golden` dependency group. Callers should pass open files to kloppy (paths leak `ResourceWarning`s).
- 2026-10-20: PR 4 (CLI) done: `--game-id` digits → int; JSON via stdlib `json` (exact floats); closed stdout pipe exits 1 quietly.
