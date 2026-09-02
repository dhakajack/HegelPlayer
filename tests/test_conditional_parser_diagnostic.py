from __future__ import annotations

from pathlib import Path
import sys
import unittest

from hegelplayer.schemas import SchemaError


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchmark_conditional_parser_diagnostic import (  # noqa: E402
    diagnostic_schema,
    should_trigger_parser_diagnostic,
    validate_diagnostic,
)


DATA = {
    "current_turn": {
        "output_lines": [
            {"line_id": "L1", "text": "I only understood the first part."},
            {"line_id": "L2", "text": "Nothing changes."},
        ]
    }
}


class ConditionalParserDiagnosticTests(unittest.TestCase):
    def test_versioned_schemas_have_matching_contract_versions(self) -> None:
        for version in ("v3", "v4"):
            schema = diagnostic_schema(version)
            self.assertEqual(
                f"input-resolution-verification-{version}",
                schema["schema"]["properties"]["schema_version"]["const"],
            )

    def test_v3_value_validates_with_v3_schema(self) -> None:
        value = {
            "schema_version": "input-resolution-verification-v3",
            "input_resolution": "unresolved",
            "resolution_kind": "action_not_understood",
            "current_output_line_ids": ["L1"],
        }
        self.assertEqual(value, validate_diagnostic(value, DATA, diagnostic_schema("v3")["schema"]))

    def test_trigger_depends_only_on_command_and_effective_changes(self) -> None:
        fixture = {"current_turn": {"command": "examine zephyr", "output": "arbitrary prose"}}
        self.assertTrue(should_trigger_parser_diagnostic(fixture, []))
        self.assertFalse(should_trigger_parser_diagnostic(fixture, ["A change occurred."]))
        fixture["current_turn"]["command"] = None
        self.assertFalse(should_trigger_parser_diagnostic(fixture, []))

    def test_accepts_consistent_parser_failure_with_current_line(self) -> None:
        value = {
            "schema_version": "input-resolution-verification-v4",
            "input_resolution": "unresolved",
            "resolution_kind": "action_not_understood",
            "current_output_line_ids": ["L1"],
        }
        self.assertEqual(value, validate_diagnostic(value, DATA))

    def test_rejects_resolved_input_with_unresolved_kind(self) -> None:
        value = {
            "schema_version": "input-resolution-verification-v4",
            "input_resolution": "resolved",
            "resolution_kind": "referent_unresolved",
            "current_output_line_ids": ["L2"],
        }
        with self.assertRaisesRegex(SchemaError, "kind none"):
            validate_diagnostic(value, DATA)

    def test_rejects_unresolved_input_without_resolution_kind(self) -> None:
        value = {
            "schema_version": "input-resolution-verification-v4",
            "input_resolution": "unresolved",
            "resolution_kind": "none",
            "current_output_line_ids": ["L1"],
        }
        with self.assertRaisesRegex(SchemaError, "requires a resolution kind"):
            validate_diagnostic(value, DATA)

    def test_rejects_unknown_line_id(self) -> None:
        value = {
            "schema_version": "input-resolution-verification-v4",
            "input_resolution": "resolved",
            "resolution_kind": "none",
            "current_output_line_ids": ["L3"],
        }
        with self.assertRaisesRegex(SchemaError, "unknown current-output"):
            validate_diagnostic(value, DATA)


if __name__ == "__main__":
    unittest.main()
