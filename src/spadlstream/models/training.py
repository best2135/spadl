"""Train, evaluate and gate xT models on StatsBomb open data (spec 004).

Evaluation (research 004 §4): the start cell's xT predicts "the acting team scores within its
next 10 actions (same game and period)"; Brier score against a constant-rate baseline from the
training set; skill = 1 - Brier / Brier_constant.
"""

import concurrent.futures
import dataclasses
import json
import logging
import os
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
from kloppy import statsbomb
from kloppy.domain import Ground

from .. import __version__
from ..spadl import config, from_kloppy, play_left_to_right
from . import xt

logger = logging.getLogger(__name__)

OPEN_DATA = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
SOURCE = "StatsBomb open data (https://github.com/statsbomb/open-data)"
HORIZON = 10  # actions
_SHOTS = [config.actiontypes.index(t) for t in ("shot", "shot_penalty", "shot_freekick")]
_SUCCESS = config.results.index("success")
_OWNGOAL = config.results.index("owngoal")


def cache_dir() -> Path:
    """Where downloads go: ``$XDG_CACHE_HOME/spadlstream`` or ``~/.cache/spadlstream``."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "spadlstream"


def download(relative: str) -> Path:
    """Fetch ``data/<relative>`` from StatsBomb open data into the cache (once)."""
    path = cache_dir() / "statsbomb" / relative
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"{OPEN_DATA}/{relative}", timeout=60) as response:
            data = response.read()
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    return path


def matches(competition: str) -> list[dict[str, Any]]:
    """Match metadata for ``competition_id/season_id`` (e.g. ``43/3``)."""
    result: list[dict[str, Any]] = json.loads(download(f"matches/{competition}.json").read_text())
    return result


def match_actions(match_id: int) -> pd.DataFrame:
    """One match as SPADL, every action attacking left to right for its team."""
    events, lineups = download(f"events/{match_id}.json"), download(f"lineups/{match_id}.json")
    with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
        dataset = statsbomb.load(event_data=event_data, lineup_data=lineup_data)
    home = next(t.team_id for t in dataset.metadata.teams if t.ground == Ground.HOME)
    return play_left_to_right(from_kloppy(dataset, game_id=match_id), home)


def competition_actions(competitions: list[str], jobs: int = 1) -> pd.DataFrame:
    """All matches of the given competitions, converted (in parallel with ``jobs`` > 1)."""
    ids = [m["match_id"] for c in competitions for m in matches(c)]
    logger.info("converting %d matches from %s", len(ids), ", ".join(competitions))
    if jobs > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            frames = list(pool.map(match_actions, ids))
    else:
        frames = [match_actions(i) for i in ids]
    return pd.concat(frames, ignore_index=True)


def describe(competitions: list[str]) -> list[dict[str, Any]]:
    """Names and match counts for the model card."""
    out = []
    for c in competitions:
        ms = matches(c)
        first = ms[0] if ms else {}
        out.append(
            {
                "id": c,
                "name": f"{first.get('competition', {}).get('competition_name', '?')} "
                f"{first.get('season', {}).get('season_name', '?')}",
                "matches": len(ms),
            }
        )
    return out


def scores_within(actions: pd.DataFrame, horizon: int = HORIZON) -> npt.NDArray[np.bool_]:
    """Whether the acting team scores within its next ``horizon`` actions (this one included),
    in the same game and period. Own goals count for the other team."""
    a = actions.reset_index(drop=True).assign(
        _goal=lambda d: d.type_id.isin(_SHOTS) & (d.result_id == _SUCCESS),
        _own=lambda d: d.result_id == _OWNGOAL,
    )
    groups = a.groupby(["game_id", "period_id"], sort=False)[["team_id", "_goal", "_own"]]
    label = np.zeros(len(a), dtype=bool)
    for offset in range(horizon):
        ahead = groups.shift(-offset)
        same_team = ahead.team_id.eq(a.team_id)
        other_team = ahead.team_id.notna() & ~same_team
        label |= (ahead._goal.eq(True) & same_team | ahead._own.eq(True) & other_team).to_numpy()
    return label


def _located(actions: pd.DataFrame) -> pd.DataFrame:
    return actions[actions.start_x.notna() & actions.start_y.notna()].reset_index(drop=True)


def evaluate(model: xt.XTModel, heldout: pd.DataFrame, baseline: float) -> dict[str, Any]:
    """Brier score and skill of ``model`` on ``heldout`` (actions with a location)."""
    a = _located(heldout)
    label = scores_within(a)
    rows, cols = xt.cell(a.start_x, a.start_y, model.l, model.w)
    predicted = model.grid[rows, cols]
    brier = float(np.mean((predicted - label) ** 2))
    brier_constant = float(np.mean((baseline - label) ** 2))
    return {
        "label": f"acting team scores within {HORIZON} actions",
        "actions": len(a),
        "goal_rate": float(label.mean()),
        "brier": brier,
        "brier_constant": brier_constant,
        "skill": 1 - brier / brier_constant if brier_constant else float("nan"),
    }


@dataclasses.dataclass
class TrainingResult:
    model: xt.XTModel
    metrics: dict[str, Any]
    passed: bool
    reason: str


def train(
    train_on: list[str],
    heldout: str,
    current: xt.XTModel | None = None,
    min_skill: float = 0.0,
    margin: float = 0.005,
    refit_with_heldout: bool = False,
    jobs: int = 1,
) -> TrainingResult:
    """Fit on ``train_on``, evaluate on ``heldout``, apply the gate (spec 004)."""
    train_actions = competition_actions(train_on, jobs)
    heldout_actions = competition_actions([heldout], jobs)
    model = xt.fit(_located(train_actions))
    baseline = float(scores_within(_located(train_actions)).mean())
    metrics = {"heldout": heldout, **evaluate(model, heldout_actions, baseline)}
    if current is not None:
        metrics["current_skill"] = evaluate(current, heldout_actions, baseline)["skill"]

    passed, reason = True, f"skill {metrics['skill']:+.4f} on {heldout}"
    if not metrics["skill"] > min_skill:  # also rejects NaN (undefined skill)
        passed, reason = (
            False,
            f"skill {metrics['skill']:+.4f} not above min-skill {min_skill:+.4f}",
        )
    elif current is not None and metrics["skill"] < metrics["current_skill"] - margin:
        passed = False
        reason = (
            f"skill {metrics['skill']:+.4f} is worse than the current model's "
            f"{metrics['current_skill']:+.4f} by more than {margin}"
        )

    fitted_on = list(train_on)
    if passed and refit_with_heldout:
        model = xt.fit(_located(pd.concat([train_actions, heldout_actions], ignore_index=True)))
        fitted_on.append(heldout)
    trained_on = {
        "source": SOURCE,
        "competitions": describe(fitted_on),
        "matches": sum(c["matches"] for c in describe(fitted_on)),
        "gate_trained_on": list(train_on),
    }
    model = dataclasses.replace(model, trained_on=trained_on, metrics=metrics)
    return TrainingResult(model=model, metrics=metrics, passed=passed, reason=reason)


def model_card(model: xt.XTModel, command: str) -> str:
    """Markdown model card for an xT model file."""
    t, m = model.trained_on, model.metrics
    competitions = "\n".join(
        f"- {c['name']} (`{c['id']}`, {c['matches']} matches)" for c in t.get("competitions", [])
    )
    return f"""# xT model card (`{model.version}`)

