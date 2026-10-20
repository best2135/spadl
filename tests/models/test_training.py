"""``train-xt`` evaluation and gate (spec 004), without downloads."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from spadlstream import cli, spadl
from spadlstream.models import training, xt

T = {name: i for i, name in enumerate(spadl.actiontypes)}
R = {name: i for i, name in enumerate(spadl.results)}


def frame(rows: list[tuple[Any, ...]]) -> pd.DataFrame:
    """rows: (game, period, team, type, result, start_x)."""
    return pd.DataFrame(
        [
            {"game_id": g, "period_id": p, "time_seconds": float(i), "team_id": team,
             "type_id": T[t], "result_id": R[r], "bodypart_id": 0,
             "start_x": x, "start_y": 34.0, "end_x": min(x + 10, 105), "end_y": 34.0}
            for i, (g, p, team, t, r, x) in enumerate(rows)
        ]
    )  # fmt: skip


def test_scores_within() -> None:
    rows = [
        (1, 1, "h", "pass", "success", 50),  # h scores 2 actions later
        (1, 1, "a", "pass", "fail", 50),
        (1, 1, "h", "shot", "success", 95),
        (1, 1, "a", "pass", "success", 50),  # a's own goal next: counts for h, not a
        (1, 1, "a", "bad_touch", "owngoal", 5),
        (1, 2, "h", "pass", "success", 50),  # other period: nothing after it
    ]
    assert training.scores_within(frame(rows), horizon=3).tolist() == [
        True, False, True, False, False, False
    ]  # fmt: skip
    # Same data, longer horizon: a's pass at index 1 is followed by h's goal only.
    assert training.scores_within(frame(rows), horizon=10)[1] == np.False_


def test_evaluate_constant_model_has_zero_skill() -> None:
    rows = [(1, 1, "h", "pass", "success", 50), (1, 1, "h", "shot", "success", 95)]
    a = frame(rows + [(2, 1, "a", "pass", "success", 50)] * 5)
    rate = training.scores_within(a).mean()
    model = xt.XTModel(grid=np.full((12, 16), rate))
    metrics = training.evaluate(model, a, baseline=rate)
    assert metrics["skill"] == pytest.approx(0.0)
    assert metrics["actions"] == 7


def test_skill_undefined_when_baseline_is_perfect() -> None:
    a = frame([(1, 1, "h", "shot", "success", 95)])
    metrics = training.evaluate(xt.XTModel(grid=np.ones((12, 16))), a, baseline=1.0)
    assert np.isnan(metrics["skill"])


def result(skill: float, passed: bool = True) -> training.TrainingResult:
    model = xt.XTModel(
        grid=np.full((12, 16), 0.01),
        trained_on={"source": training.SOURCE, "competitions": [{"id": "43/3", "name": "WC",
                    "matches": 64}], "matches": 64, "gate_trained_on": ["43/3"]},
        metrics={"heldout": "43/106", "skill": skill, "label": "l", "actions": 1,
                 "goal_rate": 0.01, "brier": 0.01, "brier_constant": 0.0101},
    )  # fmt: skip
    return training.TrainingResult(model=model, metrics=model.metrics, passed=passed, reason="r")


@pytest.mark.parametrize(
    ("skill", "current_skill", "passed"),
    [(0.03, None, True), (0.0, None, False), (-0.01, None, False),
     (0.03, 0.034, True), (0.03, 0.04, False), (float("nan"), None, False)],
)  # fmt: skip
def test_gate(
    monkeypatch: pytest.MonkeyPatch, skill: float, current_skill: float | None, passed: bool
) -> None:
    heldout = frame([(1, 1, "h", "pass", "success", 50)])
    monkeypatch.setattr(training, "competition_actions", lambda c, jobs=1: heldout)
    monkeypatch.setattr(
        training, "describe", lambda c: [{"id": x, "name": x, "matches": 1} for x in c]
    )
    scores = iter([skill] + ([current_skill] if current_skill is not None else []))
    monkeypatch.setattr(training, "evaluate", lambda m, a, b: {"skill": next(scores)})
    current = xt.XTModel(grid=np.zeros((12, 16))) if current_skill is not None else None
    assert training.train(["43/3"], "43/106", current=current).passed is passed


def test_cli_writes_model_and_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(training, "train", lambda *a, **k: result(0.03))
    argv = ["train-xt", "--train", "43/3", "--heldout", "43/106", "--out", str(tmp_path)]
    assert cli.main(argv) == 0
    model = xt.load(tmp_path / "xt_grid.json")
    assert model.metrics["skill"] == 0.03
    assert json.loads((tmp_path / "xt_grid.json").read_text())["spadlstream"]
    card = (tmp_path / "xt_model_card.md").read_text()
    assert "StatsBomb" in card and "spadlstream train-xt --train 43/3" in card


def test_cli_gate_failure_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(training, "train", lambda *a, **k: result(-0.01, passed=False))
    argv = ["train-xt", "--train", "43/3", "--heldout", "43/106", "--out", str(tmp_path / "o")]
    assert cli.main(argv) == 3
    assert not (tmp_path / "o").exists()
    assert "gate failed" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["43", "43/3/1", "wc/2018"])
def test_cli_bad_competition(value: str) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["train-xt", "--train", value, "--heldout", "43/106"])
    assert e.value.code == 2
