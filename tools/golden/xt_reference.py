# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["socceraction==1.5.3", "multimethod==1.12", "pandas==2.2.3"]
# ///
"""Golden reference for xT (spec 004): socceraction 1.5.3's ``ExpectedThreat`` fit and rate.

    uv run --no-project tools/golden/xt_reference.py ACTIONS_LTR.csv OUT.json

ACTIONS_LTR.csv: SPADL actions already oriented left to right per acting team.
OUT.json: {"grid": [[...]], "ratings": [... null for NaN ...]}.
"""

import contextlib
import io
import json
import math
import sys

import pandas as pd
import socceraction
from socceraction import xthreat

assert socceraction.__version__ == "1.5.3", socceraction.__version__


def main(actions_csv: str, out: str) -> None:
    actions = pd.read_csv(actions_csv)
    with contextlib.redirect_stdout(io.StringIO()):  # fit prints the iteration count
        model = xthreat.ExpectedThreat().fit(actions)
    ratings = [None if math.isnan(v) else v for v in model.rate(actions)]
    with open(out, "w") as f:
        json.dump({"grid": model.xT.tolist(), "ratings": ratings}, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
