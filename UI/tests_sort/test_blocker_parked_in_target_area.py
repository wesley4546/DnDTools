"""Regression test: ensure_area_available must not park blockers inside the
rectangle it is clearing.

When inventory cannot take a blocker, WorkspaceManager.ensure_area_available
relocates it within the stash. If the chosen slot lies inside the target
rectangle currently being cleared, the loop later skips the blocker (it is in
moved_items), ensure_area_available returns True with the area still occupied,
and the subsequent unconditional Storage.move stamps the sorted item over the
blocker's grid cells - leaving the blocker "shadowed" (present in pq with a
position whose grid cell holds another item) and recording a physically
invalid drag sequence.

Run from the UI directory:
    python -m unittest tests_sort.test_blocker_parked_in_target_area
"""

import unittest
from unittest import mock

from src.models import macros


def _fake_screen_positions():
    return {"stash": (0, 0), "inv": (0, 0)}


class EnsureAreaAvailableTargetRectTest(unittest.TestCase):
    def setUp(self):
        self.recorded_drags = []

        def _record_drag(start_stash, start_pos, end_stash, end_pos, *args, **kwargs):
            self.recorded_drags.append(
                ((start_pos.x, start_pos.y), (end_pos.x, end_pos.y))
            )

        patches = [
            mock.patch.object(macros, "get_screen_positions", _fake_screen_positions),
            mock.patch.object(macros, "move_from_to_reliable", _record_drag),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _build(self, free_cells, blocker_pos, chest_pos):
        """Build a 12x20 stash where every cell is filled with 1x1 items except
        `free_cells`, with a 1x1 blocker at `blocker_pos` and a 2x2 chest at
        `chest_pos`. Returns (stash, workspace_manager, chest, blocker)."""
        from src.models.item import Item
        from src.models.point import Point
        from src.models.storage import Storage, StashType
        from src.models.sort import (
            BlockerResolver,
            InventoryBufferTracker,
            PlanState,
            SortCallbacks,
            WorkspaceManager,
        )

        stash = Storage(StashType.STORAGE.value, [])  # 12x20, empty

        def place(name, x, y, w=1, h=1):
            item = Item(f"{name}_2001", name, 2, Point(x, y), w, h, stash)
            for dx in range(w):
                for dy in range(h):
                    stash.grid[x + dx][y + dy] = item
            return item

        chest = place("BigChest", chest_pos[0], chest_pos[1], 2, 2)
        blocker = place("Blocker", blocker_pos[0], blocker_pos[1])

        chest_cells = {
            (chest_pos[0] + dx, chest_pos[1] + dy)
            for dx in range(2)
            for dy in range(2)
        }
        n = 0
        for x in range(stash.width):
            for y in range(stash.height):
                if (x, y) in free_cells or (x, y) in chest_cells:
                    continue
                if (x, y) == blocker_pos:
                    continue
                place(f"Filler{n}", x, y)
                n += 1

        callbacks = SortCallbacks()
        plan_state = PlanState()
        tracker = InventoryBufferTracker(None, callbacks)
        resolver = BlockerResolver(stash, None, plan_state, tracker, callbacks)
        mgr = WorkspaceManager(stash, None, tracker, resolver, callbacks)
        resolver.set_workspace_manager(mgr)
        return stash, mgr, chest, blocker

    @staticmethod
    def _rect_cells(target, item):
        return {
            (target.x + dx, target.y + dy)
            for dx in range(item.width)
            for dy in range(item.height)
        }

    def test_blocker_not_parked_inside_target_rectangle(self):
        """Free cells exist both inside and outside the target rectangle; the
        blocker must be parked outside and the area genuinely cleared."""
        from src.models.point import Point

        target = Point(10, 18)
        # Free: the 3 uncleared cells of the 2x2 rectangle at (10,18), plus one
        # cell outside it. find_empty_slot scans bottom-right first, so on
        # buggy code it picks (11,19) - inside the rectangle being cleared.
        stash, mgr, chest, blocker = self._build(
            free_cells={(11, 18), (10, 19), (11, 19), (5, 5)},
            blocker_pos=(10, 18),
            chest_pos=(0, 0),
        )

        result = mgr.ensure_area_available(chest, target, None)

        self.assertTrue(result, "ensure_area_available should succeed here")
        rect = self._rect_cells(target, chest)
        self.assertNotIn(
            (blocker.position.x, blocker.position.y),
            rect,
            "blocker was parked inside the rectangle being cleared",
        )
        for (x, y) in rect:
            self.assertIn(
                stash.grid[x][y],
                (0, chest),
                f"target cell ({x}, {y}) still occupied by "
                f"{stash.grid[x][y]!r} after ensure_area_available returned True",
            )

        # The exact sequence of _move_item_to_target (sort.py): after
        # ensure_area_available returns True the move is unconditional.
        chest.stash.move(chest, target, stash)

        # The blocker must not be shadowed: its grid cell must hold it.
        self.assertIs(
            stash.grid[blocker.position.x][blocker.position.y],
            blocker,
            "blocker is shadowed: its position points at a grid cell "
            "occupied by another item",
        )

    def test_never_reports_cleared_area_still_occupied(self):
        """With no free cells outside the rectangle and no inventory, clearing
        cannot succeed - returning True with the area occupied corrupts the
        stash. Failing (False) is acceptable; lying (True) is not."""
        from src.models.point import Point

        target = Point(10, 18)
        stash, mgr, chest, blocker = self._build(
            free_cells={(11, 18), (10, 19), (11, 19)},
            blocker_pos=(10, 18),
            chest_pos=(0, 0),
        )

        result = mgr.ensure_area_available(chest, target, None)

        if result:
            for (x, y) in self._rect_cells(target, chest):
                self.assertIn(
                    stash.grid[x][y],
                    (0, chest),
                    "ensure_area_available returned True but target cell "
                    f"({x}, {y}) is still occupied by {stash.grid[x][y]!r}",
                )


if __name__ == "__main__":
    unittest.main()
