"""Choose a protocol, participant, and optional camera before opening inputs."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtWidgets

from fall_detection.protocol.loader import load_protocol, select_blocks
from fall_detection.recording.layout import DataPaths, SessionMetadata
from fall_detection.recording.plan import continuous_protocol, initial_plan
from fall_detection.recording.runner import NewSession
from fall_detection.recording.video import VideoConfig

from .widgets import button, label

DEFAULT_PROTOCOL = (
    Path(__file__).resolve().parents[4] / "configs/collection/fall_simple.json"
)


class NewSessionDialog(QtWidgets.QDialog):
    """Canceling this form creates no session and opens no hardware."""

    def __init__(self, paths: DataPaths, args, parent=None) -> None:
        super().__init__(parent)
        self.paths, self.args = paths, args
        self.request: NewSession | None = None
        self.protocol = None
        self.setWindowTitle("New recording session")
        self.resize(640, 680)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(label("Plan the recording", size=22, bold=True))
        form = QtWidgets.QFormLayout()
        self.continuous = QtWidgets.QCheckBox("Continuous non-fall activity")
        form.addRow("Mode", self.continuous)
        protocol_row = QtWidgets.QHBoxLayout()
        self.protocol_path = QtWidgets.QLineEdit(str(args.protocol or DEFAULT_PROTOCOL))
        protocol_row.addWidget(self.protocol_path)
        button("Browse…", self.browse, protocol_row)
        form.addRow("Protocol", protocol_row)
        self.blocks = QtWidgets.QListWidget()
        self.blocks.setMaximumHeight(150)
        form.addRow("Blocks", self.blocks)
        self.segment = QtWidgets.QDoubleSpinBox()
        self.segment.setRange(0.1, 3600)
        self.segment.setValue(args.segment_seconds)
        self.segments = QtWidgets.QSpinBox()
        self.segments.setRange(1, 10000)
        self.segments.setValue(args.segments)
        form.addRow("Segment seconds", self.segment)
        form.addRow("Segments", self.segments)
        self.participant = QtWidgets.QLineEdit(args.participant or "")
        self.operator = QtWidgets.QLineEdit()
        self.location = QtWidgets.QLineEdit()
        self.notes = QtWidgets.QPlainTextEdit()
        self.notes.setMaximumHeight(70)
        for title, widget in (
            ("Participant", self.participant),
            ("Operator", self.operator),
            ("Location", self.location),
            ("Notes", self.notes),
        ):
            form.addRow(title, widget)
        self.camera = QtWidgets.QCheckBox("Record synchronized video")
        self.camera.setChecked(bool(args.camera))
        self.device = QtWidgets.QLineEdit(
            args.camera or ("test:" if args.simulate else "/dev/video0")
        )
        form.addRow("Camera", self.camera)
        self.camera_settings = [QtWidgets.QSpinBox() for _ in range(3)]
        video_row = QtWidgets.QHBoxLayout()
        for spin, name, value, maximum in zip(
            self.camera_settings,
            ("Width", "Height", "Frames per second"),
            (args.video_width, args.video_height, args.video_fps),
            (7680, 4320, 120),
            strict=True,
        ):
            spin.setRange(1, maximum)
            spin.setValue(value)
            spin.setAccessibleName(name)
            video_row.addWidget(label(name))
            video_row.addWidget(spin)
            self.camera.toggled.connect(spin.setEnabled)
            spin.setEnabled(self.camera.isChecked())
        form.addRow("Device", self.device)
        form.addRow("Video format", video_row)
        layout.addLayout(form)
        self.error = label()
        self.error.setStyleSheet("color: #c04f4f")
        layout.addWidget(self.error)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Start session")
        buttons.accepted.connect(self.create_request)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.protocol_path.editingFinished.connect(self.load)
        self.continuous.toggled.connect(self.mode_changed)
        self.camera.toggled.connect(self.device.setEnabled)
        self.continuous.setChecked(args.continuous)
        self.mode_changed()
        self.device.setEnabled(self.camera.isChecked())
        self.load()

    def browse(self) -> None:
        """Choose and validate a protocol file."""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Protocol", str(DEFAULT_PROTOCOL.parent), "JSON (*.json)"
        )
        if path:
            self.protocol_path.setText(path)
            self.load()

    def load(self) -> None:
        """Read protocol definitions without starting a recording."""
        self.blocks.clear()
        self.protocol = None
        try:
            self.protocol = load_protocol(Path(self.protocol_path.text()))
            for block_id, title, scenarios in self.protocol.blocks:
                item = QtWidgets.QListWidgetItem(
                    f"{title} · {sum(s.repetitions for s in scenarios)} trials",
                    self.blocks,
                )
                item.setData(QtCore.Qt.UserRole, block_id)
                item.setCheckState(QtCore.Qt.Checked)
            self.error.clear()
        except (OSError, ValueError) as exc:
            self.error.setText(str(exc))

    def mode_changed(self) -> None:
        """Show protocol or continuous settings according to mode."""
        continuous = self.continuous.isChecked()
        self.protocol_path.setEnabled(not continuous)
        self.blocks.setEnabled(not continuous)
        self.segment.setEnabled(continuous)
        self.segments.setEnabled(continuous)

    def create_request(self) -> None:
        """Validate the form and return an immutable recording request."""
        try:
            if not self.participant.text().strip():
                raise ValueError("Enter a participant id.")
            continuous = self.continuous.isChecked()
            if continuous:
                protocol = continuous_protocol(
                    self.segment.value(), self.segments.value()
                )
            else:
                if self.protocol is None:
                    raise ValueError("Choose a valid protocol.")
                protocol = select_blocks(
                    self.protocol,
                    [
                        self.blocks.item(row).data(QtCore.Qt.UserRole)
                        for row in range(self.blocks.count())
                        if self.blocks.item(row).checkState() == QtCore.Qt.Checked
                    ],
                )
            self.request = NewSession(
                self.paths.sessions,
                protocol,
                None if continuous else str(Path(self.protocol_path.text()).resolve()),
                tuple(initial_plan(protocol)),
                SessionMetadata(
                    self.participant.text(),
                    self.operator.text(),
                    self.location.text(),
                    self.notes.toPlainText(),
                ),
                continuous,
                VideoConfig(
                    self.device.text().strip(),
                    *(spin.value() for spin in self.camera_settings),
                )
                if self.camera.isChecked()
                else None,
            )
        except (ValueError, OSError) as exc:
            self.error.setText(str(exc))
            return
        self.accept()
