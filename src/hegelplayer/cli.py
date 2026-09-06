"""Command-line entry points."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .config import ConfigError, load_config
from .metrics import derive_metrics
from .report import write_mechanics_report
from .retrieval import RetrievalIndex
from .runner import create_run
from .store import RunStore


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Play parser interactive fiction with HegelPlayer.")
    parser.add_argument("game", type=Path)
    parser.add_argument("--config", type=Path, default=Path("hegelplayer.toml"))
    parser.add_argument("--runs-root", type=Path, default=Path("runs"))
    parser.add_argument("--prompts", type=Path, default=Path("prompts"))
    parser.add_argument("--decision-mode", choices=["one_shot", "critique_revise", "full_hegel"])
    parser.add_argument("--max-turns", type=int)
    parser.add_argument("--checkpoint", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--retrieval", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument(
        "--interface-intake",
        choices=["off", "shadow", "enabled"],
        help="Conservative RemGlk interface intake: observe only or delegate recognized displays.",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        config = load_config(args.config).with_overrides(
            decision_mode=args.decision_mode,
            max_turns=args.max_turns,
            human_checkpoint=args.checkpoint,
            retrieval=args.retrieval,
            interface_intake=args.interface_intake,
        )
        store, runner = create_run(
            game_path=args.game,
            config=config,
            runs_root=args.runs_root,
            prompts_path=args.prompts,
        )
        print(f"Run: {store.run_id}\nArtifacts: {store.directory}")
        status = runner.run(args.game.resolve())
        print(f"Run ended: {status}\nArtifacts retained: {store.directory}")
        return 0 if status in {
            "terminal", "max_turns", "interrupted", "interpreter_terminated", "human_quit"
        } else 1
    except (ConfigError, OSError, RuntimeError, ValueError) as error:
        print(f"hegel-play: {error}", file=sys.stderr)
        return 1


def rebuild_index_main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild one run's derived FTS5 index.")
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--config", type=Path, default=Path("hegelplayer.toml"))
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        store = RunStore(args.run_directory.resolve())
        index = RetrievalIndex(store.retrieval_path, config.retrieval)
        try:
            count = index.rebuild(store)
        finally:
            index.close()
        print(json.dumps({"run_id": store.run_id, "indexed_turns": count, "index": str(store.retrieval_path)}, indent=2))
        return 0
    except (ConfigError, OSError, RuntimeError, ValueError) as error:
        print(f"hegel-rebuild-index: {error}", file=sys.stderr)
        return 1


def metrics_main() -> int:
    parser = argparse.ArgumentParser(description="Derive basic metrics from one run's events.")
    parser.add_argument("run_directory", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(derive_metrics(RunStore(args.run_directory.resolve())), indent=2, sort_keys=True))
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"hegel-metrics: {error}", file=sys.stderr)
        return 1


def report_main() -> int:
    parser = argparse.ArgumentParser(description="Generate a deterministic mechanics chronicle for one run.")
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--prompts",
        type=Path,
        default=Path("prompts"),
        help="Verified fallback prompt directory for older runs without snapshots.",
    )
    args = parser.parse_args()
    try:
        store = RunStore(args.run_directory.resolve())
        output = args.output.resolve() if args.output is not None else store.mechanics_path
        path = write_mechanics_report(store, output, args.prompts.resolve())
        print(json.dumps({"run_id": store.run_id, "report": str(path)}, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"hegel-report: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
