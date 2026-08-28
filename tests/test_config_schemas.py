from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import ConfigError, load_config
from hegelplayer.schemas import (
    ANNOTATION_SCHEMA,
    DECISION_SCHEMA,
    HYPOTHESIS_MAINTENANCE_SCHEMA,
    REPEAT_ADJUDICATION_SCHEMA,
    REPLACEMENT_DECISION_SCHEMA,
    REVISION_SCHEMA,
    SYNTHESIS_SCHEMA,
    SchemaError,
    schemas_for_role,
    validate,
)


ROOT = Path(__file__).resolve().parents[1]


class ConfigSchemaTests(unittest.TestCase):
    def test_annotation_schema_uses_bounded_mentioned_objects(self) -> None:
        properties = ANNOTATION_SCHEMA["schema"]["properties"]
        self.assertNotIn("entities", properties)
        self.assertEqual(16, properties["mentioned_objects"]["maxItems"])
        self.assertIn("Concrete parser-referable", properties["mentioned_objects"]["description"])

    def test_default_configuration_loads_and_disables_recycling(self) -> None:
        config = load_config(ROOT / "hegelplayer.toml")
        self.assertEqual("one_shot", config.run.decision_mode)
        self.assertFalse(config.features.recycling)
        self.assertEqual(2, config.model.annotation.max_attempts)
        self.assertEqual(2, config.model.decision.max_attempts)
        self.assertEqual(
            {"chat_template_kwargs": {"enable_thinking": False}},
            config.model.annotation.extra_body,
        )
        self.assertEqual(
            {"chat_template_kwargs": {"enable_thinking": False}},
            config.model.decision.extra_body,
        )
        self.assertEqual(5, config.run.max_repeat_repair_rounds)
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "invalid.toml"
            path.write_text(source.replace("recycling = false", "recycling = true"), encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "recycling"):
                load_config(path)

    def test_decision_schema_rejects_extra_fields_and_bad_input(self) -> None:
        valid = {
            "intent": "Inspect the room.",
            "evidence": [],
            "expected_consequence": "Visible features may become clear.",
            "input": {"kind": "line", "text": "look"},

        }
        validate(valid, DECISION_SCHEMA)
        self.assertNotIn("repeat_justification", DECISION_SCHEMA["schema"]["properties"])
        with self.assertRaisesRegex(SchemaError, "unexpected fields: repeat_justification"):
            validate({**valid, "repeat_justification": None}, DECISION_SCHEMA)
        with self.assertRaises(SchemaError):
            validate({**valid, "secret_reasoning": "long narrative"}, DECISION_SCHEMA)
        with self.assertRaises(SchemaError):
            validate({**valid, "input": {"kind": "shell", "text": "whoami"}}, DECISION_SCHEMA)
        for key in ("q", "A", "7", "LEFT"):
            validate({**valid, "input": {"kind": "key", "text": key}}, DECISION_SCHEMA)
        with self.assertRaises(SchemaError):
            validate({**valid, "input": {"kind": "key", "text": "F12"}}, DECISION_SCHEMA)

    def test_generation_extra_body_cannot_replace_security_critical_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "invalid.toml"
            path.write_text(source + '\n[model.annotation.extra_body]\nresponse_format = "text"\n', encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "response_format"):
                load_config(path)
            path.write_text(source + '\n[model.annotation.extra_body]\nstructured_outputs = "unsafe"\n', encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "structured_outputs"):
                load_config(path)

    def test_every_prompt_role_has_the_applicable_response_schemas(self) -> None:
        expected = {
            "annotation": ["turn_annotation_v1"],
            "hypothesis-maintenance": ["hypothesis_maintenance_v1"],
            "repeat-adjudicator": ["repeat_adjudication_v1"],
            "one-shot": ["decision_v1"],
            "one-shot-repair": ["replacement_decision_v1"],
            "proposal": ["decision_v1"],
            "critique": ["critique_v1"],
            "revision": ["revision_v1"],
            "revision-repair": ["replacement_decision_v1"],
            "thesis": ["decision_v1"],
            "antithesis": ["critique_v1"],
            "synthesis": ["synthesis_v1"],
            "synthesis-repair": ["replacement_decision_v1"],
        }
        self.assertEqual(
            expected,
            {role: [schema["name"] for schema in schemas_for_role(role)] for role in expected},
        )

    def test_repeat_adjudicator_requires_matching_target_and_qualifying_evidence(self) -> None:
        context = {
            "adjudication_packet": {
                "adjudicated_input": {"kind": "line", "text": "east"},
                "latest_matching_execution": {"turn_id": 2, "output": "Antechamber"},
                "execution_predecessor": {"turn_id": 1, "output": "Drawbridge"},
                "candidate_evidence_turns": [
                    {"turn_id": 2, "output": "Antechamber; reception hall east."},
                    {"turn_id": 3, "output": "The portcullis rises."},
                ],
            },
        }
        validate(
            {
                "adjudicated_input": {"kind": "line", "text": "east"},
                "latest_matching_turn_id": 2,
                "verdict": "justified",
                "evidence": [{"turn_id": 2, "fact": "The resulting room has another east exit."}],
                "reason": "The matching execution moved into a new room where east is newly applicable.",
            },
            REPEAT_ADJUDICATION_SCHEMA,
            context=context,
        )
        with self.assertRaisesRegex(SchemaError, "post-command output"):
            validate(
                {
                    "adjudicated_input": {"kind": "line", "text": "east"},
                    "latest_matching_turn_id": 2,
                    "verdict": "justified",
                    "evidence": [],
                    "reason": "It might work.",
                },
                REPEAT_ADJUDICATION_SCHEMA,
                context=context,
            )
        with self.assertRaisesRegex(SchemaError, "does not match the requested repeat target"):
            validate(
                {
                    "adjudicated_input": {"kind": "line", "text": "west"},
                    "latest_matching_turn_id": 2,
                    "verdict": "unjustified",
                    "evidence": [],
                    "reason": "No change.",
                },
                REPEAT_ADJUDICATION_SCHEMA,
                context=context,
            )
        with self.assertRaisesRegex(SchemaError, "does not match the supplied latest execution"):
            validate(
                {
                    "adjudicated_input": {"kind": "line", "text": "east"},
                    "latest_matching_turn_id": 1,
                    "verdict": "unjustified",
                    "evidence": [],
                    "reason": "No change.",
                },
                REPEAT_ADJUDICATION_SCHEMA,
                context=context,
            )

    def test_evidence_schema_describes_turn_provenance_and_observed_facts(self) -> None:
        evidence = DECISION_SCHEMA["schema"]["properties"]["evidence"]
        self.assertIn("Turn-linked observed game facts", evidence["description"])
        self.assertIn("supplied game turn", evidence["items"]["properties"]["turn_id"]["description"])
        self.assertIn("not a plan", evidence["items"]["properties"]["fact"]["description"])

    def test_intent_schema_requires_a_bounded_progress_statement(self) -> None:
        intent = DECISION_SCHEMA["schema"]["properties"]["intent"]
        self.assertEqual(120, intent["maxLength"])
        self.assertIn("immediate useful progress", intent["description"])
        self.assertIn("decision-relevant information", intent["description"])
        valid = {
            "intent": "Learn why the telephone is ringing.",
            "evidence": [],
            "expected_consequence": "The game identifies the caller or reason for the call.",
            "input": {"kind": "line", "text": "answer telephone"},
        }
        validate(valid, DECISION_SCHEMA)
        with self.assertRaisesRegex(SchemaError, "intent is too long"):
            validate({**valid, "intent": "x" * 121}, DECISION_SCHEMA)

    def test_expected_consequence_schema_describes_future_response_without_a_text_pattern(self) -> None:
        expected = DECISION_SCHEMA["schema"]["properties"]["expected_consequence"]
        self.assertIn("simple-future prediction", expected["description"])
        self.assertNotIn("modal hedging", expected["description"])
        self.assertIn("immediate change to the player or game world", expected["description"])
        self.assertIn("never a later command", expected["description"])
        self.assertNotIn("pattern", expected)

    def test_hypothesis_maintenance_applies_operation_semantics(self) -> None:
        invalid = {"operations": [
                {
                    "operation": "set_status",
                    "hypothesis_id": "H0001",
                    "statement": "must be null",
                    "status": "confirmed",
                    "reason": "New evidence.",
                    "evidence_turn_ids": [0],
                }
            ]}
        with self.assertRaisesRegex(SchemaError, "statement must have type null"):
            validate(invalid, HYPOTHESIS_MAINTENANCE_SCHEMA)
        unknown = {
            "operations": [
                {
                    **invalid["operations"][0],
                    "hypothesis_id": "H9999",
                    "statement": None,
                }
            ],
        }
        with self.assertRaisesRegex(SchemaError, "unsupplied hypothesis_id"):
            validate(
                unknown,
                HYPOTHESIS_MAINTENANCE_SCHEMA,
                context={"active_hypotheses": [{"id": "H0001"}]},
            )

    def test_hypothesis_operation_schema_has_disjoint_create_and_status_shapes(self) -> None:
        operation = HYPOTHESIS_MAINTENANCE_SCHEMA["schema"]["properties"]["operations"]["items"]
        create, set_status = operation["anyOf"]
        self.assertEqual("create", create["properties"]["operation"]["const"])
        self.assertEqual("null", create["properties"]["hypothesis_id"]["type"])
        self.assertEqual("null", create["properties"]["status"]["type"])
        self.assertEqual("set_status", set_status["properties"]["operation"]["const"])
        self.assertEqual("null", set_status["properties"]["statement"]["type"])

    def test_replacement_contract_rejects_forbidden_commands_and_legacy_field(self) -> None:
        replacement = {
            "intent": "Try another route.",
            "evidence": [],
            "expected_consequence": "The game may describe another location.",
            "input": {"kind": "line", "text": "  LOOK  "},

        }
        context = {
            "application_control": {
                "required_action": "choose_replacement",
                "forbidden_inputs": [
                    {"id": "F1", "kind": "LINE", "normalized_text": "look"},
                ],
            },
            "untrusted_game_context": {"current_turn": {"turn_id": 2, "output": "A room."}},
        }
        with self.assertRaisesRegex(SchemaError, "forbidden input F1"):
            validate(replacement, REPLACEMENT_DECISION_SCHEMA, context=context)
        with self.assertRaisesRegex(SchemaError, "unexpected fields: repeat_justification"):
            validate(
                {**replacement, "input": {"kind": "line", "text": "north"},
                 "repeat_justification": "Try again."},
                REPLACEMENT_DECISION_SCHEMA,
                context=context,
            )


if __name__ == "__main__":
    unittest.main()
