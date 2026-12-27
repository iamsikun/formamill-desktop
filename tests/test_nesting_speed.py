"""The planner scores strategies on a light model. It must choose what a full search over the cut trees chooses."""
from random import Random

import pytest

from formamill.nesting import FITS, ORDERS, SPLITS, _best_pack, _free_leaves, _pack


def full_search(rows, usable, kerf, grain_axis):
    best = None
    for order in ORDERS:
        for fit in FITS:
            for split in SPLITS:
                roots, unplaced = _pack(rows, usable, kerf, grain_axis, order, fit, split)
                largest = max((n["rect"][2] * n["rect"][3] for root in roots for n in _free_leaves(root)), default=0)
                key = (len(unplaced), len(roots), -largest)
                if best is None or key < best[0]:
                    best = (key, roots, unplaced, {"order": order, "fit": fit, "split": split})
    return best[1:]


@pytest.mark.parametrize("seed", range(60))
def test_planner_matches_a_full_search(seed):
    random = Random(seed)
    usable, kerf = [5_000, 5_000, 2_430_000, 1_210_000], random.choice((3_200, 4_000, 100_000))
    # Few distinct sizes on a coarse grid: repeated parts, equal scores, exact fits and offcuts of one kerf or less.
    step = random.choice((1_000, 50_000, 100_000, 121_000))
    sizes = [(step * random.randint(1, 2_600_000 // step), step * random.randint(1, 1_300_000 // step))
             for _ in range(random.randint(1, 7))]
    sizes += [(usable[2], usable[3]), (usable[2] - kerf, 300_000), (usable[2], usable[3] - kerf - 1)][:random.randint(0, 3)]
    rows = [{"part_id": f"P{i:03}", "blank": [*random.choice(sizes), 18_000], "grain": random.choice(("x", "y", "none"))}
            for i in range(random.randint(0, 45))]
    for grain_axis in ("x", "y", "none"):
        assert _best_pack(rows, usable, kerf, grain_axis) == full_search(rows, usable, kerf, grain_axis)
