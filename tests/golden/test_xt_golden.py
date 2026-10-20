"""Golden test (spec 004): the xT port equals socceraction's ``ExpectedThreat`` on real data."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from kloppy import statsbomb
from kloppy.domain import Ground

from spadlstream import spadl
from spadlstream.models import xt

from .test_golden import GOLDEN_MATCHES, _download, _run_reference

pytestmark = pytest.mark.golden

XT_REFERENCE = Path(__file__).parents[2] / "tools" / "golden" / "xt_reference.py"


def golden_actions_ltr() -> pd.DataFrame:
    frames = []
    for match_id in GOLDEN_MATCHES:
        events, lineups = _download("events", match_id), _download("lineups", match_id)
        with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
            dataset = statsbomb.load(event_data=event_data, lineup_data=lineup_data)
        home = next(t.team_id for t in dataset.metadata.teams if t.ground == Ground.HOME)
        frames.append(spadl.play_left_to_right(spadl.from_kloppy(dataset, game_id=match_id), home))
    return pd.concat(frames, ignore_index=True)


def test_xt_equals_socceraction(tmp_path: Path) -> None:
    actions = golden_actions_ltr()
    actions_csv, out = tmp_path / "actions.csv", tmp_path / "reference.json"
    actions.to_csv(actions_csv, index=False)
    _run_reference(XT_REFERENCE, [str(actions_csv), str(out)])
    reference = json.loads(out.read_text())

    model = xt.fit(actions)
    np.testing.assert_allclose(model.grid, reference["grid"], rtol=0, atol=1e-12)
    expected = np.array([np.nan if v is None else v for v in reference["ratings"]])
    np.testing.assert_allclose(
        xt.rate(model, actions), expected, rtol=0, atol=1e-12, equal_nan=True
    )
    assert np.isfinite(expected).sum() > 5000  # the comparison covers real ratings
