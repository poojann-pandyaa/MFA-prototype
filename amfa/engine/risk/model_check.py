"""Checks the inside of a LightGBM text model before LightGBM parses it. LightGBM up to 4.7.0 does not check the node numbers in
a model file, so a crafted one can write outside its buffers when a score is explained (CVE-2026-92786, no fixed release yet).
Every child must be a node or leaf of its own tree, reached exactly once, and every split must use a feature the model has."""
from __future__ import annotations


class BadModel(ValueError):
    pass


def _ints(tree: dict, key: str, n: int) -> list[int]:
    v = [int(x) for x in tree.get(key, "").split()]
    if len(v) != n:
        raise BadModel(f"{key} has {len(v)} values, expected {n}")
    return v


def _fields(block: str) -> dict:
    out: dict[str, str] = {}
    for line in block.splitlines():
        key, eq, value = line.partition("=")
        if eq:
            if key in out:
                raise BadModel(f"{key} appears twice")
            out[key] = value
    return out


def _check_tree(tree: dict, features: int) -> None:
    leaves, cats = int(tree["num_leaves"]), int(tree["num_cat"])
    if leaves < 1 or cats < 0:
        raise BadModel("bad tree size")
    nodes = leaves - 1
    if nodes == 0:
        return
    if any(not 0 <= f < features for f in _ints(tree, "split_feature", nodes)):
        raise BadModel("a split uses a feature the model does not have")
    # a child is an inner node (1 .. nodes-1; 0 is the root) or a leaf, written as -1 .. -leaves
    children = _ints(tree, "left_child", nodes) + _ints(tree, "right_child", nodes)
    if sorted(children) != [*range(-leaves, 0), *range(1, nodes)]:
        raise BadModel("a child points outside its tree")
    if any(0 < c <= i % nodes for i, c in enumerate(children)):
        raise BadModel("a child points back up its tree")
    kinds, cuts = _ints(tree, "decision_type", nodes), tree.get("threshold", "").split()
    if len(cuts) != nodes:
        raise BadModel("threshold has the wrong length")
    if any(k & 1 and not 0 <= float(c) < cats for k, c in zip(kinds, cuts)):
        raise BadModel("a category split points outside its tree")
    if cats:
        edges = _ints(tree, "cat_boundaries", cats + 1)
        if edges[0] != 0 or edges != sorted(edges) or len(tree.get("cat_threshold", "").split()) != edges[-1]:
            raise BadModel("bad category table")


def check(text: str) -> None:
    """Raises BadModel unless every tree is well formed. Trees are cut out the way LightGBM does it, by tree_sizes."""
    try:
        start = text.index("\nTree=") + 1
        head = _fields(text[:start])
        features = int(head["max_feature_idx"]) + 1
        raw = text.encode()
        at = len(text[:start].encode())
        for size in (int(n) for n in head["tree_sizes"].split()):
            block = raw[at:at + size].decode()
            if size < 1 or not block.startswith("Tree=") or "\nTree=" in block:
                raise BadModel("tree_sizes does not match the trees")
            _check_tree(_fields(block), features)
            at += size
        if not raw[at:].startswith(b"end of trees"):
            raise BadModel("tree_sizes does not cover every tree")
    except BadModel:
        raise
    except (KeyError, ValueError) as e:
        raise BadModel(f"unreadable model: {e}") from e
