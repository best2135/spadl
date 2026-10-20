"""SPADL definitions and the kloppy → SPADL converter, compatible with socceraction's IDs."""

from .config import (
    actiontypes,
    actiontypes_df,
    bodyparts,
    bodyparts_df,
    field_length,
    field_width,
    results,
    results_df,
)
from .kloppy import from_kloppy
from .utils import add_names

__all__ = [
    "actiontypes",
    "actiontypes_df",
    "add_names",
    "bodyparts",
    "bodyparts_df",
    "field_length",
    "field_width",
    "from_kloppy",
    "results",
    "results_df",
]
