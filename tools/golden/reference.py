# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["socceraction==1.5.3", "multimethod==1.12", "pandas==2.2.3"]
# ///
"""Golden reference: socceraction 1.5.3's kloppy converter with the two fixes from research 002.

Run in its own environment, with the same kloppy version as spadlstream (the test passes it):

    uv run --no-project --with kloppy==X tools/golden/reference.py EVENTS LINEUPS GAME_ID OUT.csv

Patches (nothing else is changed):
1. ``_SoccerActionCoordinateSystem`` -> kloppy ``CustomCoordinateSystem`` (the subclass breaks on
   kloppy >= 3.17).
2. ``Orientation.HOME_AWAY`` -> ``STATIC_HOME_AWAY`` inside the converter (``HOME_AWAY`` mirrors
   second halves).
"""

import sys
import types
import warnings

import socceraction
from kloppy import statsbomb
from kloppy.domain import (
    CustomCoordinateSystem,
    Dimension,
    MetricPitchDimensions,
    Orientation,
    Origin,
    VerticalOrientation,
)
from socceraction.spadl import config
from socceraction.spadl import kloppy as reference

assert socceraction.__version__ == "1.5.3", socceraction.__version__


def _coordinate_system(pitch_length: float, pitch_width: float) -> CustomCoordinateSystem:
    return CustomCoordinateSystem(
        origin=Origin.BOTTOM_LEFT,
        vertical_orientation=VerticalOrientation.BOTTOM_TO_TOP,
        pitch_dimensions=MetricPitchDimensions(
            x_dim=Dimension(0, config.field_length),
            y_dim=Dimension(0, config.field_width),
            pitch_length=pitch_length,
            pitch_width=pitch_width,
            standardized=True,
        ),
    )


reference._SoccerActionCoordinateSystem = _coordinate_system  # patch 1
reference.Orientation = types.SimpleNamespace(HOME_AWAY=Orientation.STATIC_HOME_AWAY)  # patch 2


def main(events: str, lineups: str, game_id: str, out: str) -> None:
    warnings.simplefilter("ignore")  # socceraction/pandas deprecation noise
    dataset = statsbomb.load(event_data=events, lineup_data=lineups)
    actions = reference.convert_to_actions(dataset, game_id=int(game_id))
    actions.to_csv(out, index=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
