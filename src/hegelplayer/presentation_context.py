"""Deterministic, model-free projection for current presentation evidence."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .remglk import project_presentation


def bounded_nonbuffer_projection(
    presentation: Mapping[str, Any], *, max_characters: int = 2000
) -> dict[str, Any]:
    """Return complete source rows up to a deterministic text budget."""
    if max_characters < 0:
        raise ValueError("max_characters must not be negative")
    projected = project_presentation(presentation)
    windows = []
    used = 0
    omitted = 0
    exhausted = False
    for window in projected["windows"]:
        if window["type"] == "buffer":
            continue
        copied = {key: value for key, value in window.items() if key != "rows"}
        rows = []
        for row in window["rows"]:
            cost = len(row["text"])
            if exhausted or used + cost > max_characters:
                omitted += 1
                exhausted = True
                continue
            rows.append(dict(row))
            used += cost
        copied["rows"] = rows
        windows.append(copied)
    return {
        "evidence_kind": "bounded_current_nonbuffer_projection",
        "source_evidence": "exact_game_display_rows",
        "semantic_roles": "unassigned",
        "max_characters": max_characters,
        "characters_included": used,
        "truncated": omitted > 0,
        "omitted_rows": omitted,
        "windows": windows,
    }


_LABELED_COUNTER_PATTERNS = (
    (
        "score",
        re.compile(r"\b(?:score|points)\s*:\s*(?P<value>[+-]?\d+(?:\s*/\s*[+-]?\d+)?)", re.I),
    ),
    (
        "moves_or_turns",
        re.compile(r"\b(?:moves?|turns?)\s*:\s*(?P<value>\d+)", re.I),
    ),
    (
        "time",
        re.compile(
            r"\btime\s+remaining\s*:\s*(?P<value>\d+(?:\.\d+)?\s+"
            r"(?:seconds?|minutes?|hours?|days?))",
            re.I,
        ),
    ),
    (
        "time",
        re.compile(r"\btime\s*:\s*(?P<value>\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?)", re.I),
    ),
    (
        "time",
        re.compile(
            r"\b(?P<value>day\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+))\b",
            re.I,
        ),
    ),
    (
        "time",
        re.compile(
            r"\b(?P<value>(?:the\s+)?(?:first|second|third|fourth|fifth|sixth|seventh|"
            r"eighth|ninth|tenth)\s+day)\b",
            re.I,
        ),
    ),
)


def extract_deterministic_presentation_counters(
    projection: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Extract conservative, explicitly recognizable counter/time fields from display rows."""
    extracted: list[dict[str, Any]] = []
    for window in projection.get("windows", []):
        if not isinstance(window, Mapping):
            continue
        window_id = window.get("id")
        for row in window.get("rows", []):
            if not isinstance(row, Mapping):
                continue
            text = str(row.get("text") or "")
            row_id = row.get("row_id")
            occupied: set[tuple[int, int]] = set()
            for kind, pattern in _LABELED_COUNTER_PATTERNS:
                for match in pattern.finditer(text):
                    span = match.span("value")
                    if any(start < span[1] and span[0] < end for start, end in occupied):
                        continue
                    occupied.add(span)
                    extracted.append({
                        "window_id": window_id,
                        "kind": kind,
                        "value": match.group("value"),
                        "source_row_ids": [row_id],
                    })
    return extracted


def compact_interface_display(
    presentation: Mapping[str, Any], *, max_characters: int = 600
) -> dict[str, Any] | None:
    """Return a minimal screen-ordered row list for an interface-only experiment."""
    projection = bounded_nonbuffer_projection(
        presentation,
        max_characters=max_characters,
    )
    rows = [
        {
            "window_id": window.get("id"),
            "row_id": row.get("row_id"),
            "text": row.get("text"),
        }
        for window in projection["windows"]
        if isinstance(window, Mapping)
        for row in window.get("rows", [])
        if isinstance(row, Mapping) and str(row.get("text") or "").strip()
    ]
    if not rows:
        return None
    return {
        "rows": rows,
        "characters_included": projection["characters_included"],
        "truncated": projection["truncated"],
        "omitted_rows": projection["omitted_rows"],
    }


def compact_interface_text_block(
    presentation: Mapping[str, Any], *, max_characters: int = 600
) -> str | None:
    """Return exact interface rows in a token-light, provenance-bearing text block."""
    projection = bounded_nonbuffer_projection(
        presentation,
        max_characters=max_characters,
    )
    lines = [
        f"{row.get('row_id')} | {row.get('text')}"
        for window in projection["windows"]
        if isinstance(window, Mapping)
        for row in window.get("rows", [])
        if isinstance(row, Mapping) and str(row.get("text") or "").strip()
    ]
    omitted = int(projection["omitted_rows"])
    if omitted:
        noun = "row" if omitted == 1 else "rows"
        lines.append(f"[application omitted {omitted} additional {noun}]")
    return "\n".join(lines) if lines else None
