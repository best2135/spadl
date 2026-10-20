"""SPADL constants: pitch size and the action type, result and bodypart names.

A name's position in its list is its ID. Ported from socceraction 1.5.3
(``socceraction/spadl/config.py``), Copyright (c) 2019 KU Leuven Machine
Learning Research Group, MIT License. The lists must stay identical to
socceraction's so existing VAEP/xT code keeps working.
"""

import pandas as pd

field_length: float = 105.0  # unit: meters
field_width: float = 68.0  # unit: meters

bodyparts: list[str] = ["foot", "head", "other", "head/other", "foot_left", "foot_right"]
results: list[str] = [
    "fail",
    "success",
    "offside",
    "owngoal",
    "yellow_card",
    "red_card",
]
actiontypes: list[str] = [
    "pass",
    "cross",
    "throw_in",
    "freekick_crossed",
    "freekick_short",
    "corner_crossed",
    "corner_short",
    "take_on",
    "foul",
    "tackle",
    "interception",
    "shot",
    "shot_penalty",
    "shot_freekick",
    "keeper_save",
    "keeper_claim",
    "keeper_punch",
    "keeper_pick_up",
    "clearance",
    "bad_touch",
    "non_action",
    "dribble",
    "goalkick",
]


def actiontypes_df() -> pd.DataFrame:
    """Return the ``type_id`` and ``type_name`` of each SPADL action type."""
    return pd.DataFrame(list(enumerate(actiontypes)), columns=["type_id", "type_name"])


def results_df() -> pd.DataFrame:
    """Return the ``result_id`` and ``result_name`` of each SPADL result."""
    return pd.DataFrame(list(enumerate(results)), columns=["result_id", "result_name"])


def bodyparts_df() -> pd.DataFrame:
    """Return the ``bodypart_id`` and ``bodypart_name`` of each SPADL bodypart."""
    return pd.DataFrame(list(enumerate(bodyparts)), columns=["bodypart_id", "bodypart_name"])
