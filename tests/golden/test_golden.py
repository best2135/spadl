"""Golden tests: ``from_kloppy`` equals the patched socceraction reference (spec 001, NFR-1).

StatsBomb open data is downloaded into a cache outside the repo and never committed
(NFR-11). Tests skip when offline or when ``uv`` is unavailable.
"""

import hashlib
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import kloppy
import numpy as np
import pandas as pd
import pytest
from kloppy import statsbomb

from spadlstream import cli, spadl

pytestmark = pytest.mark.golden

GOLDEN_MATCHES = {
    7584: "World Cup 2018, Belgium v Japan (research 002 baseline)",
    3869685: "World Cup 2022 final, Argentina v France: extra time, penalties, high fidelity",
    8656: "World Cup 2018 semi-final, Croatia v England: extra time",
    19820: "FA WSL 2018/19, Reading v Chelsea: high-fidelity shots",
    266310: "La Liga 2015/16, Deportivo v Barcelona 0-8: older data, away goals",
}
OPEN_DATA = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
REFERENCE = Path(__file__).parents[2] / "tools" / "golden" / "reference.py"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "spadlstream"

INT_COLUMNS = ["game_id", "action_id", "period_id", "type_id", "result_id", "bodypart_id"]
FLOAT_COLUMNS = ["time_seconds", "start_x", "start_y", "end_x", "end_y"]
ID_COLUMNS = ["original_event_id", "team_id", "player_id"]


def _download(kind: str, match_id: int) -> Path:
    path = CACHE / "statsbomb" / kind / f"{match_id}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(f"{OPEN_DATA}/{kind}/{match_id}.json", timeout=60) as r:
                data = r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            pytest.skip(f"StatsBomb open data unavailable: {e}")
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    return path


def _run_reference(script: Path, args: list[str], *extra_with: str) -> None:
    """Run a socceraction reference script in an isolated uv environment."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is needed to run the socceraction reference")
    # The reference needs Python < 3.13 (socceraction 1.5.3); ignore this run's interpreter.
    skip = ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PYTHON")
    env = {k: v for k, v in os.environ.items() if k not in skip}
    with_args = [arg for pkg in extra_with for arg in ("--with", pkg)]
    subprocess.run(
        [uv, "run", "--quiet", "--no-project", "--python", "3.12", *with_args, str(script), *args],
        check=True,
        env=env,
    )


def _reference(match_id: int, events: Path, lineups: Path) -> pd.DataFrame:
    script_hash = hashlib.sha256(REFERENCE.read_bytes()).hexdigest()[:12]
    out = CACHE / "golden" / f"{match_id}-kloppy{kloppy.__version__}-{script_hash}.csv"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part")
        _run_reference(
            REFERENCE,
            [str(events), str(lineups), str(match_id), str(tmp)],
            f"kloppy=={kloppy.__version__}",
        )
        tmp.replace(out)
    return pd.read_csv(out, dtype=dict.fromkeys(ID_COLUMNS, object))


def _ids(column: pd.Series) -> list[str | None]:
    return [None if pd.isna(v) else str(v) for v in column]


@pytest.mark.parametrize("match_id", list(GOLDEN_MATCHES), ids=[str(m) for m in GOLDEN_MATCHES])
def test_matches_reference(match_id: int) -> None:
    events, lineups = _download("events", match_id), _download("lineups", match_id)
    expected = _reference(match_id, events, lineups)

    # Open the files ourselves: given paths, kloppy leaves its streams unclosed (ResourceWarning).
    with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
        dataset = statsbomb.load(event_data=event_data, lineup_data=lineup_data)
    actual = spadl.from_kloppy(dataset, game_id=match_id)

    assert len(actual) == len(expected)
    for column in INT_COLUMNS:
        np.testing.assert_array_equal(actual[column], expected[column], err_msg=column)
    for column in FLOAT_COLUMNS:
        np.testing.assert_allclose(
            actual[column], expected[column], rtol=0, atol=1e-9, equal_nan=True, err_msg=column
        )
    for column in ID_COLUMNS:
        assert _ids(actual[column]) == _ids(expected[column]), column


def test_cli_end_to_end(tmp_path: Path) -> None:
    """``spadlstream convert`` on a real match writes the same actions as ``from_kloppy``."""
    match_id = 7584
    events, lineups = _download("events", match_id), _download("lineups", match_id)
    out = tmp_path / "actions.csv"
    argv = ["convert", "--provider", "statsbomb", "--events", str(events), "--lineups",
            str(lineups), "--game-id", str(match_id), "--out", str(out)]  # fmt: skip
    assert cli.main(argv) == 0

    with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
        dataset = statsbomb.load(event_data=event_data, lineup_data=lineup_data)
    expected = spadl.from_kloppy(dataset, game_id=match_id)
    actual = pd.read_csv(out, dtype=dict.fromkeys(ID_COLUMNS, object))
    assert list(actual.columns) == list(expected.columns)
    for column in INT_COLUMNS:
        np.testing.assert_array_equal(actual[column], expected[column], err_msg=column)
    for column in FLOAT_COLUMNS:
        np.testing.assert_allclose(actual[column], expected[column], rtol=0, atol=1e-9,
                                   equal_nan=True, err_msg=column)  # fmt: skip
    for column in ID_COLUMNS:
        assert _ids(actual[column]) == _ids(expected[column]), column


@pytest.mark.parametrize("match_id", list(GOLDEN_MATCHES), ids=[str(m) for m in GOLDEN_MATCHES])
def test_streaming_equals_batch(match_id: int) -> None:
    """Spec 002: event-by-event conversion is identical to ``from_kloppy`` (FR-6)."""
    events, lineups = _download("events", match_id), _download("lineups", match_id)
    with events.open("rb") as event_data, lineups.open("rb") as lineup_data:
        dataset = statsbomb.load(event_data=event_data, lineup_data=lineup_data)

    conv = spadl.StreamingConverter(dataset.metadata, game_id=match_id)
    streamed = [action for event in dataset.events for action in conv.push(event)]
    streamed += conv.close()

    pd.testing.assert_frame_equal(
        spadl.to_frame(streamed), spadl.from_kloppy(dataset, game_id=match_id)
    )
    keys = [a.key for a in streamed]
    assert len(set(keys)) == len(keys)
    for action in streamed:
        if action.original_event_id is None:
            assert action.key.endswith("#dribble")
        else:
            assert action.key == f"statsbomb:{action.original_event_id}"
