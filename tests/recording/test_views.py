"""Console and performer views computed from engine snapshots."""

from __future__ import annotations

from fall_detection.protocol.model import Scenario
from fall_detection.recording.engine import ConfirmAction, StartTrial
from fall_detection.recording.views import console_view, performer_view, setup_change

from .conftest import SECOND, new_core

T0 = 1_000 * SECOND


def _scenario(equipment, chair=None):
    attributes = {"equipment": equipment}
    if chair:
        attributes["chair_direction"] = chair
    return Scenario("s", "x", "t", "i", 5, 8, 5, 1, "b", "B", attributes)


def test_setup_change_lists_what_to_move():
    assert setup_change(_scenario("none"), _scenario("chair", "left")) == (
        "Add the chair; turn the chair to face left"
    )
    assert (
        setup_change(
            _scenario("chair", "left"), _scenario("chair_and_mattress", "back")
        )
        == "Add the mattress; turn the chair to face back"
    )
    assert setup_change(
        _scenario("chair_and_mattress", "back"), _scenario("mattress")
    ) == ("Remove the chair")
    assert setup_change(_scenario("mattress"), _scenario("mattress")) is None


def test_views_follow_the_trial(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    view = console_view(core.snapshot(T0))
    assert view.phase == "ready" and view.primary.label == "Start trial"
    assert view.primary.enabled and view.title == "Walk then stand"
    assert [row.status for row in view.queue] == [
        "current",
        "pending",
        "pending",
        "pending",
    ]
    assert view.queue[2].setup_change == "Add the mattress"
    core.handle(StartTrial(), T0 + SECOND)
    view = console_view(core.snapshot(T0 + 2 * SECOND))
    assert view.phase == "countdown" and not view.primary.enabled
    assert performer_view(core.snapshot(T0 + 2 * SECOND)).word == "GET READY"
    core.tick(T0 + 6 * SECOND)
    view = console_view(core.snapshot(T0 + 7 * SECOND))
    assert view.phase == "action" and view.primary.command is ConfirmAction
    assert view.primary.enabled
    assert performer_view(core.snapshot(T0 + 7 * SECOND)).word == "GO"
    core.handle(ConfirmAction(), T0 + 8 * SECOND)
    core.tick(T0 + 13 * SECOND)
    view = console_view(core.snapshot(T0 + 13 * SECOND))
    assert view.phase == "review" and view.review.measuring
    assert view.review.confirmed_after_s == 2.0
    core.tick(T0 + 14 * SECOND)
    view = console_view(core.snapshot(T0 + 14 * SECOND))
    assert not view.review.measuring and view.primary.enabled
    assert dict(view.review.coverage) == {"rx-1": 0.98, "rx-2": 0.97}


def test_waiting_explains_what_blocks_the_start(tmp_path, protocol):
    from fall_detection.recording.engine import HealthReport, InputHealth

    _root, core = new_core(tmp_path, protocol)
    core.handle(HealthReport("radio", InputHealth("error", "rx-3 silent")), T0)
    view = console_view(core.snapshot(T0))
    assert view.phase == "waiting" and not view.primary.enabled
    assert "rx-3 silent" in view.blocking
