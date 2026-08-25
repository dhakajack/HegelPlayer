"""Rebuildable FTS5/BM25 retrieval over complete prior turns."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable, Mapping, Sequence

from .config import RetrievalConfig
from .store import RunStore, TurnRecord


STOPWORDS = {
    "the", "and", "you", "your", "that", "this", "with", "from", "for", "are", "was", "were", "have",
    "has", "but", "not", "into", "out", "game", "turn", "then", "there", "here", "about", "what", "when",
    "very",
}

QUERY_TERM_LIMIT = 32
QUERY_SOURCE_LIMITS = {
    "objects_and_npcs": 12,
    "location": 4,
    "command": 6,
    "observations_and_changes": 8,
    "hypotheses": 6,
    "game_output": QUERY_TERM_LIMIT,
}
_DFROTZ_QUERY_NOISE = (
    re.compile(r"^\s*Using normal formatting\.\s*$", re.IGNORECASE),
    re.compile(
        r"^\s*Loading\s+.+\.(?:z[1-8]|zblorb|blorb|ulx|gblorb)\.\s*$",
        re.IGNORECASE,
    ),
)


@dataclass(frozen=True)
class RetrievalHit:
    turn: TurnRecord
    score: float
    reasons: Mapping[str, float]
    lexical_rank: int
    character_cost: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn.turn_id,
            "score": self.score,
            "reasons": dict(self.reasons),
            "lexical_rank": self.lexical_rank,
            "character_cost": self.character_cost,
        }


@dataclass(frozen=True)
class RetrievalResult:
    query_terms: tuple[str, ...]
    hits: tuple[RetrievalHit, ...]
    candidates: tuple[Mapping[str, Any], ...]
    exclusions: tuple[Mapping[str, Any], ...]
    characters_used: int
    query_term_sources: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    suppressed_query_lines: tuple[str, ...] = ()


class RetrievalIndex:
    def __init__(self, path: Path, config: RetrievalConfig) -> None:
        self.path = path
        self.config = config
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS turns (
                turn_id INTEGER PRIMARY KEY,
                command TEXT,
                command_kind TEXT,
                output TEXT NOT NULL,
                output_sha256 TEXT NOT NULL,
                timestamp_utc TEXT NOT NULL,
                location_label TEXT,
                interaction_mode TEXT,
                outcome TEXT,
                annotation_json TEXT
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS turn_fts USING fts5(
                command, output, mentioned_objects, npcs, observations, state_changes,
                tokenize='unicode61 remove_diacritics 2'
            );
            """
        )
        self.connection.commit()

    def index_turn(self, turn: TurnRecord) -> None:
        projection = turn_index_projection(turn)
        row = projection["turns"]
        fields = projection["fts"]
        with self.connection:
            self.connection.execute(
                """INSERT OR REPLACE INTO turns
                   (turn_id, command, command_kind, output, output_sha256, timestamp_utc,
                    location_label, interaction_mode, outcome, annotation_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    *(row[name] for name in TURN_COLUMNS),
                ),
            )
            self.connection.execute("DELETE FROM turn_fts WHERE rowid = ?", (turn.turn_id,))
            self.connection.execute(
                "INSERT INTO turn_fts(rowid, command, output, mentioned_objects, npcs, observations, state_changes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (turn.turn_id, *(fields[name] for name in FTS_COLUMNS)),
            )

    def rebuild(self, store: RunStore) -> int:
        with self.connection:
            self.connection.execute("DELETE FROM turn_fts")
            self.connection.execute("DELETE FROM turns")
        turns = store.turns()
        for turn in turns:
            self.index_turn(turn)
        return len(turns)

    def search(
        self,
        *,
        current_turn_id: int,
        current_command: str | None,
        current_output: str,
        annotation: Mapping[str, Any],
        hypotheses: Sequence[Mapping[str, Any]],
        excluded_turn_ids: Iterable[int],
    ) -> RetrievalResult:
        query_terms, query_term_sources, suppressed_query_lines = _query_terms(
            current_command,
            current_output,
            annotation if self.config.use_annotations else {},
            hypotheses if self.config.use_annotations else (),
        )
        excluded = set(excluded_turn_ids)
        if not query_terms or self.config.max_turns == 0 or self.config.max_characters == 0:
            return RetrievalResult(
                tuple(query_terms), (), (), (), 0, query_term_sources, suppressed_query_lines
            )
        quoted = [f'"{term.replace(chr(34), chr(34) * 2)}"' for term in query_terms]
        match = (
            " OR ".join(quoted)
            if self.config.use_annotations
            else " OR ".join(f"output:{term} OR command:{term}" for term in quoted)
        )
        rows = self.connection.execute(
            """SELECT t.*, bm25(turn_fts) AS lexical_score
               FROM turn_fts JOIN turns t ON t.turn_id = turn_fts.rowid
               WHERE turn_fts MATCH ? AND t.turn_id < ?
               ORDER BY lexical_score ASC, t.turn_id DESC LIMIT ?""",
            (match, current_turn_id, self.config.candidate_limit),
        ).fetchall()
        current_location = annotation.get("location_label")
        current_object_tokens = set(_tokens(" ".join([*_mentioned_objects(annotation), *_strings(annotation.get("npcs"))])))
        ranked: list[tuple[float, RetrievalHit]] = []
        candidate_records: list[Mapping[str, Any]] = []
        exclusions: list[Mapping[str, Any]] = []
        for rank, row in enumerate(rows, 1):
            turn_id = int(row["turn_id"])
            if turn_id in excluded:
                exclusions.append({"turn_id": turn_id, "reason": "immediate_context"})
                continue
            prior_annotation = json.loads(row["annotation_json"] or "{}")
            prior_tokens = set(_tokens(" ".join([*_mentioned_objects(prior_annotation), *_strings(prior_annotation.get("npcs"))])))
            overlap = len(current_object_tokens & prior_tokens)
            reasons: dict[str, float] = {"bm25_reciprocal_rank": 4.0 / rank}
            if self.config.use_annotations and current_location and row["location_label"] == current_location:
                reasons["location_match"] = 1.5
            if self.config.use_annotations and overlap:
                reasons["object_npc_overlap"] = min(2.0, 0.5 * overlap)
            outcome = row["outcome"]
            if outcome in {"success", "blocked", "parser_error", "no_effect", "terminal"}:
                reasons["information_bearing_outcome"] = 0.75
            if prior_annotation.get("apparent_state_changes"):
                reasons["apparent_state_change"] = 0.75
            reasons["recency"] = 0.5 / (1 + max(0, current_turn_id - turn_id))
            score = sum(reasons.values())
            turn = TurnRecord(
                turn_id=turn_id,
                command=row["command"],
                command_kind=row["command_kind"],
                output=row["output"],
                output_sha256=row["output_sha256"],
                timestamp_utc=row["timestamp_utc"],
                annotation=prior_annotation,
            )
            cost = len(turn.output) + len(turn.command or "") + len(row["annotation_json"] or "")
            hit = RetrievalHit(turn, score, reasons, rank, cost)
            ranked.append((-score, hit))
            candidate_records.append({"turn_id": turn_id, "lexical_rank": rank, "lexical_score": row["lexical_score"], "score": score, "reasons": reasons})
        selected: list[RetrievalHit] = []
        characters = 0
        location_counts: dict[str, int] = {}
        for _, hit in sorted(ranked, key=lambda item: (item[0], -item[1].turn.turn_id)):
            if len(selected) >= self.config.max_turns:
                exclusions.append({"turn_id": hit.turn.turn_id, "reason": "turn_budget"})
                continue
            location = str((hit.turn.annotation or {}).get("location_label") or "")
            if location and location_counts.get(location, 0) >= self.config.same_location_soft_limit and "object_npc_overlap" not in hit.reasons:
                exclusions.append({"turn_id": hit.turn.turn_id, "reason": "same_location_soft_limit"})
                continue
            if characters + hit.character_cost > self.config.max_characters:
                exclusions.append({"turn_id": hit.turn.turn_id, "reason": "character_budget"})
                continue
            selected.append(hit)
            characters += hit.character_cost
            if location:
                location_counts[location] = location_counts.get(location, 0) + 1
        return RetrievalResult(
            tuple(query_terms), tuple(selected), tuple(candidate_records), tuple(exclusions), characters,
            query_term_sources, suppressed_query_lines,
        )


def _strings(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _mentioned_objects(annotation: Mapping[str, Any]) -> list[str]:
    """Read the current field while keeping old event artifacts rebuildable."""
    value = annotation.get("mentioned_objects")
    return _strings(value if isinstance(value, list) else annotation.get("entities"))


TURN_COLUMNS = (
    "turn_id", "command", "command_kind", "output", "output_sha256", "timestamp_utc",
    "location_label", "interaction_mode", "outcome", "annotation_json",
)
FTS_COLUMNS = ("command", "output", "mentioned_objects", "npcs", "observations", "state_changes")


def turn_index_projection(turn: TurnRecord) -> dict[str, dict[str, Any]]:
    """Return the canonical, rebuildable SQLite row projected from one turn."""
    annotation = dict(turn.annotation or {})
    return {
        "turns": {
            "turn_id": turn.turn_id,
            "command": turn.command,
            "command_kind": turn.command_kind,
            "output": turn.output,
            "output_sha256": turn.output_sha256,
            "timestamp_utc": turn.timestamp_utc,
            "location_label": annotation.get("location_label"),
            "interaction_mode": annotation.get("interaction_mode"),
            "outcome": annotation.get("outcome"),
            "annotation_json": json.dumps(annotation, ensure_ascii=False, sort_keys=True),
        },
        "fts": {
            "command": turn.command or "",
            "output": turn.output,
            "mentioned_objects": " ".join(_mentioned_objects(annotation)),
            "npcs": " ".join(_strings(annotation.get("npcs"))),
            "observations": " ".join(_strings(annotation.get("observations"))),
            "state_changes": " ".join(_strings(annotation.get("apparent_state_changes"))),
        },
    }


def _tokens(value: str) -> list[str]:
    return [token for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]+", value.casefold()) if len(token) > 2 and token not in STOPWORDS]


def _query_terms(
    command: str | None,
    output: str,
    annotation: Mapping[str, Any],
    hypotheses: Sequence[Mapping[str, Any]],
) -> tuple[list[str], dict[str, tuple[str, ...]], tuple[str, ...]]:
    cleaned_output, suppressed = _clean_query_output(output)
    sources = (
        ("objects_and_npcs", [*_mentioned_objects(annotation), *_strings(annotation.get("npcs"))]),
        ("location", [str(annotation.get("location_label") or "")]),
        ("command", [command or ""]),
        (
            "observations_and_changes",
            [*_strings(annotation.get("observations")), *_strings(annotation.get("apparent_state_changes"))],
        ),
        ("hypotheses", [str(item.get("statement", "")) for item in hypotheses]),
        ("game_output", [cleaned_output]),
    )
    selected: list[str] = []
    seen: set[str] = set()
    by_source: dict[str, tuple[str, ...]] = {}
    for source, values in sources:
        source_terms: list[str] = []
        for token in _tokens(" ".join(values)):
            if len(source_terms) >= QUERY_SOURCE_LIMITS[source] or len(selected) >= QUERY_TERM_LIMIT:
                break
            if token in seen:
                continue
            seen.add(token)
            selected.append(token)
            source_terms.append(token)
        by_source[source] = tuple(source_terms)
    return selected, by_source, suppressed


def _clean_query_output(output: str) -> tuple[str, tuple[str, ...]]:
    retained: list[str] = []
    suppressed: list[str] = []
    for line in output.splitlines():
        if any(pattern.fullmatch(line) for pattern in _DFROTZ_QUERY_NOISE):
            suppressed.append(line)
        else:
            retained.append(line)
    return "\n".join(retained), tuple(suppressed)
