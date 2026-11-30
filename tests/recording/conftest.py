"""Shared fixtures for the recording package: a small protocol and session."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from fall_detection.protocol.loader import protocol_from_mapping
from fall_detection.protocol.model import CollectionProtocol
from fall_detection.recording.engine import (
    EngineConfig,
    HealthReport,
    InputHealth,
    SessionCore,
)
from fall_detection.recording.layout import SessionMetadata, create_session
from fall_detection.recording.plan import initial_plan

ENVIRONMENT = {
    "receiver_ids": {"aa:00:00:00:00:01": "rx-1", "aa:00:00:00:00:02": "rx-2"},
    "radio_inventory": {"transmitter": {"mac": "1a:00:00:00:00:00"}},
    "nominal_rate_hz": 120,
}


def small_protocol(repetitions: int = 2) -> CollectionProtocol:
    """Two blocks with one scenario each; 5/8/5 s timing."""
    return protocol_from_mapping(
        {
            "schema_version": 1,
            "protocol_id": "test-protocol",
            "title": "Test protocol",
            "defaults": {
                "countdown_seconds": 5,
                "action_seconds": 8,
                "recovery_seconds": 5,
            },
            "blocks": [
                {
                    "id": "walk",
                    "title": "Walking",
                    "scenarios": [
                        {
                            "id": "walk-stand",
                            "activity_label": "walk_to_stand",
                            "title": "Walk then stand",
                            "instruction": "Walk, then stand still.",
                            "repetitions": repetitions,
                            "attributes": {"equipment": "none"},
                        }
                    ],
                },
                {
                    "id": "fall",
                    "title": "Falling",
                    "scenarios": [
                        {
                            "id": "stand-fall",
                            "activity_label": "stand_to_fall",
                            "title": "Stand then fall",
                            "instruction": "Fall onto the mattress.",
                            "repetitions": repetitions,
                            "attributes": {"equipment": "mattress"},
                        }
                    ],
                },
            ],
        }
    )


@pytest.fixture
def protocol() -> CollectionProtocol:
    return small_protocol()


@dataclass
class FakeRadio:
    """Radio port returning a fixed coverage."""

    coverage: dict[str, float] = field(
        default_factory=lambda: {"rx-1": 0.98, "rx-2": 0.97}
    )
    calls: list[tuple[int, int]] = field(default_factory=list)

    def quality(self, start_ns: int, end_ns: int) -> dict:
        self.calls.append((start_ns, end_ns))
        return {"coverage": dict(self.coverage)}


@dataclass
class FakeVideo:
    """Video port recording gate changes."""

    gates: list[bool] = field(default_factory=list)

    def set_gate(self, open_: bool) -> None:
        self.gates.append(open_)


SECOND = 1_000_000_000
OK = InputHealth("ok", "all receivers live")


def new_core(
    sessions: Path,
    protocol: CollectionProtocol,
    *,
    mode: str = "guided",
    radio: FakeRadio | None = None,
    video: FakeVideo | None = None,
    config: EngineConfig | None = None,
    start_ns: int = 1_000 * SECOND,
) -> tuple[Path, SessionCore]:
    """Create a session and an opened core whose radio is healthy."""
    root, writer, state = create_session(
        sessions,
        protocol=protocol,
        plan=initial_plan(protocol),
        metadata=SessionMetadata("p01", operator="op"),
        environment=ENVIRONMENT,
        mode=mode,
        video={"device": "/dev/video0"} if video is not None else None,
        clock_ns=lambda: start_ns,
    )
    core = SessionCore(
        writer,
        state,
        config
        or EngineConfig(
            confirmation_required=mode == "guided", auto=mode == "continuous"
        ),
        radio=radio if radio is not None else FakeRadio(),
        video=video,
    )
    core.open(start_ns, resumed=False)
    core.handle(HealthReport("radio", OK), start_ns)
    if video is not None:
        core.handle(HealthReport("video", InputHealth("ok", "camera live")), start_ns)
    return root, core
