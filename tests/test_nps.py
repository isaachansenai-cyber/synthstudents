import numpy as np
import pandas as pd

from nps_by_run import A, CUR, MB, classify_fc, classify_likert, nps, weights

C, M = CUR, A


def _fc(pairs):
    return pd.DataFrame(pairs, columns=["j1", "j2"])


def test_forced_choice_classes():
    d = _fc([(C, C), (C, M), (M, M), (MB, MB), (MB, C)])
    assert classify_fc(d, CUR).tolist() == [1, 0, -1, -1, 0]
    assert classify_fc(d, A).tolist() == [-1, 0, 1, -1, -1]
    assert classify_fc(d, CUR, strict=True).tolist() == [1, -1, -1, -1, -1]
    # harmonized: Model B joins the Current plateau
    assert classify_fc(d, CUR, harmonize=True).tolist() == [1, 0, -1, 1, 1]


def test_binary_forced_choice_is_a_mirror():
    d = _fc([(C, C), (C, M), (M, M), (M, C), (C, C)])
    w = np.ones(len(d))
    assert nps(classify_fc(d, CUR), w)[0] == -nps(classify_fc(d, A), w)[0]


def test_likert_top_box_and_mirror():
    v = pd.Series([1, 2, 3, 4, 5])
    assert classify_likert(v, A).tolist() == [-1, -1, -1, 0, 1]
    assert classify_likert(v, CUR).tolist() == [1, 0, -1, -1, -1]
    assert classify_likert(v, A, symmetric=True).tolist() == [-1, -1, 0, 1, 1]


def test_nps_arithmetic_and_weights():
    cls = np.array([1, 1, 0, -1])
    score, p, q, d = nps(cls, np.ones(4))
    assert (score, p, q, d) == (25.0, 50.0, 25.0, 25.0)
    df = pd.DataFrame({"college": ["CAS"] * 2 + ["QCANR"] * 2})
    w = weights(df, poststratify=True)
    assert np.isclose(w[0] / w[2], (432 / 2) / (37 / 2))
