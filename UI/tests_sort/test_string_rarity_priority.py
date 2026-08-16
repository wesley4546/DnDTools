"""K2: LayoutPlanner crashes when items carry string rarities.

Production feeds int rarity ids, but Item accepts string rarities (Item._RARITY_RANK
maps 'common', 'legendary', ...) and several code paths construct Items directly.
LayoutPlanner._priority_key applies unary minus to the raw rarity attribute, which
raises TypeError inside sorted() for string rarities; _build_learning_features hits
the same class of bug via float(rarity).

Run from the UI directory:
    python -m unittest tests_sort.test_string_rarity_priority
"""

import unittest

from src.models.item import Item
from src.models.point import Point
from src.models.sort import LayoutPlanner


def make_item(name, rarity, x=0, y=0, width=1, height=1):
    return Item(
        item_id="DesignDataItem:Id_Item_%s" % name,
        name=name,
        rarity=rarity,
        position=Point(x, y),
        width=width,
        height=height,
        stash=None,
    )


class LayoutPlannerStringRarityTest(unittest.TestCase):
    def test_build_handles_string_rarity(self):
        # Common item listed first so only rarity ranking can put legendary ahead.
        items = [
            make_item("Apple", "common", x=0, y=0),
            make_item("Sword", "legendary", x=3, y=2),
        ]
        planner = LayoutPlanner(width=12, height=20)

        try:
            plan = planner.build(items)
        except (TypeError, ValueError) as exc:
            self.fail("LayoutPlanner.build crashed on string rarity: %r" % (exc,))

        legendary_slot = plan.positions[id(items[1])]
        common_slot = plan.positions[id(items[0])]
        self.assertLess(
            (legendary_slot.y, legendary_slot.x),
            (common_slot.y, common_slot.x),
            "legendary item should be placed before common item of equal size",
        )


if __name__ == "__main__":
    unittest.main()
