"""Repro: interchangeable items get shuffled because ties fall through to id().

Item.compare_items ends with `id(left) < id(right)` (item.py). Two identical
items tie on every sortable field, so their relative order is decided by Python
object addresses -- which have nothing to do with where the items sit in the
stash, and differ every time items are re-parsed from a capture.

The test is idempotence: sort a stash, apply the result, then sort again. The
second pass should be a no-op. Because each capture rebuilds Item objects with
fresh identities, the second pass instead reshuffles the duplicates.

Run from the UI directory:

    ../.venv/Scripts/python.exe repro_duplicate_shuffle.py
"""

import random
import sys

sys.path.insert(0, ".")

from src.models.item import Item
from src.models.point import Point
from src.models.sort import LayoutPlanner

WIDTH, HEIGHT = 12, 20
RARITY_COMMON = 2  # rarity is an int id in production (see storage.py)

# Mirrors the duplicate profile of a real stash: 59 items, all interchangeable
# within their group.
BATCHES = [
    ("Id_Item_Lockpick", "Lockpick", 1, 1, 14),
    ("Id_Item_HealingPotion_2001", "Healing Potion", 1, 1, 14),
    ("Id_Item_Bandage_2001", "Bandage", 1, 1, 13),
    ("Id_Item_GoldCoinPouch", "Gold Coin Pouch", 1, 1, 11),
    ("Id_Item_HuntressWitnessEmblem", "Huntress Emblem", 1, 2, 7),
]


def make_items(placements):
    """Build fresh Item objects, emulating a re-parse from a new capture."""
    items = []
    for item_id, name, w, h, pos in placements:
        items.append(Item(item_id, name, RARITY_COMMON, pos, w, h, None))
    return items


def plan_for(items):
    planner = LayoutPlanner(WIDTH, HEIGHT, stash=None)
    comparator = Item.build_sort_comparator(Item.sort_order)
    return planner.build(items, comparator=comparator)


def main():
    seed = 1234
    random.seed(seed)

    # Arbitrary starting layout, laid out in columns.
    placements, x, y = [], 0, 0
    for item_id, name, w, h, count in BATCHES:
        for _ in range(count):
            if y + h > HEIGHT:
                y, x = 0, x + w
            placements.append((item_id, name, w, h, Point(x, y)))
            y += h

    # Pass 1: sort the stash and apply the resulting layout.
    first = make_items(placements)
    plan1 = plan_for(first)
    sorted_placements = [
        (i.item_id, i.name, i.width, i.height, plan1.positions[id(i)]) for i in first
    ]

    # Pass 2: re-parse the *already sorted* stash and sort again. Construction
    # order is shuffled because a fresh capture has no reason to preserve it.
    random.shuffle(sorted_placements)
    second = make_items(sorted_placements)
    plan2 = plan_for(second)

    moved = [i for i in second if plan2.positions[id(i)] != i.position]
    print(f"Pass 2 over an already-sorted stash ({len(second)} items)")
    print(f"  moves requested: {len(moved)}   (a correct planner would want 0)\n")

    for item_id, name, _w, _h, _count in BATCHES:
        group = [i for i in second if i.item_id == item_id]
        before = {(i.position.x, i.position.y) for i in group}
        after = {(plan2.positions[id(i)].x, plan2.positions[id(i)].y) for i in group}
        churn = sum(1 for i in group if plan2.positions[id(i)] != i.position)
        verdict = (
            "same cells occupied -> every move was wasted"
            if before == after
            else "occupied cells differ"
        )
        print(f"  {name:<18} {churn:>3}/{len(group)} moved | {verdict}")

    wasted = 0
    for item_id, _n, _w, _h, _c in BATCHES:
        group = [i for i in second if i.item_id == item_id]
        before = {(i.position.x, i.position.y) for i in group}
        after = {(plan2.positions[id(i)].x, plan2.positions[id(i)].y) for i in group}
        if before == after:
            wasted += sum(1 for i in group if plan2.positions[id(i)] != i.position)
    print(f"\n  provably wasted moves: {wasted}")


if __name__ == "__main__":
    main()
