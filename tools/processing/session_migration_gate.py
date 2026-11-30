"""Fingerprint what analysis reads from sessions, to gate the format-3 migration.

Run once with the old code (``snapshot``) and once with the new code on the
converted sessions, then ``compare`` the two JSON files. For every session the
fingerprint holds the attempts and phases tables (as records) and a SHA-256 of
every attempt's packet table per receiver, built through the public
``load_analysis_session`` API that notebooks use.

Usage::

    uv run --no-sync python tools/processing/session_migration_gate.py snapshot \
        out.json data/raw/sessions/<id>.zip [...]
    uv run --no-sync python tools/processing/session_migration_gate.py compare \
        old.json new.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pyarrow as pa

from fall_detection.analysis.session_frames import load_analysis_session

STATUS_ALIASES = {"pending_review": "undecided", "recording": "incomplete"}
"""Schema-2 statuses and their format-3 names."""


def _table_hash(table: pa.Table) -> str:
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table.combine_chunks())
    return hashlib.sha256(sink.getvalue().to_pybytes()).hexdigest()


def _records(frame) -> list[dict]:
    rows = json.loads(frame.to_json(orient="records"))
    for row in rows:
        if "status" in row:
            row["status"] = STATUS_ALIASES.get(row["status"], row["status"])
        if isinstance(row.get("receiver_ids"), list):
            row["receiver_ids"] = sorted(row["receiver_ids"])
    return rows


def snapshot(output: Path, sources: list[Path], frames_root: Path) -> None:
    """Write the fingerprint of every source to ``output``."""
    result = {}
    for source in sources:
        name = source.name.removesuffix(".zip")
        print(f"{name}: loading", flush=True)
        session = load_analysis_session(source, frames_root / name)
        attempts = session.attempts
        packets = {}
        for row in attempts.itertuples(index=False):
            for receiver in sorted(row.receiver_ids):
                table = session.packets(row.attempt_key, receiver)
                packets[f"{row.attempt_key}|{receiver}"] = [
                    table.num_rows,
                    _table_hash(table),
                ]
        result[name] = {
            "attempts": _records(attempts),
            "phases": _records(session.phases),
            "packets": packets,
        }
        print(
            f"{name}: {len(attempts)} attempts, {len(packets)} recordings", flush=True
        )
    output.write_text(json.dumps(result, indent=1, sort_keys=True))


def compare(old_path: Path, new_path: Path) -> int:
    """Print every difference; return 1 if any."""
    old, new = json.loads(old_path.read_text()), json.loads(new_path.read_text())
    problems = []
    for name in sorted(set(old) | set(new)):
        if name not in old or name not in new:
            problems.append(f"{name}: present in only one snapshot")
            continue
        for part in ("attempts", "phases", "packets"):
            if old[name][part] != new[name][part]:
                left, right = old[name][part], new[name][part]
                if isinstance(left, dict):
                    keys = sorted(
                        k for k in set(left) | set(right) if left.get(k) != right.get(k)
                    )
                    problems.append(
                        f"{name}: {part} differ for {len(keys)} keys, e.g. {keys[:3]}"
                    )
                else:
                    for index, (a, b) in enumerate(zip(left, right, strict=False)):
                        if a != b:
                            diff = {
                                k: (a.get(k), b.get(k))
                                for k in set(a) | set(b)
                                if a.get(k) != b.get(k)
                            }
                            problems.append(f"{name}: {part}[{index}] differs: {diff}")
                            break
                    if len(left) != len(right):
                        problems.append(
                            f"{name}: {part} has {len(left)} vs {len(right)} rows"
                        )
    for problem in problems:
        print(problem)
    print("identical" if not problems else f"{len(problems)} difference(s)")
    return 1 if problems else 0


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    take = commands.add_parser("snapshot")
    take.add_argument("output", type=Path)
    take.add_argument("sources", type=Path, nargs="+")
    take.add_argument("--frames-root", type=Path, default=Path("data/interim/frames"))
    check = commands.add_parser("compare")
    check.add_argument("old", type=Path)
    check.add_argument("new", type=Path)
    args = parser.parse_args()
    if args.command == "snapshot":
        snapshot(args.output, args.sources, args.frames_root)
        return 0
    return compare(args.old, args.new)


if __name__ == "__main__":
    sys.exit(main())
