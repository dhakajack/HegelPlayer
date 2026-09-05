"""Deterministic presentation epochs and shadow-only location calibration."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any, Mapping


PRESENTATION_EPOCH_SCHEMA_VERSION = 1
CALIBRATION_MIN_COMPARISONS = 10
CALIBRATION_MIN_TRANSITIONS = 3
CALIBRATION_MIN_AGREEMENT = 0.95


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _number(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _visible(window: Mapping[str, Any]) -> bool:
    widths = [_number(window.get(name)) for name in ("width", "gridwidth")]
    heights = [_number(window.get(name)) for name in ("height", "gridheight")]
    known_widths = [value for value in widths if value is not None]
    known_heights = [value for value in heights if value is not None]
    return not (
        (known_widths and max(known_widths) <= 0)
        or (known_heights and max(known_heights) <= 0)
    )


def _extent(windows: list[Mapping[str, Any]], start: str, size: str) -> float | None:
    edges = []
    for window in windows:
        origin = _number(window.get(start))
        length = _number(window.get(size))
        if origin is not None and length is not None:
            edges.append(origin + length)
    return max(edges) if edges else None


def _percent_bucket(value: object, extent: float | None) -> int | None:
    number = _number(value)
    if number is None or extent is None or extent <= 0:
        return None
    return max(0, min(100, int(round((number / extent) * 20.0) * 5)))


def _content_pattern(window: Mapping[str, Any]) -> str:
    window_type = str(window.get("type") or "unknown")
    if window_type == "buffer":
        # RemGlk buffer snapshots retain a turn delta elsewhere, not a bounded
        # current screen. Ordinary prose variation must not split epochs.
        return "stream"
    if window_type == "graphics":
        return "graphics"
    if window_type != "grid":
        return "other"
    rows = [line for line in str(window.get("text") or "").splitlines() if line.strip()]
    if not rows:
        return "empty"
    if len(rows) == 1:
        return "single_row"
    height = _number(window.get("gridheight")) or _number(window.get("height"))
    if height and len(rows) / height >= 0.6:
        return "dense_multirow"
    return "sparse_multirow"


def _input_requests(presentation: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = presentation.get("input_requests", [])
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def presentation_signature(presentation: Mapping[str, Any]) -> dict[str, Any]:
    """Return an ID-independent structural signature for a presentation."""
    raw = presentation.get("windows", [])
    windows = (
        [item for item in raw if isinstance(item, Mapping) and _visible(item)]
        if isinstance(raw, list)
        else []
    )
    screen_width = _extent(windows, "left", "width")
    screen_height = _extent(windows, "top", "height")
    requests = _input_requests(presentation)
    requests_by_id: dict[object, list[str]] = {}
    for request in requests:
        requests_by_id.setdefault(request.get("id"), []).append(str(request.get("type") or "unknown"))

    entries = []
    for protocol_order, window in enumerate(windows):
        geometry = {
            "left_percent": _percent_bucket(window.get("left"), screen_width),
            "top_percent": _percent_bucket(window.get("top"), screen_height),
            "width_percent": _percent_bucket(window.get("width"), screen_width),
            "height_percent": _percent_bucket(window.get("height"), screen_height),
        }
        area = (_number(window.get("width")) or 0) * (_number(window.get("height")) or 0)
        entries.append({
            "protocol_order": protocol_order,
            "object_id": window.get("id"),
            "type": str(window.get("type") or "unknown"),
            "rock": window.get("rock") if isinstance(window.get("rock"), int) else None,
            "geometry": geometry,
            "input_types": sorted(requests_by_id.get(window.get("id"), [])),
            "content_pattern": _content_pattern(window),
            "area": area,
        })
    entries.sort(key=lambda item: (
        item["geometry"]["top_percent"] is None,
        item["geometry"]["top_percent"] or 0,
        item["geometry"]["left_percent"] is None,
        item["geometry"]["left_percent"] or 0,
        item["protocol_order"],
    ))
    for structural_order, item in enumerate(entries):
        item["structural_order"] = structural_order

    dominant = max(entries, key=lambda item: item["area"], default=None)
    window_set = [
        {"type": item["type"], "rock": item["rock"]}
        for item in entries
    ]
    geometry = [
        {
            "type": item["type"],
            "rock": item["rock"],
            "geometry": item["geometry"],
        }
        for item in entries
    ]
    inputs = [
        {
            "request_type": str(request.get("type") or "unknown"),
            "target": next((
                {
                    "structural_order": item["structural_order"],
                    "type": item["type"],
                    "rock": item["rock"],
                }
                for item in entries if item["object_id"] == request.get("id")
            ), None),
        }
        for request in requests
    ]
    patterns = [
        {
            "type": item["type"],
            "rock": item["rock"],
            "content_pattern": item["content_pattern"],
        }
        for item in entries
    ]
    stable = {
        "visible_window_set": window_set,
        "geometry": geometry,
        "dominant_window": (
            {
                "type": dominant["type"],
                "rock": dominant["rock"],
                "geometry": dominant["geometry"],
            }
            if dominant else None
        ),
        "input_relationships": inputs,
        "content_patterns": patterns,
    }
    return {
        **stable,
        "signature_sha256": _canonical_hash(stable),
        "object_ids": [item["object_id"] for item in entries],
        "windows": entries,
    }


def _classify(signature: Mapping[str, Any]) -> str:
    inputs = signature.get("input_relationships", [])
    request_types = {
        item.get("request_type") for item in inputs if isinstance(item, Mapping)
    }
    if "char" in request_types:
        return "interface_candidate"
    if "line" in request_types:
        window_types = {
            item.get("type")
            for item in signature.get("visible_window_set", [])
            if isinstance(item, Mapping)
        }
        return "gameplay_candidate" if "buffer" in window_types else "interface_candidate"
    return "unclassified"


def route_presentation_epoch(epoch: Mapping[str, Any]) -> dict[str, Any]:
    """Route structural epochs without assigning menu or gameplay semantics."""
    classification = epoch.get("classification")
    if classification == "interface_candidate":
        lane = "interface_lane"
    elif classification == "gameplay_candidate":
        lane = "gameplay_lane"
    else:
        lane = "unclassified"
    return {
        "lane": lane,
        "authority": "deterministic_routing_only",
        "epoch_id": epoch.get("epoch_id"),
        "epoch_classification": classification,
        "semantic_claim": None,
    }


def _normalized_words(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold(), flags=re.UNICODE))


def _contains_label(text: str, label: str) -> bool:
    normalized_text = _normalized_words(text)
    normalized_label = _normalized_words(label)
    return bool(
        normalized_label
        and re.search(rf"(?:^|\s){re.escape(normalized_label)}(?:$|\s)", normalized_text)
    )


@dataclass
class _CalibrationState:
    segment: int = 1
    comparisons: int = 0
    agreements: int = 0
    location_transitions: int = 0
    explicit_conflicts_total: int = 0
    last_location: str | None = None
    seen_comparison_ids: set[str] = field(default_factory=set)

    def reset_after_conflict(self) -> None:
        self.segment += 1
        self.comparisons = 0
        self.agreements = 0
        self.location_transitions = 0
        self.last_location = None
        self.seen_comparison_ids.clear()

    def snapshot(self) -> dict[str, Any]:
        rate = self.agreements / self.comparisons if self.comparisons else 0.0
        qualified = (
            self.comparisons >= CALIBRATION_MIN_COMPARISONS
            and self.location_transitions >= CALIBRATION_MIN_TRANSITIONS
            and rate >= CALIBRATION_MIN_AGREEMENT
        )
        return {
            "segment": self.segment,
            "independent_comparisons": self.comparisons,
            "agreements": self.agreements,
            "agreement_rate": round(rate, 6),
            "location_transitions": self.location_transitions,
            "explicit_conflicts_total": self.explicit_conflicts_total,
            "thresholds_met": qualified,
        }


class PresentationEpochTracker:
    """Segment one game's display and measure location-bearing grids in shadow."""

    def __init__(self, game_identity: str) -> None:
        self.game_identity = game_identity
        self._next_epoch = 1
        self._current: dict[str, Any] | None = None
        self._known: dict[str, list[dict[str, Any]]] = {}
        self._calibrations: dict[str, _CalibrationState] = {}
        self._pending_reassociation: set[str] = set()

    def observe(self, presentation: Mapping[str, Any]) -> dict[str, Any]:
        signature = presentation_signature(presentation)
        signature_hash = str(signature["signature_sha256"])
        prior = self._current
        transition = prior is None or prior["signature_sha256"] != signature_hash
        reasons: list[str] = []
        resumed_from = None
        same_object_ids = None
        if prior is None:
            reasons.append("initial_presentation")
        elif transition:
            for key, reason in (
                ("visible_window_set", "visible_window_set_changed"),
                ("geometry", "dominant_or_window_geometry_changed"),
                ("input_relationships", "input_target_or_type_changed"),
                ("content_patterns", "content_pattern_changed"),
            ):
                if prior["signature"].get(key) != signature.get(key):
                    reasons.append(reason)
            previous_matches = self._known.get(signature_hash, [])
            if previous_matches:
                resumed = previous_matches[-1]
                resumed_from = resumed["epoch_id"]
                same_object_ids = resumed["object_ids"] == signature["object_ids"]
        if transition:
            epoch_id = f"P{self._next_epoch:04d}"
            self._next_epoch += 1
            record = {
                "epoch_id": epoch_id,
                "signature_sha256": signature_hash,
                "signature": signature,
                "object_ids": signature["object_ids"],
            }
            self._known.setdefault(signature_hash, []).append(record)
            self._current = record
            if resumed_from and same_object_ids is False:
                self._pending_reassociation.update(
                    self._grid_source_hashes(signature)
                )
        else:
            epoch_id = str(prior["epoch_id"])

        return {
            "schema_version": PRESENTATION_EPOCH_SCHEMA_VERSION,
            "authority": "shadow_only",
            "game_identity": self.game_identity,
            "epoch_id": epoch_id,
            "classification": _classify(signature),
            "signature_sha256": signature_hash,
            "signature": signature,
            "transition": transition,
            "transition_reasons": reasons,
            "resumed_from_epoch_id": resumed_from,
            "same_object_ids_as_resumed_epoch": same_object_ids,
            "requires_fresh_location_agreement": bool(
                resumed_from and same_object_ids is False
            ),
        }

    def record_location(
        self,
        presentation: Mapping[str, Any],
        location_label: str | None,
        *,
        comparison_id: str | int,
        explicit_buffer_conflict: bool = False,
    ) -> dict[str, Any]:
        """Record independent buffer-derived location comparisons without authority."""
        if self._current is None:
            raise ValueError("observe() must precede record_location()")
        signature = self._current["signature"]
        classification = _classify(signature)
        base = {
            "authority": "shadow_only",
            "epoch_id": self._current["epoch_id"],
            "epoch_classification": classification,
            "location_label": location_label,
            "comparisons": [],
        }
        if classification != "gameplay_candidate":
            return {**base, "status": "suspended_interface_or_unclassified"}
        if not isinstance(location_label, str) or not _normalized_words(location_label):
            return {**base, "status": "missing_buffer_location_evidence"}

        windows_by_id = {
            item.get("id"): item
            for item in presentation.get("windows", [])
            if isinstance(item, Mapping)
        } if isinstance(presentation.get("windows", []), list) else {}
        for item in signature.get("windows", []):
            if not isinstance(item, Mapping) or item.get("type") != "grid":
                continue
            window = windows_by_id.get(item.get("object_id"))
            text = str(window.get("text") or "") if isinstance(window, Mapping) else ""
            if not text.strip():
                continue
            source = self._source_signature(item)
            source_hash = _canonical_hash({"game_identity": self.game_identity, **source})
            state = self._calibrations.setdefault(source_hash, _CalibrationState())
            independent_id = f"{comparison_id}:{source_hash}"
            if explicit_buffer_conflict:
                state.explicit_conflicts_total += 1
                state.reset_after_conflict()
                self._pending_reassociation.add(source_hash)
                base["comparisons"].append({
                    "window_id": item.get("object_id"),
                    "window_rock": item.get("rock"),
                    "source_signature_sha256": source_hash,
                    "match": False,
                    "status": "reset_after_explicit_buffer_conflict",
                    **state.snapshot(),
                    "strong_secondary_evidence": False,
                })
                continue
            if independent_id in state.seen_comparison_ids:
                continue
            state.seen_comparison_ids.add(independent_id)
            normalized_location = _normalized_words(location_label)
            if state.last_location is not None and state.last_location != normalized_location:
                state.location_transitions += 1
            state.last_location = normalized_location
            matched = _contains_label(text, location_label)
            state.comparisons += 1
            state.agreements += int(matched)
            reassociated = source_hash in self._pending_reassociation and matched
            if reassociated:
                self._pending_reassociation.remove(source_hash)
            snapshot = state.snapshot()
            provisional = source_hash in self._pending_reassociation
            base["comparisons"].append({
                "window_id": item.get("object_id"),
                "window_rock": item.get("rock"),
                "source_signature": source,
                "source_signature_sha256": source_hash,
                "display_text": text,
                "match": matched,
                "fresh_reassociation_confirmed": reassociated,
                **snapshot,
                "provisional_reassociation": provisional,
                "strong_secondary_evidence": bool(
                    snapshot["thresholds_met"] and not provisional
                ),
            })
        status = "compared" if base["comparisons"] else "missing_grid_evidence"
        return {**base, "status": status}

    @staticmethod
    def _source_signature(item: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "type": item.get("type"),
            "rock": item.get("rock"),
            "geometry": item.get("geometry"),
            "structural_order": item.get("structural_order"),
            "content_pattern": item.get("content_pattern"),
            "input_types": item.get("input_types"),
        }

    def _grid_source_hashes(self, signature: Mapping[str, Any]) -> set[str]:
        return {
            _canonical_hash({"game_identity": self.game_identity, **self._source_signature(item)})
            for item in signature.get("windows", [])
            if isinstance(item, Mapping) and item.get("type") == "grid"
        }
