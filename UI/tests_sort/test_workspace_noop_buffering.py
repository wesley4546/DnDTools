"""Regression tests for workspace preparation buffering.

Bug: StashSorter.sort() ran WorkspaceManager.ensure_initial_workspace
before any layout plan existed, so a full-but-already-sorted stash paid
up to 2 * max_buffer_moves physical drags (items round-tripped
stash -> inventory -> the exact stash cell they left) even though the
sort needed zero moves.  Compounding it, the eviction candidates were
sorted by area ascending, buffering the items that free the fewest
cells per drag.
"""

import unittest

from src.models import macros
from src.models import sort as sort_module
from src.models.item import Item
from src.models.point import Point
from src.models.storage import Storage, StashType


class _DummySafetyMonitor:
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


class _DummyFeedbackManager:
    def begin_session(self, **kwargs):
        return None


def _make_storage(stash_type, width, height):
    storage = Storage.__new__(Storage)
    storage.stash_type = stash_type
    storage.data = []
    storage.width = width
    storage.height = height
    storage.base_screen_pos = (0, 0)
    storage.size = width * height
    storage.grid = [[0 for _ in range(height)] for _ in range(width)]
    storage.pq = []
    storage._reserved_slots = set()
    return storage


def _place(storage, item):
    for dx in range(item.width):
        for dy in range(item.height):
            storage.grid[item.position.x + dx][item.position.y + dy] = item
    storage.pq.append(item)


def _fill_with_distinct_1x1(stash, start_index=0):
    index = start_index
    for y in range(stash.height):
        for x in range(stash.width):
            if stash.grid[x][y] != 0:
                continue
            item = Item(
                "TestItem%03d_2001" % index,
                "test item %03d" % index,
                2,
                Point(x, y),
                1,
                1,
                stash,
            )
            _place(stash, item)
            index += 1


class WorkspaceBufferingTest(unittest.TestCase):
    def setUp(self):
        self._original_macro = macros.move_from_to_reliable
        self._original_monitor = sort_module.SortSafetyMonitor
        self._original_event_store = sort_module.get_event_store
        self.drags = []

        def _recording_macro(start_stash, start_pos, end_stash, end_pos,
                             start_width=1, start_height=1,
                             end_width=1, end_height=1):
            self.drags.append((
                start_stash, (start_pos.x, start_pos.y),
                end_stash, (end_pos.x, end_pos.y),
            ))

        def _no_event_store():
            raise RuntimeError("event store disabled in tests")

        macros.move_from_to_reliable = _recording_macro
        sort_module.SortSafetyMonitor = _DummySafetyMonitor
        sort_module.get_event_store = _no_event_store

    def tearDown(self):
        macros.move_from_to_reliable = self._original_macro
        sort_module.SortSafetyMonitor = self._original_monitor
        sort_module.get_event_store = self._original_event_store

    def _run_sort(self, stash, inv):
        sorter = sort_module.StashSorter(
            stash, inv, feedback_manager=_DummyFeedbackManager(),
        )
        sorter.learning_manager = None
        return sorter.sort()

    def test_already_sorted_full_stash_needs_zero_drags(self):
        stash = _make_storage(StashType.STORAGE.value, 12, 20)
        inv = _make_storage(StashType.BAG.value, 10, 5)
        _fill_with_distinct_1x1(stash)

        # Phase A: let the sorter arrange the full stash into the exact
        # layout its own planner produces.
        self.assertTrue(self._run_sort(stash, inv))
        self.assertEqual(
            sort_module.WorkspaceManager.count_empty_cells(inv), 50,
            "phase A left items buffered in the inventory",
        )

        # Phase B: the stash already matches the planner's layout, so a
        # second sort must not execute any physical drags.
        self.drags.clear()
        self.assertTrue(self._run_sort(stash, inv))
        self.assertEqual(
            len(self.drags), 0,
            "already-sorted full stash executed %d physical drags: %r"
            % (len(self.drags), self.drags),
        )

    def test_workspace_buffering_frees_cells_with_fewest_drags(self):
        stash = _make_storage(StashType.STORAGE.value, 12, 20)
        inv = _make_storage(StashType.BAG.value, 10, 5)

        big = Item("BigTestItem_2001", "big test item", 2, Point(0, 0), 2, 3, stash)
        _place(stash, big)
        _fill_with_distinct_1x1(stash)

        callbacks = sort_module.SortCallbacks()
        tracker = sort_module.InventoryBufferTracker(inv, callbacks)
        manager = sort_module.WorkspaceManager(stash, inv, tracker, None, callbacks)

        manager.ensure_initial_workspace(6)

        buffered = list(tracker.buffered_items.values())
        self.assertEqual(
            len(buffered), 1,
            "expected the single 2x3 item to be buffered (1 drag), got %d "
            "items: %r" % (len(buffered), buffered),
        )
        self.assertIs(buffered[0], big)


if __name__ == "__main__":
    unittest.main()
