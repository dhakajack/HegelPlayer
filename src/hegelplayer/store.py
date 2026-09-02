"""Append-only canonical run records and human-readable transcripts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable, Mapping


class StoreError(RuntimeError):
    """A canonical run artifact could not be created or verified."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: object) -> str:
    return sha256_text(canonical_json(value))


def atomic_write_json(path: Path, value: Mapping[str, Any]) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def atomic_write_text(path: Path, value: str) -> None:
    """Replace a UTF-8 text artifact without exposing a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(value, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class TurnRecord:
    turn_id: int
    command: str | None
    command_kind: str | None
    output: str
    output_sha256: str
    timestamp_utc: str
    annotation: Mapping[str, Any] | None = None
    presentation: Mapping[str, Any] | None = None

    def as_context(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "turn_id": self.turn_id,
            "command": self.command,
            "command_kind": self.command_kind,
            "output": self.output,
        }
        if self.annotation is not None:
            result["annotation"] = dict(self.annotation)
        return result


class RunStore:
    """Own one run directory and append typed evidence without rewriting history."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.manifest_path = directory / "manifest.json"
        self.events_path = directory / "events.jsonl"
        self.transcript_path = directory / "transcript.txt"
        self.retrieval_path = directory / "retrieval.sqlite"
        self.mechanics_path = directory / "mechanics.md"
        self._sequence = self._last_sequence()

    @classmethod
    def create(cls, root: Path, run_id: str, manifest: Mapping[str, Any]) -> "RunStore":
        directory = root / run_id
        try:
            directory.mkdir(parents=True, exist_ok=False)
        except FileExistsError as error:
            raise StoreError(f"run directory already exists: {directory}") from error
        store = cls(directory)
        atomic_write_json(store.manifest_path, manifest)
        store.transcript_path.write_text("HEGELPLAYER RAW GAME TRANSCRIPT v1\n", encoding="utf-8")
        store.events_path.touch()
        return store

    @property
    def run_id(self) -> str:
        try:
            return str(self.read_manifest()["run_id"])
        except (KeyError, OSError, json.JSONDecodeError) as error:
            raise StoreError(f"invalid manifest in {self.directory}") from error

    def read_manifest(self) -> dict[str, Any]:
        value = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise StoreError("manifest must be a JSON object")
        return value

    def update_manifest(self, **fields: Any) -> None:
        manifest = self.read_manifest()
        manifest.update(fields)
        atomic_write_json(self.manifest_path, manifest)

    def append_event(
        self,
        event_type: str,
        data: Mapping[str, Any],
        *,
        turn_id: int | None = None,
        decision_id: str | None = None,
        timestamp_utc: str | None = None,
    ) -> dict[str, Any]:
        self._sequence += 1
        event = {
            "schema_version": 1,
            "event_id": f"E{self._sequence:08d}",
            "sequence": self._sequence,
            "timestamp_utc": timestamp_utc or utc_now(),
            "run_id": self.run_id,
            "turn_id": turn_id,
            "decision_id": decision_id,
            "type": event_type,
            "data": dict(data),
        }
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return event

    def record_game_output(
        self,
        *,
        turn_id: int,
        command: str | None,
        command_kind: str | None,
        output: str,
        presentation: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        digest = sha256_text(output)
        data: dict[str, Any] = {
            "command": command,
            "command_kind": command_kind,
            "output": output,
            "output_sha256": digest,
        }
        if presentation is not None:
            data["presentation"] = dict(presentation)
            data["presentation_sha256"] = sha256_json(presentation)
        event = self.append_event(
            "game_output",
            data,
            turn_id=turn_id,
        )
        command_label = "[opening]" if command is None else command
        block = (
            f"\n<<<TURN {turn_id}>>>\n"
            f"<<<COMMAND kind={command_kind or 'none'}>>>\n{command_label}\n"
            f"<<<OUTPUT sha256={digest}>>>\n{output}\n"
            f"<<<END TURN {turn_id}>>>\n"
        )
        with self.transcript_path.open("a", encoding="utf-8") as handle:
            handle.write(block)
            handle.flush()
            os.fsync(handle.fileno())
        return event

    def events(self) -> Iterable[dict[str, Any]]:
        if not self.events_path.exists():
            return []
        result: list[dict[str, Any]] = []
        for line_number, raw in enumerate(self.events_path.read_text(encoding="utf-8").splitlines(), 1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as error:
                raise StoreError(f"invalid event JSON on line {line_number}") from error
            if not isinstance(value, dict):
                raise StoreError(f"event on line {line_number} is not an object")
            result.append(value)
        return result

    def turns(self, events: Iterable[Mapping[str, Any]] | None = None) -> list[TurnRecord]:
        annotations: dict[int, Mapping[str, Any]] = {}
        outputs: list[dict[str, Any]] = []
        for event in self.events() if events is None else events:
            turn_id = event.get("turn_id")
            if event.get("type") in {"turn_annotation", "annotation_regenerated"} and isinstance(turn_id, int):
                annotation = event.get("data", {}).get("annotation")
                if isinstance(annotation, dict):
                    annotations[turn_id] = annotation
            elif event.get("type") in {
                "candidate_change_verification", "candidate_change_verification_degraded"
            } and isinstance(turn_id, int):
                annotation = event.get("data", {}).get("effective_annotation")
                if isinstance(annotation, dict):
                    annotations[turn_id] = annotation
            elif event.get("type") == "game_output":
                outputs.append(event)
        turns = []
        for event in outputs:
            data = event["data"]
            turn_id = event["turn_id"]
            turns.append(
                TurnRecord(
                    turn_id=turn_id,
                    command=data.get("command"),
                    command_kind=data.get("command_kind"),
                    output=data["output"],
                    output_sha256=data["output_sha256"],
                    timestamp_utc=event["timestamp_utc"],
                    presentation=(
                        data.get("presentation") if isinstance(data.get("presentation"), Mapping) else None
                    ),
                    annotation=annotations.get(turn_id),
                )
            )
        return sorted(turns, key=lambda item: item.turn_id)

    def verify(self, events: Iterable[Mapping[str, Any]] | None = None) -> list[str]:
        errors: list[str] = []
        expected = 1
        seen_turns: set[int] = set()
        for event in self.events() if events is None else events:
            if event.get("sequence") != expected:
                errors.append(f"expected event sequence {expected}, found {event.get('sequence')}")
                expected = int(event.get("sequence", expected))
            expected += 1
            if event.get("type") == "game_output":
                data = event.get("data", {})
                if sha256_text(str(data.get("output", ""))) != data.get("output_sha256"):
                    errors.append(f"turn {event.get('turn_id')} output hash mismatch")
                presentation = data.get("presentation")
                if presentation is not None:
                    if not isinstance(presentation, Mapping):
                        errors.append(f"turn {event.get('turn_id')} presentation is not an object")
                    elif sha256_json(presentation) != data.get("presentation_sha256"):
                        errors.append(f"turn {event.get('turn_id')} presentation hash mismatch")
                turn_id = event.get("turn_id")
                if turn_id in seen_turns:
                    errors.append(f"duplicate game output for turn {turn_id}")
                if isinstance(turn_id, int):
                    seen_turns.add(turn_id)
        return errors

    def _last_sequence(self) -> int:
        if not self.events_path.exists():
            return 0
        lines = [line for line in self.events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            return 0
        try:
            return int(json.loads(lines[-1])["sequence"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise StoreError("could not determine final event sequence") from error
