"""Regression test: a successful sort() must not strand stash items in the inventory.

WorkspaceManager.create_workspace_for evicts already-placed items into the
player inventory when a late blocked entry needs workspace.  Before the fix
nothing ever returned those items to the stash: sort() reported success while
the evicted items sat in the inventory and the stash had holes at their
planned slots.

Scenario (forces the eviction path): two 2x2 chests sitting on each other's
planned slots (swap cycle), every 1x1 already at its planned position, free
stash cells arranged so no free 2x2 block exists, and an inventory that is
full except for scattered single cells (no 2x2 fits there either).
"""
import heapq
import sys
import unittest

sys.path.insert(0, ".")

from src.models import macros
from src.models.point import Point


class WorkspaceEvictionReturnTest(unittest.TestCase):
    def setUp(self):
        self._orig_get_screen_positions = macros.get_screen_positions
        self._orig_move = macros.move_from_to_reliable
        macros.get_screen_positions = lambda: {
            "stash": Point(0, 0),
            "inv": Point(0, 0),
            "stash_tab_origin": Point(0, 0),
        }
        self.physical_drags = []

        def _fake_move(start_stash, start_pos, end_stash, end_pos,
                       sw=1, sh=1, ew=1, eh=1):
            self.physical_drags.append(
                ((start_pos.x, start_pos.y), (end_pos.x, end_pos.y))
            )

        macros.move_from_to_reliable = _fake_move

        import src.models.sort as sort_mod
        self.sort_mod = sort_mod
        self._orig_monitor = sort_mod.SortSafetyMonitor
        self._orig_event_store = sort_mod.get_event_store

        class DummyMonitor:
            def __init__(self, cancel_event=None):
                self.reason = None

            def start(self):
                pass

            def stop(self):
                pass

            def checkpoint(self):
                return True

            def snapshot_position(self):
                pass

        def _no_store():
            raise RuntimeError("event store disabled for test")

        sort_mod.SortSafetyMonitor = DummyMonitor
        sort_mod.get_event_store = _no_store

    def tearDown(self):
        macros.get_screen_positions = self._orig_get_screen_positions
        macros.move_from_to_reliable = self._orig_move
        self.sort_mod.SortSafetyMonitor = self._orig_monitor
        self.sort_mod.get_event_store = self._orig_event_store

    @staticmethod
    def _place(storage, item):
        for dx in range(item.width):
            for dy in range(item.height):
                storage.grid[item.position.x + dx][item.position.y + dy] = item
        heapq.heappush(storage.pq, item)

    def test_sort_does_not_strand_items_in_inventory(self):
        from src.models.storage import Storage
        from src.models.item import Item

        stash = Storage(4, [])  # 12 x 20
        inv = Storage(2, [])    # 10 x 5

        # Chests: planned zchest->(0,0), ychest->(2,0); start swapped.
        zchest = Item("zchest_2001", "zchest", 2, Point(2, 0), 2, 2, stash)
        ychest = Item("ychest_2001", "ychest", 2, Point(0, 0), 2, 2, stash)
        self._place(stash, zchest)
        self._place(stash, ychest)

        # Scanline cell sequence for the 1x1s after the two 2x2s.
        seq = [(x, 0) for x in range(4, 12)] + [(x, 1) for x in range(4, 12)]
        for y in range(2, 20):
            seq += [(x, y) for x in range(12)]

        fillers = []
        for i in range(215):
            x, y = seq[i]
            it = Item(f"c{215 - i:03d}_2001", f"c{215 - i:03d}", 2,
                      Point(x, y), 1, 1, stash)
            self._place(stash, it)
            fillers.append(it)
        for j in range(4):
            x, y = seq[215 + j]
            it = Item(f"b{4 - j:02d}_1001", f"b{4 - j:02d}", 1,
                      Point(x, y), 1, 1, stash)
            self._place(stash, it)
            fillers.append(it)

        # Inventory: full except 6 non-adjacent 1x1 cells.
        free_inv = {(0, 0), (2, 0), (4, 0), (6, 0), (8, 0), (0, 2)}
        n = 0
        for x in range(10):
            for y in range(5):
                if (x, y) in free_inv:
                    continue
                filler = Item(f"inv{n:03d}_2001", f"inv{n:03d}", 2,
                              Point(x, y), 1, 1, inv)
                self._place(inv, filler)
                n += 1

        # Sanity: no free 2x2 block anywhere, so parking the chest must
        # go through create_workspace_for and evict already-placed 1x1s.
        self.assertIsNone(stash.find_empty_slot(zchest))
        self.assertIsNone(inv.find_empty_slot(zchest))

        all_stash_items = [zchest, ychest] + fillers
        sorter = self.sort_mod.StashSorter(stash, inv, feedback_manager=object())
        sorter.learning_manager = None
        result = sorter.sort()

        self.assertTrue(result, "sort() should succeed in this scenario")

        stranded = [it for it in all_stash_items if it.stash is inv]
        self.assertEqual(
            [], stranded,
            "sort() reported success but left stash items stranded in the "
            "inventory: "
            + str([(it.name, (it.position.x, it.position.y)) for it in stranded]),
        )
        self.assertEqual(0, len(sorter._buffer_tracker.buffered_items))

        # The swap cycle itself must still be resolved.
        self.assertIs(stash, zchest.stash)
        self.assertIs(stash, ychest.stash)
        self.assertEqual(Point(0, 0), zchest.position)
        self.assertEqual(Point(2, 0), ychest.position)


if __name__ == "__main__":
    unittest.main()
