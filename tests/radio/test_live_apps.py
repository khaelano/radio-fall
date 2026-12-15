"""Run both complete Qt applications with offline acquisition and real windows."""

import json
import os
from pathlib import Path
from typing import ClassVar

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
from fake_acquisition import FakeAcquisition
from PySide6 import QtCore, QtWidgets

from fall_detection.radio.live import LiveRadio


@pytest.fixture
def application():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield app
    for widget in app.topLevelWidgets():
        widget.close()
    app.processEvents()
    app.setQuitOnLastWindowClosed(True)


def offline_radio(managers, *, fail_start=False):
    class OfflineAcquisition(FakeAcquisition):
        def __init__(self, config_json):
            super().__init__(config_json)
            managers.append(self)

        def start(self):
            if fail_start:
                raise RuntimeError("partial startup failed")
            super().start()

    return lambda args, **kwargs: LiveRadio(
        args, acquisition_factory=OfflineAcquisition, **kwargs
    )


def visible(application, title):
    return [
        widget
        for widget in application.topLevelWidgets()
        if widget.isVisible() and widget.windowTitle().startswith(title)
    ]


def run_steps(application, steps, *, interval_ms=150, timeout_ms=8000):
    """Run each step on a timer until it returns True; quit after the last."""
    pending = list(steps)
    timed_out = []
    timer = QtCore.QTimer()

    def advance():
        if pending and pending[0]():
            pending.pop(0)
        if not pending:
            timer.stop()

    timer.timeout.connect(advance)
    timer.start(interval_ms)
    watchdog = QtCore.QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: timed_out.append(True) or application.quit())
    watchdog.start(timeout_ms)
    return timer, watchdog, pending, timed_out


# -- csi-live ----------------------------------------------------------------


@pytest.mark.parametrize("fail_start", [False, True])
def test_live_view_closes_inputs_and_windows(
    fail_start, tmp_path, monkeypatch, application
):
    from fall_detection.apps.live import app as command

    managers = []
    monkeypatch.setattr(
        command, "LiveRadio", offline_radio(managers, fail_start=fail_start)
    )
    seen = []

    def close_console():
        windows = visible(application, "CSI live")
        if not windows:
            return False
        window = windows[0]
        tabs = [
            tabs.tabText(index)
            for tabs in window.findChildren(QtWidgets.QTabWidget)
            for index in range(tabs.count())
        ]
        banners = [
            label.text()
            for label in window.findChildren(QtWidgets.QLabel)
            if label.isVisible() and "Could not start" in label.text()
        ]
        seen.append((tabs, banners))
        window.close()
        return True

    timer, watchdog, pending, timed_out = run_steps(application, [close_console])
    try:
        assert command.main(["--output-dir", str(tmp_path)]) == 0
    finally:
        timer.stop()
        watchdog.stop()
    assert not pending and not timed_out
    tabs, banners = seen[0]
    if fail_start:
        # The error stays in the window; the user can fix it and retry.
        assert banners and "partial startup failed" in banners[0]
    else:
        assert "CSI gaps" in tabs and not banners
    assert managers[0].stopped == 1
    assert not any(widget.isVisible() for widget in application.topLevelWidgets())


class FakeDetector:
    instances: ClassVar[list] = []

    def __init__(self, config):
        self.config = config
        self.started = self.stopped = 0
        FakeDetector.instances.append(self)

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def poll(self, maximum):
        return json.dumps(
            [{"model_id": "pcspec_gru-4s", "score": 0.9, "end_ns": 5, "center_ns": 4}]
        )

    def health(self):
        return json.dumps(
            {"state": "running", "clock_ns": 5, "generation": 1, "source": "gateway"}
        )

    def stream(self, after_seq, limit=4096):
        metadata = {"seq": after_seq, "generation": [], "round": [], "receiver": []}
        return json.dumps(metadata), b""

    def preview(self, model, after_end_ns=0):
        return None


