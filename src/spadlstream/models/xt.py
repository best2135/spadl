"""Expected threat (xT), ported from socceraction 1.5.3 (spec 004).

Ported from ``socceraction/xthreat.py``, Copyright (c) 2019 KU Leuven Machine Learning
Research Group, MIT License. Same inputs, grid convention and stopping rule; the solve's four
nested loops are one matrix product (equal to 1e-17, research 004 §3). Actions must attack
left to right for the acting team (``spadl.play_left_to_right``).
"""

import dataclasses
import json
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from ..spadl import config

L = 16  # cells along x
W = 12  # cells along y
VERSION = "xt-1"
_MOVES = [config.actiontypes.index(t) for t in ("pass", "cross", "dribble")]
_SHOT = config.actiontypes.index("shot")
_SUCCESS = config.results.index("success")
_MAX_ITERATIONS = 10_000

Grid = npt.NDArray[np.float64]


@dataclasses.dataclass(frozen=True)
class XTModel:
    """An xT value surface: ``grid[row, col]``, row 0 at the top (high y), col 0 at x = 0."""

    grid: Grid
    version: str = VERSION
    trained_on: dict[str, Any] = dataclasses.field(default_factory=dict)
    metrics: dict[str, Any] = dataclasses.field(default_factory=dict)

    @property
    def w(self) -> int:
        return int(self.grid.shape[0])

    @property
    def l(self) -> int:  # noqa: E743  # socceraction's name for the x dimension
        return int(self.grid.shape[1])


def cell(
    x: npt.ArrayLike, y: npt.ArrayLike, nx: int = L, ny: int = W
) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64]]:
    """Grid (row, col) of each location, clipped into the grid (socceraction's indexing)."""
    col = (np.asarray(x, dtype=float) / config.field_length * nx).astype("int64").clip(0, nx - 1)
    yj = (np.asarray(y, dtype=float) / config.field_width * ny).astype("int64").clip(0, ny - 1)
    return (ny - 1) - yj, col


def fit(actions: pd.DataFrame, nx: int = L, ny: int = W, eps: float = 1e-5) -> XTModel:
    """Fit xT on left-to-right SPADL actions (``nx`` x ``ny`` cells, socceraction's l and w)."""
    located = actions[actions.start_x.notna() & actions.start_y.notna()]
    shots = located[located.type_id == _SHOT]
    goals = shots[shots.result_id == _SUCCESS]
    moves = located[located.type_id.isin(_MOVES)]

    shot_n, goal_n, move_n = (_count(a, nx, ny) for a in (shots, goals, moves))
    p_score = _safe_divide(goal_n, shot_n)
    p_shot = _safe_divide(shot_n, move_n + shot_n)
    p_move = _safe_divide(move_n, move_n + shot_n)

    # When moving from cell i, the probability of a successful move ending in cell j.
    successful = moves[(moves.result_id == _SUCCESS) & moves.end_x.notna() & moves.end_y.notna()]
    start = _flat(moves.start_x, moves.start_y, nx, ny)
    transitions: Grid = np.zeros((ny * nx, ny * nx))
    np.add.at(
        transitions,
        (_flat(successful.start_x, successful.start_y, nx, ny),
         _flat(successful.end_x, successful.end_y, nx, ny)),
        1.0,
    )  # fmt: skip
    start_n = np.bincount(start, minlength=ny * nx)[:, None]
    transitions = _safe_divide(transitions, np.broadcast_to(start_n, transitions.shape))

    shoot_payoff = p_score * p_shot
    grid: Grid = np.zeros((ny, nx))
    for _ in range(_MAX_ITERATIONS):
        new = shoot_payoff + p_move * (transitions @ grid.ravel()).reshape(ny, nx)
        diff, grid = new - grid, new
        if not np.any(diff > eps):
            return XTModel(grid=grid)
    raise RuntimeError(f"xT did not converge in {_MAX_ITERATIONS} iterations")


def rate(model: XTModel, actions: pd.DataFrame) -> npt.NDArray[np.float64]:
    """xT of each action: end cell minus start cell for successful passes, crosses and
    dribbles; ``NaN`` for every other action."""
    values = np.full(len(actions), np.nan)
    rated = (
        actions.type_id.isin(_MOVES).to_numpy()
        & (actions.result_id == _SUCCESS).to_numpy()
        & actions[["start_x", "start_y", "end_x", "end_y"]].notna().all(axis=1).to_numpy()
    )
    moves = actions[rated]
    start = cell(moves.start_x, moves.start_y, model.l, model.w)
    end = cell(moves.end_x, moves.end_y, model.l, model.w)
    values[rated] = model.grid[end] - model.grid[start]
    return values


def save(
    model: XTModel,
    path: str | Path,
    trained_on: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    **extra: Any,
) -> None:
    """Write the model file (``docs/API.md`` §6)."""
    data = {
        "version": model.version,
        "l": model.l,
        "w": model.w,
        "grid": model.grid.tolist(),
        "trained_on": model.trained_on if trained_on is None else trained_on,
        "metrics": model.metrics if metrics is None else metrics,
        **extra,
    }
    Path(path).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def load(path: str | Path | None = None) -> XTModel:
    """Load a model file; without ``path``, the grid shipped with spadlstream."""
    if path is None:
        text = resources.files(__package__).joinpath("data/xt_grid.json").read_text("utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    data = json.loads(text)
    grid = np.asarray(data["grid"], dtype=float)
    if grid.shape != (data["w"], data["l"]):
        raise ValueError(f"grid shape {grid.shape} doesn't match w={data['w']}, l={data['l']}")
    return XTModel(
        grid=grid,
        version=data["version"],
        trained_on=data.get("trained_on", {}),
        metrics=data.get("metrics", {}),
    )


def _flat(x: pd.Series, y: pd.Series, nx: int, ny: int) -> npt.NDArray[np.int64]:
    row, col = cell(x, y, nx, ny)
    return row * nx + col


def _count(actions: pd.DataFrame, nx: int, ny: int) -> npt.NDArray[np.int64]:
    counts = np.bincount(_flat(actions.start_x, actions.start_y, nx, ny), minlength=nx * ny)
    return counts.reshape(ny, nx)


def _safe_divide(a: npt.ArrayLike, b: npt.ArrayLike) -> Grid:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    out: Grid = np.divide(a, b, out=np.zeros_like(a), where=b != 0)
    return out
