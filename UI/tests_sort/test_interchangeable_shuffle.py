"""Idempotence for interchangeable items (K1).

Planning over an already-sorted stash full of duplicates must request zero
moves: items that are indistinguishable (same item_id, rarity, width, height)
should keep whichever of the group's target slots they already occupy instead
of being swapped with each other.

Run from the UI directory:

    <venv python> -m unittest tests_sort.test_interchangeable_shuffle
"""

import random
import sys
import unittest

sys.path.insert(0, ".")

from src.models.item import Item
from src.models.point import Point
from src.models.sort import LayoutPlanner

WIDTH, HEIGHT = 12, 20
RARITY_COMMON = 2  # rarity is an int id in production (see storage.py)

# Mirrors the duplicate profile of a real stash: 59 items, all interchangeable
# within their group (same batches as repro_duplicate_shuffle.py).
BATCHES = [
    ("Id_Item_Lockpick", "Lockpick", 1, 1, 14),
    ("Id_Item_HealingPotion_2001", "Healing Potion", 1, 1, 14),
    ("Id_Item_Bandage_2001", "Bandage", 1, 1, 13),
    ("Id_Item_GoldCoinPouch", "Gold Coin Pouch", 1, 1, 11),
    ("Id_Item_HuntressWitnessEmblem", "Huntress Emblem", 1, 2, 7),
]


def make_items(placements):
    """Build fresh Item objects, emulating a re-parse from a new capture."""
    return [
        Item(item_id, name, RARITY_COMMON, pos, w, h, None)
        for item_id, name, w, h, pos in placements
    ]


def plan_for(items):
    planner = LayoutPlanner(WIDTH, HEIGHT, stash=None)
    comparator = Item.build_sort_comparator(Item.sort_order)
    return planner.build(items, comparator=comparator)


class InterchangeableShuffleTest(unittest.TestCase):
    def test_second_pass_over_sorted_stash_requests_zero_moves(self):
        random.seed(1234)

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
            (i.item_id, i.name, i.width, i.height, plan1.positions[id(i)])
            for i in first
        ]

        # Pass 2: re-parse the already-sorted stash (construction order
        # shuffled, as a fresh capture would) and sort again.
        random.shuffle(sorted_placements)
        second = make_items(sorted_placements)
        plan2 = plan_for(second)

        moved = [i for i in second if plan2.positions[id(i)] != i.position]
        self.assertEqual(
            len(moved),
            0,
            f"planner requested {len(moved)} moves on an already-sorted stash "
            f"of interchangeable items; expected 0",
        )

        # The execution order must reflect the (permuted) positions.
        for entry in plan2.order:
            self.assertEqual(entry.target, plan2.positions[id(entry.item)])

    def test_group_still_occupies_the_same_cells(self):
        # The permutation may only reassign slots within a group; the set of
        # cells each group occupies must match a plan built from scratch.
        placements, x, y = [], 0, 0
        for item_id, name, w, h, count in BATCHES:
            for _ in range(count):
                if y + h > HEIGHT:
                    y, x = 0, x + w
                placements.append((item_id, name, w, h, Point(x, y)))
                y += h

        first = make_items(placements)
        plan1 = plan_for(first)
        sorted_placements = [
            (i.item_id, i.name, i.width, i.height, plan1.positions[id(i)])
            for i in first
        ]
        second = make_items(sorted_placements)
        plan2 = plan_for(second)

        for item_id, _n, _w, _h, _c in BATCHES:
            cells1 = {
                (plan1.positions[id(i)].x, plan1.positions[id(i)].y)
                for i in first
                if i.item_id == item_id
            }
            cells2 = {
                (plan2.positions[id(i)].x, plan2.positions[id(i)].y)
                for i in second
                if i.item_id == item_id
            }
            self.assertEqual(cells1, cells2)

    def test_items_without_position_are_planned_normally(self):
        # Items fresh from a capture can have position=None; the planner must
        # still assign every one of them a distinct slot without crashing.
        placements = [
            ("Id_Item_Lockpick", "Lockpick", 1, 1, None),
            ("Id_Item_Lockpick", "Lockpick", 1, 1, None),
            ("Id_Item_Lockpick", "Lockpick", 1, 1, Point(0, 0)),
        ]
        items = make_items(placements)
        plan = plan_for(items)
        cells = {(plan.positions[id(i)].x, plan.positions[id(i)].y) for i in items}
        self.assertEqual(len(cells), 3)


if __name__ == "__main__":
    unittest.main()
