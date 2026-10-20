"""The shipped grid is reproducible from its model card's command (spec 004).

Converts 508 StatsBomb open-data matches; deselected by default. Run: pytest -m training
"""

import os

import numpy as np
import pytest

from spadlstream.models import training, xt

pytestmark = pytest.mark.training


def test_shipped_grid_reproduces() -> None:
    shipped = xt.load()
    result = training.train(
        shipped.trained_on["gate_trained_on"],
        shipped.metrics["heldout"],
        refit_with_heldout=True,
        jobs=min(8, os.cpu_count() or 1),
    )
    assert result.passed
    np.testing.assert_allclose(result.model.grid, shipped.grid, rtol=0, atol=1e-12)
    for key in ("actions", "brier", "brier_constant", "skill"):
        assert result.metrics[key] == pytest.approx(shipped.metrics[key], rel=0, abs=1e-12), key
