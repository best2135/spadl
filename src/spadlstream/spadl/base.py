"""Post-processing shared by SPADL converters: clearance end locations and synthetic dribbles.

Ported from socceraction 1.5.3 (``socceraction/spadl/base.py``), Copyright (c) 2019 KU Leuven
Machine Learning Research Group, MIT License. Same operations as upstream so
output equals the reference, including socceraction#953 (``not_headed_shot``, spec 001).
"""

from typing import Any

import pandas as pd

from . import config

min_dribble_length: float = 3.0
max_dribble_length: float = 60.0
max_dribble_duration: float = 10.0


def _fix_clearances(actions: pd.DataFrame) -> pd.DataFrame:
    """Set each clearance's end to the next action's start (the last action keeps its own)."""
    next_actions = actions.shift(-1)
    next_actions[-1:] = actions[-1:]
    clearance_idx = actions.type_id == config.actiontypes.index("clearance")
    actions.loc[clearance_idx, "end_x"] = next_actions[clearance_idx].start_x.values
    actions.loc[clearance_idx, "end_y"] = next_actions[clearance_idx].start_y.values
    return actions


def _add_dribbles(actions: pd.DataFrame) -> pd.DataFrame:
    """Insert a dribble wherever the ball moved between two consecutive same-team actions.

    Needs ``action_id`` numbered 0..n-1; renumbers it after insertion. ID columns must have
    ``object`` dtype: ``shift(fill_value=0)`` fails on pandas 3's ``str`` dtype.
    """
    next_actions = actions.shift(-1, fill_value=0)
    dribble_idx = _dribble_mask(actions, next_actions)
    prev = actions[dribble_idx]
    nex = next_actions[dribble_idx]
    dribbles = pd.DataFrame({**_dribble(prev, nex), "action_id": prev.action_id + 0.1})

    actions = pd.concat([actions, dribbles], ignore_index=True, sort=False)
    actions = actions.sort_values(["game_id", "period_id", "action_id"]).reset_index(drop=True)
    actions["action_id"] = range(len(actions))
    return actions


# The two functions below hold the dribble rule for both converters: they work element-wise
# on DataFrames (batch) and on single actions with the same attributes (streaming).


def _dribble_mask(actions: Any, next_actions: Any) -> Any:
    """Whether a dribble belongs between each action and the next one."""
    same_team = actions.team_id == next_actions.team_id
    not_offensive_foul = same_team & (next_actions.type_id != config.actiontypes.index("foul"))
    # socceraction#953: excludes every shot and every headed action, not just headed shots.
    not_headed_shot = (next_actions.type_id != config.actiontypes.index("shot")) & (
        next_actions.bodypart_id != config.bodyparts.index("head")
    )

    dx = actions.end_x - next_actions.start_x
    dy = actions.end_y - next_actions.start_y
    far_enough = dx**2 + dy**2 >= min_dribble_length**2
    not_too_far = dx**2 + dy**2 <= max_dribble_length**2

    dt = next_actions.time_seconds - actions.time_seconds
    same_phase = dt < max_dribble_duration
    same_period = actions.period_id == next_actions.period_id

    return (
        same_team
        & far_enough
        & not_too_far
        & same_phase
        & same_period
        & not_offensive_foul
        & not_headed_shot
    )


def _dribble(prev: Any, nex: Any) -> dict[str, Any]:
    """The dribble's fields, from the action before it and the action after it."""
    return {
        "game_id": nex.game_id,
        "period_id": nex.period_id,
        "time_seconds": (prev.time_seconds + nex.time_seconds) / 2,
        "team_id": nex.team_id,
        "player_id": nex.player_id,
        "start_x": prev.end_x,
        "start_y": prev.end_y,
        "end_x": nex.start_x,
        "end_y": nex.start_y,
        "bodypart_id": config.bodyparts.index("foot"),
        "type_id": config.actiontypes.index("dribble"),
        "result_id": config.results.index("success"),
    }
