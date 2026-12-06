"""Statistics helpers used by the Phase 3 reports."""
import numpy as np
import pandas as pd

from aggregate_policy import paired_stat
from bias_audit import cramers_v


def test_paired_stat_delta_and_se():
    d = pd.DataFrame({"synthetic_id": ["a", "a", "b", "b", "c", "c"],
                      "policy_model": ["Current_Schedule", "Model_A_Per_Credit"] * 3,
                      "y": [1, 0, 1, 1, 1, 0]})
    s = paired_stat(d, "y")
    assert s["n_pairs"] == 3 and s["current_schedule"] == 1.0 and abs(s["delta"] + 2 / 3) < 1e-4
    assert abs(s["se"] - np.std([-1, 0, -1], ddof=1) / np.sqrt(3)) < 1e-4


def test_cramers_v_independent_vs_dependent():
    rng = np.random.default_rng(0)
    x = pd.Series(rng.choice(["f", "m"], 2000))
    v_ind, p, _ = cramers_v(x, pd.Series(rng.choice(list("abc"), 2000)))
    v_dep, _, _ = cramers_v(x, x.map({"f": "a", "m": "b"}))
    assert v_ind < 0.08 and p > 0.001 and abs(v_dep - 1.0) < 1e-9


def test_cramers_v_skips_sparse_tables():
    v, reason, _ = cramers_v(pd.Series(list("aaaab")), pd.Series(list("xyxyx")))
    assert v is None and "< 5" in reason
