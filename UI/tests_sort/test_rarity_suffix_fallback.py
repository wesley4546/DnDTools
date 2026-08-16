"""Regression test for K3: items missing from assets/items.json should get
their rarity inferred from the item_id numeric suffix (suffix // 1000)
instead of always defaulting to Common (2).

Real-world case: LuckPotion_4001 is absent from items.json but its suffix
encodes Rare (4001 // 1000 == 4).
"""
import unittest

from src.models.storage import Storage


def _load_items(packet_objs):
    """Run packet-shaped dicts through Storage.load() without touching the
    screen-position machinery in Storage.__init__ (it probes the game window).
    """
    stash = Storage.__new__(Storage)
    stash.stash_type = 4  # STORAGE
    stash.width = 12
    stash.height = 20
    stash.data = packet_objs
    stash.grid = [[0 for _ in range(stash.height)] for _ in range(stash.width)]
    stash.pq = []
    stash.load()
    return stash.pq


class TestRaritySuffixFallback(unittest.TestCase):
    def test_missing_item_gets_rarity_inferred_from_suffix(self):
        # LuckPotion_4001 is not in assets/items.json; the _4001 suffix
        # encodes Rare (4). Pre-fix this parsed as Common (2).
        items = _load_items([
            {"itemId": "DesignDataItem:Id_Item_LuckPotion_4001",
             "slotId": 0, "itemCount": 3},
        ])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].rarity, 4)

    def test_missing_item_with_non_rarity_suffix_defaults_to_common(self):
        # Suffix outside the Poor..Unique (1..7) range keeps the old
        # Common fallback. 8xxx is Artifact-range and deliberately excluded.
        items = _load_items([
            {"itemId": "DesignDataItem:Id_Item_MadeUpThing_8001",
             "slotId": 0, "itemCount": 1},
        ])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].rarity, 2)

    def test_missing_item_without_suffix_defaults_to_common(self):
        items = _load_items([
            {"itemId": "DesignDataItem:Id_Item_MadeUpThing",
             "slotId": 0, "itemCount": 1},
        ])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].rarity, 2)

    def test_known_item_rarity_unchanged(self):
        # LuckPotion_3001 exists in items.json as Uncommon (3); the assets
        # lookup must still win over any suffix inference.
        items = _load_items([
            {"itemId": "DesignDataItem:Id_Item_LuckPotion_3001",
             "slotId": 0, "itemCount": 1},
        ])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].rarity, 3)


if __name__ == "__main__":
    unittest.main()
