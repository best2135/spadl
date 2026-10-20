"""Helpers for SPADL DataFrames."""

import pandas as pd

from . import config


def add_names(actions: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``actions`` with ``type_name``, ``result_name`` and ``bodypart_name``.

    Existing name columns are replaced; the index is kept.
    """
    return (
        actions.drop(columns=["type_name", "result_name", "bodypart_name"], errors="ignore")
        .merge(config.actiontypes_df(), how="left")
        .merge(config.results_df(), how="left")
        .merge(config.bodyparts_df(), how="left")
        .set_index(actions.index)
    )


def play_left_to_right(actions: pd.DataFrame, home_team_id: object) -> pd.DataFrame:
    """Return a copy where every action attacks left to right for the team performing it.

    Our SPADL has the home team attacking left to right (spec 001), so the away team's
    coordinates are mirrored. Same as socceraction's ``play_left_to_right``.
    """
    ltr = actions.copy()
    away = actions.team_id != home_team_id
    for column in ("start_x", "end_x"):
        ltr.loc[away, column] = config.field_length - actions.loc[away, column]
    for column in ("start_y", "end_y"):
        ltr.loc[away, column] = config.field_width - actions.loc[away, column]
    return ltr