Expected threat (Singh 2019) value surface, {model.l} x {model.w} cells, for SPADL actions
attacking left to right. Ported from socceraction 1.5.3 (MIT); trained with spadlstream
{__version__}.

## Data
{t.get("source", "?")}. Data provided by StatsBomb.
{competitions}

The grid is a statistic derived from StatsBomb open data and is subject to the StatsBomb
Public Data User Agreement: non-commercial use; credit StatsBomb in published analysis.

## Evaluation (gate run)
Trained on {", ".join(f"`{c}`" for c in t.get("gate_trained_on", []))}; evaluated on the
held-out `{m.get("heldout")}`: start-cell xT as a prediction of "{m.get("label")}".

| Actions | Goal rate | Brier (xT) | Brier (constant) | Skill |
|---|---|---|---|---|
| {m.get("actions")} | {m.get("goal_rate", 0):.4f} | {m.get("brier", 0):.5f} | \
{m.get("brier_constant", 0):.5f} | {m.get("skill", 0):+.4f} |

## Intended use and limits
Valuing successful passes, crosses and dribbles (end cell minus start cell) in live and
offline analysis. xT only knows ball location: no pressure, players or game state. Values
reflect the competitions above and may not transfer to other levels of play.

## Reproduce
```
{command}
```
"""
