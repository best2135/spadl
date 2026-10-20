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
