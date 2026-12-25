"""A crafted LightGBM model file is refused before LightGBM parses it (SEC-02, CVE-2026-92786)."""
import re

import lightgbm as lgb
import numpy as np
import pytest

from amfa.engine.risk import model_check


@pytest.fixture(scope="module")
def text():
    rng = np.random.default_rng(7)
    X = np.column_stack([rng.normal(size=(600, 3)), rng.integers(0, 6, 600)])
    y = ((X[:, 0] > 0) ^ (X[:, 3] % 2 == 0)).astype(int)
    b = lgb.train({"objective": "binary", "num_leaves": 8, "verbose": -1, "min_data_per_group": 5},
                  lgb.Dataset(X, y, categorical_feature=[3]), num_boost_round=5)
    s = b.model_to_string()
    assert re.search(r"^num_cat=[1-9]", s, re.M)      # category splits are covered too
    return s


def change(text, key, value, at=0):
    """Puts `value` in the first tree's `key` array and corrects tree_sizes, as an attacker would."""
    line = re.search(rf"^{key}=(.*)$", text[text.index("\nTree="):], re.M).group(0)
    v = line.split("=")[1].split()
    v[at] = str(value)
    new = f"{key}={' '.join(v)}"
    sizes = re.search(r"^tree_sizes=(\d+)", text, re.M)
    text = text.replace(line, new, 1)
    return text.replace(sizes.group(0), f"tree_sizes={int(sizes.group(1)) + len(new) - len(line)}", 1)


def test_a_real_model_passes(text):
    model_check.check(text)
    lgb.Booster(model_str=text)


@pytest.mark.parametrize("key,value", [("left_child", 100000), ("left_child", -100000), ("right_child", 0), ("split_feature", 4),
                                       ("split_feature", -1), ("num_leaves", 3), ("num_leaves", 0), ("num_cat", 50)])
def test_a_crafted_tree_is_refused(text, key, value):
    with pytest.raises(model_check.BadModel):
        model_check.check(change(text, key, value))


def test_hidden_or_missing_trees_are_refused(text):
    sizes = re.search(r"^tree_sizes=.*$", text, re.M).group(0)
    for bad in (sizes.rsplit(" ", 1)[0], sizes + " 40", "tree_sizes=", "x=1"):
        with pytest.raises(model_check.BadModel):
            model_check.check(text.replace(sizes, bad, 1))
    with pytest.raises(model_check.BadModel):
        model_check.check("not a model")
