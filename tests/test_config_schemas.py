from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import ConfigError, load_config
from hegelplayer.schemas import (
    ANNOTATION_SCHEMA,
    DECISION_SCHEMA,
    HYPOTHESIS_MAINTENANCE_SCHEMA,
    REPEAT_DECISION_SCHEMA,
    REPEAT_ADJUDICATION_SCHEMA,
    REPEAT_REVISION_SCHEMA,
    REPEAT_SYNTHESIS_SCHEMA,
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
            "repeat_justification": None,
            "input": {"kind": "line", "text": "look"},

        }
        validate(valid, DECISION_SCHEMA)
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
            "one-shot-repair": ["decision_repeat_repair_v1"],
            "proposal": ["decision_v1"],
            "critique": ["critique_v1"],
            "revision": ["revision_v1"],
            "revision-repair": ["revision_repeat_repair_v1"],
            "thesis": ["decision_v1"],
            "antithesis": ["critique_v1"],
            "synthesis": ["synthesis_v1"],
            "synthesis-repair": ["synthesis_repeat_repair_v1"],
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
            "repeat_justification": None,
            "input": {"kind": "line", "text": "answer telephone"},
        }
        validate(valid, DECISION_SCHEMA)
        with self.assertRaisesRegex(SchemaError, "intent is too long"):
            validate({**valid, "intent": "x" * 121}, DECISION_SCHEMA)

    def test_expected_consequence_schema_describes_future_response_without_a_text_pattern(self) -> None:
        expected = DECISION_SCHEMA["schema"]["properties"]["expected_consequence"]
        self.assertIn("simple-future prediction", expected["description"])
        self.assertIn("modal hedging", expected["description"])
        self.assertIn("player will or should do next", expected["description"])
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

    def test_nested_repeat_repairs_enforce_resolution_contract(self) -> None:
        repeated = {
            "intent": "Inspect.",
            "evidence": [],
            "expected_consequence": "The room may be described.",
            "repeat_justification": None,
            "input": {"kind": "line", "text": "look"},

        }
        critique = {
            "verdict": "revise", "identified_risk": "Repeated input.", "evidence": [],
            "recommended_change": "Choose another command.",
        }
        context = {
            "context": {"current_turn": {"turn_id": 2, "output": "Nothing changed."}},
            "repeat_repair": {
                "rejected_decision": repeated,
                "assessment": {"latest_attempt_turn_id": 1},
            },
        }
        with self.assertRaisesRegex(SchemaError, "must change the rejected input"):
            validate(
                {
                    "resolution": "replace", "critique": critique,
                    "final_decision": repeated,
                },
                REPEAT_REVISION_SCHEMA,
                context=context,
            )
        with self.assertRaisesRegex(SchemaError, "must explain a justify resolution"):
            validate(
                {
                    "resolution": "justify", "choice": "retain", "rationale": "Try again.",
                    "final_decision": repeated,
                },
                REPEAT_SYNTHESIS_SCHEMA,
                context=context,
            )

    def test_repeat_repair_rejects_a_command_forbidden_for_the_current_turn(self) -> None:
        replacement = {
            "intent": "Try another route.",
            "evidence": [],
            "expected_consequence": "The game may describe another location.",
            "repeat_justification": None,
            "input": {"kind": "line", "text": "  LOOK  "},

        }
        context = {
            "context": {"current_turn": {"turn_id": 2, "output": "A room."}},
            "repeat_repair": {
                "rejected_decision": {**replacement, "input": {"kind": "line", "text": "north"}},
                "assessment": {"latest_attempt_turn_id": 1},
                "forbidden_commands": [{"input": {"kind": "LINE", "text": "look"}}],
            },
        }
        with self.assertRaisesRegex(SchemaError, "forbidden for this turn"):
            validate(
                {"resolution": "replace", "final_decision": replacement},
                REPEAT_DECISION_SCHEMA,
                context=context,
            )

    def test_repeat_repair_can_cite_matching_execution_post_output(self) -> None:
        repeated = {
            "intent": "Continue through the next room.",
            "evidence": [{"turn_id": 2, "fact": "The antechamber has an east exit."}],
            "expected_consequence": "The player enters the reception hall.",
            "repeat_justification": "The prior east moved into a new room with another east exit.",
            "input": {"kind": "line", "text": "east"},

        }
        context = {
            "context": {"current_turn": {"turn_id": 2, "output": "Antechamber; east exit."}},
            "repeat_repair": {
                "rejected_decision": {**repeated, "repeat_justification": None, "evidence": []},
                "assessment": {"latest_attempt_turn_id": 2},
                "forbidden_commands": [],
            },
        }
        validate(
            {"resolution": "justify", "final_decision": repeated},
            REPEAT_DECISION_SCHEMA,
            context=context,
        )


if __name__ == "__main__":
    unittest.main()
