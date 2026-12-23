"""The frozen Wednesday forecast, one input row at a time.

A port of the reference the test used: per position, the app's own number plus the
average of a linear correction and a set of trees. The weights and tree splits are in
``model-new.json``. **Never refit or tune them**: only these were tested. The inputs are
made by :mod:`~ontheclock.waivers.wednesday.panel`; ``None`` is filled here and nowhere
else.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

USAGE = ("snap", "tsh", "csh", "ash", "rsh", "opp")
_NO_GAME_ZERO = (
    *(f"{kind}_{name}" for kind in "eld" for name in USAGE),
    "mpts", "lpts", "lastw", "moved", "hurt",
)  # fmt: skip
Model = Mapping[str, Any]
Row = Mapping[str, Any]


@cache
def load() -> Model:
    path = Path(__file__).with_name("model-new.json")
    model: Model = json.loads(path.read_text(encoding="utf-8"))
    return model


def prior_points(model: Model, position: str, rank: float | None) -> tuple[float, float]:
    """``(points a game, whether ranked)`` from a preseason position rank."""
    if rank is None:
        return 0.0, 0.0
    a, b, c = model["prior_curve"][position]
    x = float(np.log(rank + 2))
    return max(0.0, float(a + b * x + c * x * x)), 1.0


def _derive(model: Model, row: Row) -> dict[str, Any]:
    d = dict(row)
    for k in _NO_GAME_ZERO:
        d[k] = 0.0 if d.get(k) is None else float(d[k])
    cap = model["rank_cap"][row["pos"]] * 1.3
    for k in ("wr", "rr"):
        rank = row.get(k)
        d["no_" + k] = float(rank is None)
        d[k] = float(np.log(min(999.0 if rank is None else rank, cap) + 2))
    if not row["haswr"] and d["no_rr"] == 0.0:  # no weekly list at all: use the other
        d["wr"], d["no_wr"] = d["rr"], 0.0
    past = row.get("mpast")
    d["vac"] = 0.0 if past is None else d["mout"] - past
    d["mpast"] = 0.0 if past is None else past
    d["rel"] = d["imp"] / max(d["tavg"], 12.0) - 1
    d["pgc"] = d["pg"] * d["ch"]
    return d


def _linear_inputs(d: Row) -> list[float]:
    c, h, app = d["ch"], d["h"], d["app"]
    x = [app, c, c * d["e_opp"], c * d["l_opp"], c * d["mpts"], c * d["prior"], c * d["e_snap"],
         c * d["l_snap"], c * d["e_tsh"], c * d["e_csh"], c * d["e_ash"], c * d["e_rsh"],
         c * d["vac"], c * d["mout"], c * d["depth"], d["rout"], d["rq"], d["res"], d["off"],
         d["streak"] > 0, d["ng"] == 0, h * app, h * c]  # fmt: skip
    x += [c * (d["imp"] - 21.5), app * d["rel"], app * (d["oimp"] / 21.5 - 1)]
    w, r = 4.7 - d["wr"], 4.7 - d["rr"]
    x += [c * w, c * r, c * w**2, c * r**2, c * d["no_wr"], c * d["no_rr"], h * c * w,
          w * (1 - c), r * (1 - c)]  # fmt: skip
    out, back = d["hurt"] == 2, d["hurt"] == 1
    x += [out * d["pg"], out * d["pg"] * h, back * d["pg"], c * d["mhurt"], c * d["mhurt"] * h,
          c * d["qbhurt"]]  # fmt: skip
    return [float(v) for v in x]


def _tree_value(tree: Mapping[str, Any], x: list[float]) -> float:
    """A node with feature -1 is a leaf. Go left when x <= threshold."""
    feature = tree["feature"]
    i = 0
    while feature[i] >= 0:
        i = tree["left"][i] if x[feature[i]] <= tree["threshold"][i] else tree["right"][i]
    return float(tree["value"][i])


def forecast(model: Model, row: Row) -> float:
    """Expected PPR points in week ``t + h`` for one row of inputs."""
    d = _derive(model, row)
    m = model["positions"][row["pos"]]
    ridge = m["ridge"]
    z = (np.array(_linear_inputs(d)) - ridge["mean"]) / ridge["scale"]
    linear = float(z @ np.array(ridge["weights"])) + ridge["intercept"]
    x = [float(d[k]) for k in model["tree_columns"]]
    trees = sum(_tree_value(t, x) for t in m["trees"])
    return max(0.0, float(d["app"] + (linear + trees) / 2))
