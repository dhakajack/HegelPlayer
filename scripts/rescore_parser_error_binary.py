#!/usr/bin/env python3
"""Correct combined-change diagnostics in a retained binary parser benchmark."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from hegelplayer.store import atomic_write_text


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = arguments()
    result = json.loads(args.input.resolve().read_text(encoding="utf-8"))
    completed = [
        record for record in result["trial_details"]
        if record.get("combined_resolution") in {"resolved", "unresolved"}
    ]
    regressions = sorted(
        f"{record['fixture_id']}:repeat-{record['repeat']}"
        for record in completed
        if record["baseline_resolution"] == record["gold_resolution"]
        and record["combined_resolution"] != record["gold_resolution"]
    )
    corrections = sorted(
        f"{record['fixture_id']}:repeat-{record['repeat']}"
        for record in completed
        if record["baseline_resolution"] != record["gold_resolution"]
        and record["combined_resolution"] == record["gold_resolution"]
    )
    comparison = result["comparison"]
    comparison["baseline_correct_regressions"] = regressions
    comparison["baseline_error_corrections"] = corrections
    comparison["criteria"]["no_baseline_correct_regressions"] = not regressions
    comparison["success"] = all(comparison["criteria"].values())
    result["derived_from_artifact"] = str(args.input.resolve())
    result["derivation"] = (
        "No additional model calls. Corrects the regression diagnostic to compare the final asymmetric "
        "combined result, rather than the standalone resolver, with the fresh baseline."
    )
    atomic_write_text(
        args.output.resolve(),
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
    )
    display = dict(result)
    display.pop("trial_details")
    print(json.dumps(display, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
