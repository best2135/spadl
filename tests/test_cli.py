"""``spadlstream`` CLI (spec 001, API.md §2)."""

import io
import json
from pathlib import Path

import pandas as pd
import pytest
from kloppy.domain import EventDataset, PassResult, Point

import spadlstream
from spadlstream import cli, spadl

from .spadl.kloppy_helpers import H2, dataset, event


def synthetic() -> EventDataset:
    return dataset(
        [
            event(
                "pass",
                event_id="p1",
                seconds=1,
                at=(30, 30),
                result=PassResult.COMPLETE,
                receiver_coordinates=Point(40, 30),
            ),
            event(
                "pass",
                event_id="p2",
                seconds=3,
                at=(45, 30),
                player=H2,
                result=PassResult.INCOMPLETE,
                receiver_coordinates=Point(80, 10),
            ),
            event("foul_committed", event_id="f1", seconds=9, player=None, at=None),
        ]
    )


@pytest.fixture
def fake_load(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, Path]]:
    calls: list[tuple[Path, Path]] = []

    def load(events: Path, lineups: Path) -> EventDataset:
        calls.append((events, lineups))
        return synthetic()

    monkeypatch.setattr(cli, "_load_statsbomb", load)
    return calls


CONVERT = ["convert", "--provider", "statsbomb", "--events", "e.json", "--lineups", "l.json"]


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:  # argparse exits on usage errors and --version
        code = int(e.code or 0)
    out, err = capsys.readouterr()
    return code, out, err


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(["--version"], capsys)
    assert code == 0
    assert spadlstream.__version__ in out


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param([], id="no-command"),
        pytest.param(CONVERT[:-2], id="missing-lineups"),
        pytest.param(
            ["convert", "--provider", "opta", "--events", "e", "--lineups", "l"],
            id="unknown-provider",
        ),
        pytest.param([*CONVERT, "--format", "xml"], id="unknown-format"),
    ],
)
def test_usage_errors_exit_2(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(argv, capsys)
    assert code == 2
    assert out == ""
    assert err


def test_csv_to_stdout(
    fake_load: list[tuple[Path, Path]], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = run([*CONVERT, "--game-id", "7584"], capsys)
    assert code == 0, err
    assert fake_load == [(Path("e.json"), Path("l.json"))]
    expected = spadl.from_kloppy(synthetic(), game_id=7584)
    actual = pd.read_csv(
        io.StringIO(out),
        dtype={
            "original_event_id": object,
            "team_id": object,
            "player_id": object,
            "game_id": object,
        },
    )
    assert list(actual.columns) == spadl.kloppy.COLUMNS
    assert actual.game_id.astype(int).tolist() == [7584] * len(expected)
    pd.testing.assert_frame_equal(
        actual.drop(columns="game_id"),
        expected.drop(columns="game_id").replace({None: float("nan")}),
        check_dtype=False,
    )


def test_json_to_file(
    fake_load: list[tuple[Path, Path]], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "actions.json"
    code, out, err = run([*CONVERT, "--format", "json", "--out", str(out_file)], capsys)
    assert code == 0, err
    assert out == ""
    records = json.loads(out_file.read_text())
    expected = spadl.from_kloppy(synthetic())
    assert len(records) == len(expected)
    assert list(records[0]) == spadl.kloppy.COLUMNS
    assert records[0]["team_id"] == "home"
    foul = records[-1]
    assert foul["player_id"] is None and foul["start_x"] is None
    actual = pd.DataFrame(records)
    pd.testing.assert_series_equal(actual.start_x, expected.start_x)  # exact round trip


@pytest.mark.parametrize(("given", "expected"), [("7584", 7584), ("m-12", "m-12")])
def test_game_id_parsing(
    given: str,
    expected: object,
    fake_load: list[tuple[Path, Path]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, _ = run([*CONVERT, "--format", "json", "--game-id", given], capsys)
    assert code == 0
    assert json.loads(out)[0]["game_id"] == expected


def test_unreadable_file_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing.json"
    argv = [
        "convert",
        "--provider",
        "statsbomb",
        "--events",
        str(missing),
        "--lineups",
        str(missing),
    ]
    code, out, err = run(argv, capsys)
    assert code == 1
    assert out == ""
    assert "missing.json" in err


def test_malformed_file_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    code, _, err = run(
        ["convert", "--provider", "statsbomb", "--events", str(bad), "--lineups", str(bad)], capsys
    )
    assert code == 1
    assert err.startswith("spadlstream: error:")


class ClosedPipe(io.StringIO):
    def write(self, text: str) -> int:
        raise BrokenPipeError(32, "Broken pipe")


def test_closed_pipe_exits_quietly(
    fake_load: list[tuple[Path, Path]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.stdout", ClosedPipe())
    assert cli.main(CONVERT) == 1
    assert capsys.readouterr().err == ""


REPLAY = ["replay", "--provider", "statsbomb", "--events", "e.json", "--lineups", "l.json"]


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param([*REPLAY], id="replay-missing-game-id"),
        pytest.param([*REPLAY, "--game-id", "75.84"], id="replay-dot-in-game-id"),
        pytest.param([*REPLAY, "--game-id", "*"], id="replay-wildcard-game-id"),
        pytest.param([*REPLAY, "--game-id", "1", "--speed", "0"], id="replay-speed-0"),
        pytest.param([*REPLAY, "--game-id", "1", "--speed", "fast"], id="replay-speed-word"),
        pytest.param([*REPLAY, "--game-id", "1", "--start", "2:00"], id="replay-start-short"),
        pytest.param([*REPLAY, "--game-id", "1", "--start", "0:10:00"], id="replay-period-0"),
        pytest.param([*REPLAY, "--game-id", "1", "--start", "1:10:60"], id="replay-seconds-60"),
        pytest.param(["consume"], id="consume-missing-match"),
        pytest.param(["consume", "--match", "a.b"], id="consume-dot"),
    ],
)
def test_stream_usage_errors_exit_2(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(argv, capsys)
    assert code == 2
    assert out == ""
    assert err


def test_replay_unreachable_nats_exits_1(
    fake_load: list[tuple[Path, Path]], capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = run([*REPLAY, "--game-id", "1", "--nats", "nats://127.0.0.1:1"], capsys)
    assert code == 1
    assert out == ""
    assert "cannot reach NATS at nats://127.0.0.1:1" in err
    assert "Traceback" not in err


def test_consume_unreachable_nats_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(["consume", "--match", "1", "--nats", "nats://127.0.0.1:1"], capsys)
    assert code == 1
    assert "cannot reach NATS" in err


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1:00:00", (1, 0.0)), ("2:15:30", (2, 930.0)), ("4:105:05", (4, 6305.0))],
)
def test_match_time(value: str, expected: tuple[int, float]) -> None:
    assert cli._match_time(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"), [("max", None), ("1", 1.0), ("10", 10.0), ("2.5", 2.5)]
)
def test_speed(value: str, expected: float | None) -> None:
    assert cli._speed(value) == expected
