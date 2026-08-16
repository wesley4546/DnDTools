"""Regression test: ensure_area_available must not park blockers back into
the rectangle it is clearing.

Bug: WorkspaceManager.ensure_area_available relocates blockers via
Storage.find_empty_slot, which knows nothing about the rectangle being
cleared. In a crowded stash the freshly-vacated rectangle cells are the
best (or only) free cells, so blockers get parked INTO the rectangle and
the function still returns True. The subsequent Storage.move then stamps
the target item over them, leaving overlapping items with stale positions
and a recorded physical drag onto occupied cells.
"""

import sys
import types
import unittest

# Stub out src.models.macros before anything under src.models is imported:
# the real module drives pyautogui and reads screen positions.
_macros_stub = types.ModuleType("src.models.macros")
_macros_stub.get_screen_positions = lambda: {"stash": (0, 0), "inv": (0, 0)}
_recorded_drags = []


def _record_move(start_stash, start_pos, end_stash, end_pos, *args, **kwargs):
    _recorded_drags.append(((start_pos.x, start_pos.y), (end_pos.x, end_pos.y)))


_macros_stub.move_from_to_reliable = _record_move


class _MacroCancelled(Exception):
    pass


_macros_stub.MacroCancelled = _MacroCancelled
sys.modules["src.models.macros"] = _macros_stub

from src.models.item import Item
from src.models.point import Point
from src.models.storage import Storage
from src.models.sort import (
    BlockerResolver,
    InventoryBufferTracker,
    PlanState,
    SortCallbacks,
    WorkspaceManager,
)


def _place(stash, item):
    """Stamp an item into the stash grid the way Storage.load does."""
    for dx in range(item.width):
        for dy in range(item.height):
            stash.grid[item.position.x + dx][item.position.y + dy] = item
    stash.pq.append(item)


def _make_item(name, pos, width=1, height=1, stash=None):
    return Item(
        item_id=f"DesignDataItem:Id_Item_{name}_2001",
        name=name,
        rarity=2,
        position=pos,
        width=width,
        height=height,
        stash=stash,
    )


def _make_workspace_manager(stash, inv=None):
    """Wire WorkspaceManager exactly as StashSorter does (sort.py ~1357-1379)."""
    callbacks = SortCallbacks()
    plan_state = PlanState()
    buffer_tracker = InventoryBufferTracker(inv, callbacks)
    blocker_resolver = BlockerResolver(stash, inv, plan_state, buffer_tracker, callbacks)
    workspace_mgr = WorkspaceManager(stash, inv, buffer_tracker, blocker_resolver, callbacks)
    blocker_resolver.set_workspace_manager(workspace_mgr)
    return workspace_mgr


def _items_inside_rect(stash, origin, width, height, exclude):
    found = {}
    for dx in range(width):
        for dy in range(height):
            occupant = stash.grid[origin.x + dx][origin.y + dy]
            if occupant != 0 and occupant is not exclude:
                found[(origin.x + dx, origin.y + dy)] = occupant
    return found


class EnsureAreaAvailableReparkTest(unittest.TestCase):
    def setUp(self):
        del _recorded_drags[:]

    def _build_crowded_stash(self, free_outside):
        """12x20 stash, 2x2 chest at (0,0), 1x1 blockers on the bottom-right
        2x2 target rect at (10,18)/(11,18), rect cells (10,19)/(11,19) free.
        Every other cell holds a 1x1 filler except the cells listed in
        free_outside, which are left empty."""
        stash = Storage(4, [])  # STORAGE: 12x20
        chest = _make_item("Chest", Point(0, 0), width=2, height=2, stash=stash)
        _place(stash, chest)

        target = Point(10, 18)
        blocker_a = _make_item("Bandage", Point(10, 18), stash=stash)
        blocker_b = _make_item("Lockpick", Point(11, 18), stash=stash)
        _place(stash, blocker_a)
        _place(stash, blocker_b)

        free_cells = set(free_outside) | {(10, 19), (11, 19)}
        filler_no = 0
        for x in range(stash.width):
            for y in range(stash.height):
                if stash.grid[x][y] != 0 or (x, y) in free_cells:
                    continue
                filler_no += 1
                filler = _make_item(f"Filler{filler_no}", Point(x, y), stash=stash)
                _place(stash, filler)

        return stash, chest, target, blocker_a, blocker_b

    def test_blockers_not_parked_inside_cleared_rect(self):
        # Free cells exist both inside the target rect and outside it.
        # find_empty_slot scans bottom-right first, so the unfixed code parks
        # both blockers straight back into the rect it is clearing.
        stash, chest, target, blocker_a, blocker_b = self._build_crowded_stash(
            free_outside={(0, 2), (1, 2)}
        )
        mgr = _make_workspace_manager(stash, inv=None)

        result = mgr.ensure_area_available(chest, target, None)

        self.assertTrue(result, "area clearing should succeed: two free cells exist outside the rect")
        leftovers = _items_inside_rect(stash, target, chest.width, chest.height, exclude=chest)
        self.assertEqual(
            {}, leftovers,
            "ensure_area_available returned True with items still inside the "
            f"target rectangle: {leftovers}",
        )

        # The follow-up move (sort.py _move_item_to_target) must not overlap anything.
        stash.move(chest, target, stash)
        for item in (blocker_a, blocker_b, chest):
            for dx in range(item.width):
                for dy in range(item.height):
                    occupant = stash.grid[item.position.x + dx][item.position.y + dy]
                    self.assertIs(
                        occupant, item,
                        f"{item.name} position {item.position} is stale: grid holds {occupant!r}",
                    )

    def test_returns_false_when_only_free_cells_are_inside_rect(self):
        # Only free cells are inside the rect and there is no inventory:
        # clearing is impossible, so the function must not report success.
        stash, chest, target, _, _ = self._build_crowded_stash(free_outside=set())
        mgr = _make_workspace_manager(stash, inv=None)

        result = mgr.ensure_area_available(chest, target, None)

        leftovers = _items_inside_rect(stash, target, chest.width, chest.height, exclude=chest)
        if result:
            self.assertEqual(
                {}, leftovers,
                "ensure_area_available returned True with items still inside the "
                f"target rectangle: {leftovers}",
            )

    def test_reservations_are_released_afterwards(self):
        stash, chest, target, _, _ = self._build_crowded_stash(free_outside={(0, 2), (1, 2)})
        mgr = _make_workspace_manager(stash, inv=None)
        mgr.ensure_area_available(chest, target, None)
        self.assertEqual(set(), stash._reserved_slots)


if __name__ == "__main__":
    unittest.main()
