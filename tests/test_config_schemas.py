from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import ConfigError, load_config
from hegelplayer.schemas import (
    ANNOTATION_SCHEMA,
    DECISION_SCHEMA,
    HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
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
        self.assertIn("source-grounded", properties["apparent_state_changes"]["description"])

    def test_successful_annotation_requires_an_explicit_apparent_change(self) -> None:
        annotation = {
            "schema_version": "turn-annotation-v1",
            "location_label": "Lantern Gallery",
            "mentioned_objects": [],
            "npcs": [],
            "interaction_mode": "normal",
            "outcome": "success",
            "observations": [],
            "apparent_state_changes": [],
            "hypothesis_relevance": [],
        }
        with self.assertRaisesRegex(SchemaError, "requires at least one explicit source-grounded change"):
            validate(annotation, ANNOTATION_SCHEMA)
        annotation["apparent_state_changes"] = ["The player is now in the Lantern Gallery."]
        validate(annotation, ANNOTATION_SCHEMA)

    def test_hypothesis_free_annotation_contract_omits_relationships(self) -> None:
        properties = HYPOTHESIS_FREE_ANNOTATION_SCHEMA["schema"]["properties"]
        self.assertNotIn("hypothesis_relevance", properties)
        self.assertEqual(
            ["turn_annotation_no_hypotheses_v1"],
            [schema["name"] for schema in schemas_for_role("annotation", hypotheses_enabled=False)],
        )
        annotation = {
            "schema_version": "turn-annotation-v1",
            "location_label": "Lantern Gallery",
            "mentioned_objects": [],
            "npcs": [],
            "interaction_mode": "normal",
            "outcome": "success",
            "observations": [],
            "apparent_state_changes": ["The player is now in the Lantern Gallery."],
        }
        validate(annotation, HYPOTHESIS_FREE_ANNOTATION_SCHEMA)
        with self.assertRaisesRegex(SchemaError, "unexpected fields: hypothesis_relevance"):
            validate(
                {**annotation, "hypothesis_relevance": []},
                HYPOTHESIS_FREE_ANNOTATION_SCHEMA,
            )

    def test_default_configuration_loads_and_disables_recycling(self) -> None:
        config = load_config(ROOT / "hegelplayer.toml")
        self.assertEqual("one_shot", config.run.decision_mode)
        self.assertFalse(config.features.recycling)
        self.assertFalse(config.features.window_context_annotation)
        self.assertEqual("off", config.presentation.player_context_mode)
        self.assertEqual("off", config.interface_player.intake_adapter_mode)
        self.assertEqual(12, config.interface_player.max_consecutive_operations)
        self.assertEqual(1000, config.presentation.current_max_characters)
        self.assertEqual("build/remglk-stack/bin/bocfel", config.interpreter.bocfel_path)
        self.assertEqual("build/remglk-stack/bin/glulxe", config.interpreter.glulxe_path)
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

    def test_interface_intake_command_line_override_is_validated(self) -> None:
        config = load_config(ROOT / "hegelplayer.toml")
        with self.assertRaisesRegex(ConfigError, "requires interpreter.backend = remglk"):
            config.with_overrides(interface_intake="enabled")

    def test_remglk_backend_is_opt_in_and_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "remglk.toml"
            path.write_text(source.replace('backend = "tmux-dfrotz"', 'backend = "remglk"'), encoding="utf-8")
            self.assertEqual("remglk", load_config(path).interpreter.backend)
            path.write_text(source.replace('backend = "tmux-dfrotz"', 'backend = "unknown"'), encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "tmux-dfrotz or remglk"):
                load_config(path)

    def test_current_presentation_context_is_opt_in_and_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "presentation.toml"
            path.write_text(
                source.replace('player_context_mode = "off"', 'player_context_mode = "current"'),
                encoding="utf-8",
            )
            self.assertEqual("current", load_config(path).presentation.player_context_mode)
            path.write_text(
                source.replace('player_context_mode = "off"', 'player_context_mode = "full"'),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ConfigError, "off or current"):
                load_config(path)
            path.write_text(
                source.replace("current_max_characters = 1000", "current_max_characters = 0"),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ConfigError, "must be positive"):
                load_config(path)

    def test_interface_intake_adapter_is_default_off_and_remglk_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "interface.toml"
            path.write_text(
                source.replace(
                    'backend = "tmux-dfrotz"', 'backend = "remglk"', 1,
                ).replace('intake_adapter_mode = "off"', 'intake_adapter_mode = "shadow"'),
                encoding="utf-8",
            )
            self.assertEqual("shadow", load_config(path).interface_player.intake_adapter_mode)
            path.write_text(
                source.replace('intake_adapter_mode = "off"', 'intake_adapter_mode = "enabled"'),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ConfigError, "requires interpreter.backend = remglk"):
                load_config(path)
            path.write_text(
                source.replace('intake_adapter_mode = "off"', 'intake_adapter_mode = "invalid"'),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ConfigError, "off, shadow, or enabled"):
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
        for key in ("q", "A", "7", "LEFT", "BACKSPACE"):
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
        properties = REPEAT_ADJUDICATION_SCHEMA["schema"]["properties"]
        self.assertIn("observable property governing", properties["verdict"]["description"])
        self.assertIn("same-target involvement", properties["reason"]["description"])
        context = {
            "adjudication_packet": {
                "adjudicated_input": {"kind": "line", "text": "east"},
                "timeline": {
                    "state_before_matching_command": {"turn_id": 1, "location_label": "Drawbridge"},
                    "matching_command": {
                        "issued_from_state_turn_id": 1,
                        "resulting_state_turn_id": 2,
                        "input": {"kind": "line", "text": "east"},
                    },
                    "state_after_matching_command": {"turn_id": 2, "location_label": "Antechamber"},
                    "current_decision_state": {"turn_id": 2, "location_label": "Antechamber"},
                    "state_after_is_current_decision_state": True,
                },
                "canonical_turn_records": [
                    {"turn_id": 1, "output": "Drawbridge"},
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
        with self.assertRaisesRegex(SchemaError, "unsupplied turns"):
            validate(
                {
                    "adjudicated_input": {"kind": "line", "text": "east"},
                    "latest_matching_turn_id": 2,
                    "verdict": "justified",
                    "evidence": [{"turn_id": 99, "fact": "An invented exit appears."}],
                    "reason": "The invented turn changes the context.",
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
        context = {
            "current_turn": {
                "turn_id": 0,
                "annotation": {"hypothesis_relevance": [
                    {"hypothesis_id": "H0001", "relation": "resolves", "evidence": "The gate opens."},
                ]},
            },
            "active_hypotheses": [{"id": "H0001"}, {"id": "H0002"}],
        }
        valid = {"operations": [{
            "operation": "resolve", "hypothesis_id": "H0001",
            "reason": "The gate opens.", "evidence_turn_ids": [0],
        }]}
        validate(valid, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)
        wrong_relation = {"operations": [{**valid["operations"][0], "operation": "falsify"}]}
        with self.assertRaisesRegex(SchemaError, "requires current annotation relation disproves"):
            validate(wrong_relation, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)
        unknown = {"operations": [{**valid["operations"][0], "hypothesis_id": "H9999"}]}
        with self.assertRaisesRegex(SchemaError, "unsupplied hypothesis_id"):
            validate(unknown, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)
        stale_evidence = {"operations": [{**valid["operations"][0], "evidence_turn_ids": [1]}]}
        with self.assertRaisesRegex(SchemaError, "only the supplied current turn"):
            validate(stale_evidence, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)

    def test_hypothesis_operation_schema_has_four_strict_shapes(self) -> None:
        operation = HYPOTHESIS_MAINTENANCE_SCHEMA["schema"]["properties"]["operations"]["items"]
        create, falsify, resolve, retire = operation["anyOf"]
        self.assertEqual("create", create["properties"]["operation"]["const"])
        self.assertEqual("null", create["properties"]["hypothesis_id"]["type"])
        self.assertIn("disproof_condition", create["required"])
        self.assertIn("decision_relevance", create["required"])
        self.assertEqual("falsify", falsify["properties"]["operation"]["const"])
        self.assertEqual("resolve", resolve["properties"]["operation"]["const"])
        self.assertEqual("retire", retire["properties"]["operation"]["const"])

        self.assertIn("one principal truth condition", create["properties"]["statement"]["description"])
        self.assertIn("make the complete statement false", create["properties"]["disproof_condition"]["description"])
        self.assertIn("true versus false", create["properties"]["decision_relevance"]["description"])

    def test_hypothesis_operations_limit_and_order_creation(self) -> None:
        create = {
            "operation": "create", "hypothesis_id": None,
            "statement": "The brass token opens the iron gate.",
            "disproof_condition": "The game explicitly says the token does not fit the iron gate.",
            "decision_relevance": "Determines whether another way through the gate is needed.",
            "reason": "Both objects are present.", "evidence_turn_ids": [0],
        }
        context = {
            "current_turn": {"turn_id": 0, "annotation": {"hypothesis_relevance": []}},
            "active_hypotheses": [{"id": "H0001"}],
        }
        with self.assertRaisesRegex(SchemaError, "at most one create"):
            validate({"operations": [create, create]}, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)
        retire = {
            "operation": "retire", "hypothesis_id": "H0001",
            "reason": "The route is no longer relevant.", "evidence_turn_ids": [0],
        }
        with self.assertRaisesRegex(SchemaError, "create must be the final"):
            validate({"operations": [create, retire]}, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)
        with self.assertRaisesRegex(SchemaError, "more than once"):
            validate({"operations": [retire, retire]}, HYPOTHESIS_MAINTENANCE_SCHEMA, context=context)

    def test_hypothesis_evidence_is_independent_of_recorded_observations(self) -> None:
        annotation = {
            "schema_version": "turn-annotation-v1",
            "location_label": "Gallery",
            "mentioned_objects": ["iron gate"],
            "npcs": [],
            "interaction_mode": "normal",
            "outcome": "success",
            "observations": ["The brass token opens the iron gate."],
            "apparent_state_changes": ["The iron gate is open."],
            "hypothesis_relevance": [{
                "hypothesis_id": "H0001", "relation": "resolves",
                "evidence": "The brass token opens the iron gate.",
            }],
        }
        context = {"active_hypotheses": [{"id": "H0001"}]}
        validate(annotation, ANNOTATION_SCHEMA, context=context)
        annotation["observations"] = []
        validate(annotation, ANNOTATION_SCHEMA, context=context)
        annotation["hypothesis_relevance"][0]["relation"] = "disproves"
        annotation["hypothesis_relevance"][0]["evidence"] = "The token does not fit the lock."
        validate(annotation, ANNOTATION_SCHEMA, context=context)

        evidence_schema = (
            ANNOTATION_SCHEMA["schema"]["properties"]["hypothesis_relevance"]
            ["items"]["properties"]["evidence"]
        )
        self.assertIn("independent of observations", evidence_schema["description"])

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
