"""xT port (spec 004): grid conventions, fit inputs, rating, model files."""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from spadlstream import spadl
from spadlstream.models import xt

T = {name: i for i, name in enumerate(spadl.actiontypes)}
R = {name: i for i, name in enumerate(spadl.results)}


def actions(
    rows: list[tuple[str, str, float, float, float, float]], team: str = "h"
) -> pd.DataFrame:
    """rows: (type, result, start_x, start_y, end_x, end_y)."""
    return pd.DataFrame(
        [
            {"game_id": 1, "period_id": 1, "time_seconds": float(i), "team_id": team,
             "type_id": T[t], "result_id": R[r], "bodypart_id": 0,
             "start_x": sx, "start_y": sy, "end_x": ex, "end_y": ey}
            for i, (t, r, sx, sy, ex, ey) in enumerate(rows)
        ]
    )  # fmt: skip


@pytest.mark.parametrize(
    ("x", "y", "cell"),
    [
        (0.0, 68.0, (0, 0)),  # top-left (row 0 is high y), y clipped into the grid
        (0.0, 0.0, (11, 0)),  # bottom-left
        (105.0, 0.0, (11, 15)),  # x clipped into the last column
        (104.9, 67.9, (0, 15)),
        (52.5, 34.0, (5, 8)),
        (6.56, 5.666666, (11, 0)),  # just below one cell's length and height
        (6.5625, 5.6666667, (10, 1)),
    ],
)
def test_cell(x: float, y: float, cell: tuple[int, int]) -> None:
    row, col = xt.cell(np.array([x]), np.array([y]))
    assert (int(row[0]), int(col[0])) == cell


def test_fit_on_tiny_pitch_story() -> None:
    # From the cell at (100, 34), shots always score; a successful pass there from (20, 34)
    # gives that start cell value through the transition.
    rows = [("shot", "success", 100, 34, 105, 34)] * 2
    rows += [("pass", "success", 20, 34, 100, 34), ("pass", "fail", 20, 34, 100, 34)]
    model = xt.fit(actions(rows))
    goal_row, goal_col = (int(v[0]) for v in xt.cell(np.array([100.0]), np.array([34.0])))
    start_row, start_col = (int(v[0]) for v in xt.cell(np.array([20.0]), np.array([34.0])))
    assert model.grid[goal_row, goal_col] == pytest.approx(1.0)
    # p_move = 1 at the start cell; half its moves succeed into a cell worth 1.0
    assert model.grid[start_row, start_col] == pytest.approx(0.5)
    assert model.grid.shape == (12, 16)
    assert np.count_nonzero(model.grid) == 2


def test_penalties_and_freekick_shots_do_not_count_as_shots() -> None:
    rows = [
        ("shot_penalty", "success", 94, 34, 105, 34),
        ("shot_freekick", "success", 80, 34, 105, 34),
    ]
    assert not xt.fit(actions(rows)).grid.any()


def test_actions_without_coordinates_are_ignored() -> None:
    rows = [("shot", "success", 100, 34, 105, 34), ("shot", "fail", math.nan, math.nan, 0, 0)]
    model = xt.fit(actions(rows))
    assert model.grid.max() == pytest.approx(1.0)


def test_rate_only_successful_moves() -> None:
    model = xt.XTModel(grid=np.arange(12 * 16, dtype=float).reshape(12, 16) / 1000)
    a = actions([
        ("pass", "success", 1, 1, 104, 1),
        ("cross", "success", 1, 1, 1, 67),
        ("dribble", "success", 52, 34, 52, 34),
        ("pass", "fail", 1, 1, 104, 1),
        ("shot", "success", 100, 34, 105, 34),
        ("take_on", "success", 1, 1, 104, 1),
    ])  # fmt: skip
    values = xt.rate(model, a)
    assert values[0] == pytest.approx(model.grid[11, 15] - model.grid[11, 0])
    assert values[1] == pytest.approx(model.grid[0, 0] - model.grid[11, 0])
    assert values[2] == 0
    assert np.isnan(values[3:]).all()


def test_save_load_round_trip(tmp_path: Path) -> None:
    model = xt.fit(actions([("shot", "success", 100, 34, 105, 34)]))
    path = tmp_path / "xt_grid.json"
    xt.save(model, path, trained_on={"matches": 1}, metrics={"skill": 0.1})
    loaded = xt.load(path)
    np.testing.assert_array_equal(loaded.grid, model.grid)
    assert (loaded.l, loaded.w, loaded.version) == (16, 12, "xt-1")
    assert loaded.trained_on == {"matches": 1} and loaded.metrics == {"skill": 0.1}


def test_load_rejects_wrong_shape(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"version": "xt-1", "l": 16, "w": 12, "grid": [[0.0] * 16] * 11}))
    with pytest.raises(ValueError, match="shape"):
        xt.load(path)


def test_shipped_grid_loads() -> None:
    model = xt.load()
    assert model.grid.shape == (12, 16)
    assert 0 < model.grid.max() < 1
    assert "StatsBomb" in model.trained_on["source"]


def test_play_left_to_right() -> None:
    a = actions([("pass", "success", 10, 20, 30, 40)], team="a")
    both = pd.concat([a, a.assign(team_id="h")], ignore_index=True)
    ltr = spadl.play_left_to_right(both, home_team_id="h")
    assert ltr.loc[0, ["start_x", "start_y", "end_x", "end_y"]].tolist() == [95, 48, 75, 28]
    assert ltr.loc[1, ["start_x", "start_y", "end_x", "end_y"]].tolist() == [10, 20, 30, 40]
    assert both.loc[0, "start_x"] == 10  # input unchanged