def test_live_window_hands_the_gateway_between_view_and_detection(
    tmp_path, application
):
    from fall_detection.apps.live.app import parser
    from fall_detection.apps.live.window import LiveWindow

    model_root = tmp_path / "models"
    (model_root / "pcspec_gru").mkdir(parents=True)
    (model_root / "pcspec_gru" / "manifest.json").write_text(
        json.dumps(
            {
                "exports": [
                    {
                        "model": "pcspec_gru",
                        "duration_seconds": 4,
                        "sha256": "a",
                        "normalizer_sha256": "b",
                    }
                ]
            }
        )
    )
    (model_root / "pcspec_gru" / "pcspec_gru-4s.onnx").touch()
    args = parser().parse_args(
        ["--output-dir", str(tmp_path / "out"), "--model-root", str(model_root)]
    )
    managers = []
    configs = []

    def build_config(args, models):
        output = tmp_path / "out" / f"native-{len(configs)}"
        configs.append(models)
        return {
            "models": models,
            "model_root": str(model_root),
            "output_dir": str(output),
            "hop_ms": 250,
            "delivery_grace_ms": 900,
            "minimum_coverage": 0.7,
        }

    FakeDetector.instances.clear()
    live = LiveWindow(
        args,
        radio_factory=offline_radio(managers),
        backend_factory=FakeDetector,
        build_config=build_config,
        inference_problem=None,
        source_text="gateway",
    )
    try:
        assert live.model_actions["pcspec_gru-4s"].isEnabled()
        # A model without an exported bundle cannot be chosen.
        assert not live.model_actions["pcspec_gru-6s"].isEnabled()
        live.apply()
        assert live.running == () and managers[0].started == 1
        assert live.mode_badge.text() == "LIVE VIEW"
        assert not live.apply_button.isEnabled()

        live.set_selection(["pcspec_gru-4s"])
        assert live.apply_button.text() == "Start detection"
        live.apply()
        # The live view released the gateway before the detector opened it.
        assert managers[0].stopped == 1
        assert live.running == ("pcspec_gru-4s",) and configs == [["pcspec_gru-4s"]]
        assert FakeDetector.instances[0].started == 1
        assert live.pages.currentWidget() is live.detection.widget
        assert live.mode_badge.text().startswith("DETECTING")
        live.tick()
        assert live.detection.table.item(0, 1).text() == "fall candidate"
        assert "FALL DETECTED" in live.detection.verdict_banner.text()
        assert "pcspec_gru-4s" in live.detection.verdict_banner.text()

        live.set_selection([])
        assert live.apply_button.text() == "Switch to live view"
        live.apply()
        assert FakeDetector.instances[0].stopped == 1
        assert live.running == () and managers[1].started == 1
        assert live.pages.currentWidget() is live.view_page
    finally:
        live.shutdown()
    assert managers[1].stopped == 1


def test_live_verdict_needs_every_model_for_no_fall():
    from fall_detection.apps.live.detection import verdict

    assert verdict({}) == "unknown"
    assert verdict({"a": "non-candidate", "b": "non-candidate"}) == "no-fall"
    assert verdict({"a": "non-candidate", "b": "fall candidate"}) == "fall"
    assert verdict({"a": "fall candidate", "b": "unknown: stale"}) == "fall"
    assert verdict({"a": "non-candidate", "b": "waiting"}) == "unknown"


def test_live_selection_text_names_the_next_action():
    from fall_detection.apps.live.window import apply_text, selection_text

    assert selection_text(()) == "None — view live data"
    assert selection_text(("pcspec_gru-4s", "pcspec_gru-4s")) == "pcspec_gru-4s +1"
    assert apply_text((), ("pcspec_gru-4s",)) == "Start detection"
    assert apply_text(("pcspec_gru-4s",), ()) == "Switch to live view"
    assert (
        apply_text(("pcspec_gru-4s",), ("pctcn-4s",)) == "Restart with selection"
    )
    assert apply_text(None, ()) == "Start live view"


def test_live_outputs_stay_outside_dvc_tracked_raw_data():
    from fall_detection.apps.live.app import parser
    from fall_detection.apps.live.detection import DETECTOR_OUTPUT_ROOT
    from fall_detection.apps.live.window import view_output_dir

    output = view_output_dir(parser().parse_args([]))
    assert output == Path("data/experiments/viewer")
    for path in (output, DETECTOR_OUTPUT_ROOT):
        assert not path.is_relative_to("data/raw")
