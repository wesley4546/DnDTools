"""Transfer mode must not treat a Supplied item's bag cell as empty.

sort_stash(include_inventory=True) previously filtered Supplied
(lootState 1) items out of the inventory model entirely, so the bag
cells they physically occupy were modeled as empty and the sorter
parked stash items onto them — a physical drag onto an occupied cell.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

from src.models import macros
from src.models import sort as sort_module
from src.models import stash_manager as stash_manager_module
from src.models.stash_manager import StashManager


DESIGN_STR = "DesignDataItem:Id_Item_BadgerPendant_3001"  # 1x1, non-stackable
SUPPLIED_SLOT = 49  # bag cell (9, 4) — first cell find_empty_slot scans
SUPPLIED_CELL = (9, 4)


def _raw_item(slot_id, loot_state):
    return {
        "itemId": DESIGN_STR,
        "slotId": slot_id,
        "itemCount": 1,
        "lootState": loot_state,
    }


class _FakeWindow:
    title = "Dark and Darker  "

    def activate(self):
        pass


class _FakeSettings:
    def get(self, key, default=None):
        if key == "autoStashSelection":
            return False
        return default


class _FakeOverlaySession:
    finished = True

    def wait_for_countdown(self):
        return True

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None
        return _noop


class _FakeSafetyMonitor:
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


class SuppliedBagSlotReservedTest(unittest.TestCase):
    def setUp(self):
        self.recorded_moves = []

        def record_move(start_stash, start_pos, end_stash, end_pos,
                        start_width=1, start_height=1,
                        end_width=1, end_height=1):
            self.recorded_moves.append((
                start_stash, (start_pos.x, start_pos.y),
                end_stash, (end_pos.x, end_pos.y),
                end_width, end_height,
            ))

        patchers = [
            mock.patch.object(macros, "move_from_to_reliable", record_move),
            mock.patch.object(
                macros, "get_screen_positions",
                lambda: {"stash": (0, 0), "inv": (0, 0)},
            ),
            mock.patch.object(macros, "get_game_window_mode",
                              lambda: 1, create=True),
            mock.patch.object(macros, "settings_manager", _FakeSettings(),
                              create=True),
            mock.patch.object(macros, "tap_alt", lambda: None, create=True),
            mock.patch.object(macros, "has_calibration_saved",
                              lambda: False, create=True),
            mock.patch.object(sort_module, "SortSafetyMonitor",
                              _FakeSafetyMonitor),
            mock.patch.object(sort_module, "get_sort_feedback_manager",
                              lambda: None),
            mock.patch.object(sort_module, "get_sort_learning_manager",
                              lambda: None),
            mock.patch.object(stash_manager_module.gw, "getAllWindows",
                              lambda: [_FakeWindow()]),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _build_manager(self, char_id, packet):
        tmp_dir = tempfile.mkdtemp(prefix="dndtools_test_")
        with open(os.path.join(tmp_dir, f"{char_id}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(packet, f)
        manager = StashManager(resource_dir=tmp_dir, defer_loading=True)
        manager.data_dir = tmp_dir
        parsed = stash_manager_module.parse_stashes(packet)
        manager.characters_cache[char_id] = {
            "stashes": {str(k): v for k, v in parsed.items()},
        }
        manager._generate_previews = lambda character_id: None
        return manager

    def test_supplied_item_cell_is_never_used_as_buffer_space(self):
        # Bag: two normal items plus a Supplied (lootState 1) item in the
        # bottom-right slot — the first cell find_empty_slot would pick.
        bag_items = [
            _raw_item(0, 3),
            _raw_item(1, 3),
            _raw_item(SUPPLIED_SLOT, 1),
        ]
        # Stash 30 (12x20 = 240 cells) filled to 236 items: only 4 free
        # cells, below the 6-cell workspace target, so the sorter must
        # park stash items into the bag during the sort.
        stash_items = [_raw_item(slot, 3) for slot in range(236)]
        packet = {
            "characterDataBase": {
                "characterId": 111,
                "CharacterStorageInfos": [
                    {"inventoryId": 2, "CharacterStorageItemList": bag_items},
                    {"inventoryId": 30, "CharacterStorageItemList": stash_items},
                ],
            }
        }
        manager = self._build_manager("111", packet)

        result = manager.sort_stash(
            "111", "30",
            overlay_session=_FakeOverlaySession(),
            include_inventory=True,
        )
        success = result[0]

        offending = []
        supplied_moved = []
        for start_stash, start_cell, end_stash, end_cell, ew, eh in self.recorded_moves:
            if (
                getattr(end_stash, "stash_type", None) == 2
                and end_cell[0] <= SUPPLIED_CELL[0] < end_cell[0] + ew
                and end_cell[1] <= SUPPLIED_CELL[1] < end_cell[1] + eh
            ):
                offending.append((start_cell, end_cell))
            if (
                getattr(start_stash, "stash_type", None) == 2
                and start_cell == SUPPLIED_CELL
            ):
                supplied_moved.append((start_cell, end_cell))

        self.assertTrue(success, "sort_stash should succeed in transfer mode")
        self.assertEqual(
            [], offending,
            "physical drags dropped items onto the bag cell occupied by "
            "the Supplied item: %r" % (offending,),
        )
        self.assertEqual(
            [], supplied_moved,
            "the Supplied item itself must never be moved: %r"
            % (supplied_moved,),
        )


if __name__ == "__main__":
    unittest.main()
