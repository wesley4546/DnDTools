"""The mlSortEnabled setting switches between the adaptive model and
deterministic rules, and a missing placement model disables the risk
model too."""

import sys
import unittest
from unittest import mock

sys.path.insert(0, ".")

from src.models import sort as sort_module
from src.models.settings import settings_manager
from src.models.sort_feedback import (
    SortObserver,
    deterministic_workspace_cells,
)


class _FakeStore:
    def __init__(self):
        self.started = []
        self.completed = []

    def record_sort_started(self, **kwargs):
        self.started.append(kwargs)

    def record_sort_completed(self, **kwargs):
        self.completed.append(kwargs)

    def get_risk_training_data(self, limit=0):
        return []


class _FakeModel:
    def __init__(self, has_model):
        self._has_model = has_model
        self.risk_calls = 0

    def has_item_model(self):
        return self._has_model

    def predict_risk(self, features):
        self.risk_calls += 1
        return 0.5

    def recommended_workspace_cells(self, risk, base_min=6, max_extra=12):
        return base_min + round(max_extra * risk)

    def train_risk(self, events, async_=False):
        pass


def _patch_setting(value):
    return mock.patch.object(
        settings_manager, "get",
        lambda key, default=None: value if key == "mlSortEnabled" else default,
    )


def _session(observer):
    return observer.begin_session(
        character_id="c", stash_id=4, pack_mode=False, stack_mode=False,
        features={"stash_total_cells": 240.0, "stash_occupied_cells": 240.0},
    )


class DeterministicSizingTest(unittest.TestCase):
    def test_moderate_fill_uses_base(self):
        for fill in (0.0, 0.3, 0.5, 0.75):
            self.assertEqual(deterministic_workspace_cells(fill), 6, f"fill={fill}")

    def test_ramps_to_max_when_full(self):
        self.assertEqual(deterministic_workspace_cells(1.0), 18)
        values = [deterministic_workspace_cells(f / 100) for f in range(75, 101)]
        self.assertEqual(values, sorted(values))

    def test_out_of_range_inputs_clamped(self):
        self.assertEqual(deterministic_workspace_cells(-0.5), 6)
        self.assertEqual(deterministic_workspace_cells(2.0), 18)
        self.assertEqual(deterministic_workspace_cells(None), 6)


class MlToggleTest(unittest.TestCase):
    def test_setting_off_disables_prediction_and_recording(self):
        model, store = _FakeModel(has_model=True), _FakeStore()
        observer = SortObserver(model=model, event_store=store)
        with _patch_setting(False):
            handle = _session(observer)
            self.assertIsNone(handle.prediction)
            self.assertEqual(model.risk_calls, 0)
            self.assertEqual(store.started, [])
            # Full stash -> deterministic sizing maxes out.
            self.assertEqual(handle.recommended_workspace_cells(), 18)
            handle.finalize(success=True, cancelled=False, failure_reason=None)
            self.assertEqual(store.completed, [])

    def test_no_placement_model_disables_risk_model_too(self):
        model, store = _FakeModel(has_model=False), _FakeStore()
        observer = SortObserver(model=model, event_store=store)
        with _patch_setting(True):
            handle = _session(observer)
            self.assertIsNone(handle.prediction)
            self.assertEqual(model.risk_calls, 0)
            self.assertEqual(store.started, [])
            self.assertEqual(handle.recommended_workspace_cells(), 18)

    def test_setting_on_with_model_uses_risk_path(self):
        model, store = _FakeModel(has_model=True), _FakeStore()
        observer = SortObserver(model=model, event_store=store)
        with _patch_setting(True):
            handle = _session(observer)
            self.assertEqual(handle.prediction, 0.5)
            self.assertEqual(model.risk_calls, 1)
            self.assertEqual(len(store.started), 1)
            # Model-based sizing: 6 + round(12 * 0.5) = 12.
            self.assertEqual(handle.recommended_workspace_cells(), 12)
            handle.finalize(success=True, cancelled=False, failure_reason=None)
            self.assertEqual(len(store.completed), 1)

    def test_sorter_setting_gate(self):
        with _patch_setting(False):
            self.assertFalse(sort_module.StashSorter._ml_sort_enabled())
        with _patch_setting(True):
            self.assertTrue(sort_module.StashSorter._ml_sort_enabled())


if __name__ == "__main__":
    unittest.main()
