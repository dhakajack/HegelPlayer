from __future__ import annotations

from dataclasses import replace
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hegelplayer.checkpoint import ConsoleCheckpoint
from hegelplayer.config import (
    AppConfig, FeatureConfig, GenerationConfig, InterpreterConfig, ModelConfig,
    InterfacePlayerConfig, PresentationConfig, RunConfig,
)
from hegelplayer.interpreter import InterpreterInput, InterpreterOutput, ReadOnlyTmuxClientError
from hegelplayer.metrics import derive_metrics
from hegelplayer.model import ModelError, StructuredModelError
from hegelplayer.runner import (
    GameRunner, _previous_decision_after_dispatch, _recover_input_for_ready_state, create_run,
)
from hegelplayer.remglk import RemGlkSession
from tests.helpers import make_store


ANNOTATION = {
    "schema_version": "turn-annotation-v1", "location_label": "Outside", "mentioned_objects": [], "npcs": [],
    "interaction_mode": "normal", "outcome": "informational", "observations": [],
    "apparent_state_changes": [], "hypothesis_relevance": [],
}
DECISION = {
    "intent": "Inspect.", "evidence": [], "expected_consequence": "The game may describe nearby details.",
    "input": {"kind": "line", "text": "look"}
}


class FakeSession:
    session_name = "fake-game-session"

    def __init__(self, response_reason="prompt"):
        self.closed = False
        self.inputs = []
        self.response_reason = response_reason

    def start(self, game_path):
        return InterpreterOutput("Opening text.", "prompt")

    def submit(self, value):
        self.inputs.append(value)
        return InterpreterOutput("You have won.", self.response_reason)

    def is_alive(self):
        return not self.closed

    def close(self):
        self.closed = True


class BlockingOnceSession(FakeSession):
    def __init__(self):
        super().__init__()
        self.blocked = False

    def submit(self, value):
        if not self.blocked:
            self.blocked = True
            raise ReadOnlyTmuxClientError(self.session_name, ("/dev/ttys006",))
        return super().submit(value)


def presentation(location, generation, input_type="line"):
    return {
        "schema_version": 1,
        "protocol": "remglk",
        "generation": generation,
        "windows": [
            {"id": 1, "type": "grid", "rock": 2, "text": f" {location}   Score: 0"},
            {"id": 2, "type": "buffer", "rock": 1, "text": "Accumulated story text."},
        ],
        "changes": [],
        "input_requests": [{"id": 2, "type": input_type, "gen": generation}],
        "flat_text": "Opening text." if generation == 1 else "You have won.",
        "protocol_updates": [],
    }


class StructuredFakeSession:
    vm = "zmachine"
    executable = "/tmp/bocfel"

    def __init__(self):
        self.closed = False
        self.inputs = []

    def start(self, game_path):
        return InterpreterOutput("Opening text.", "line_input", presentation("Outside", 1))

    def submit(self, value):
        self.inputs.append(value)
        return InterpreterOutput("You have won.", "line_input", presentation("Inside", 2))

    def is_alive(self):
        return not self.closed

    def close(self):
        self.closed = True


class CharacterPromptSession(StructuredFakeSession):
    def start(self, game_path):
        return InterpreterOutput(
            "[Press Space To Continue]",
            "char_input",
            presentation("Hoosegow", 1, "char"),
        )

    def submit(self, value):
        self.inputs.append(value)
        return InterpreterOutput("You have won.", "line_input", presentation("Jail", 2))


def numbered_choice_presentation(generation=1):
    return {
        "schema_version": 1,
        "protocol": "remglk",
        "generation": generation,
        "windows": [{
            "id": 2, "type": "buffer", "rock": 1,
            "left": 0, "top": 0, "width": 80, "height": 24,
        }],
        "changes": [{"id": 2, "type": "buffer", "text": "Choose:\n1) Read instructions\n2) Skip"}],
        "input_requests": [{"id": 2, "type": "line", "gen": generation}],
        "flat_text": "Choose:\n1) Read instructions\n2) Skip",
        "protocol_updates": [],
    }


class NumberedChoiceSession(StructuredFakeSession):
    def start(self, game_path):
        return InterpreterOutput(
            "Choose:\n1) Read instructions\n2) Skip",
            "line_input",
            numbered_choice_presentation(),
        )

    def submit(self, value):
        self.inputs.append(value)
        return InterpreterOutput("You have won.", "line_input", presentation("End", 2))


class BareSpacePromptSession(StructuredFakeSession):
    def start(self, game_path):
        value = presentation("Instructions", 1, "char")
        value["windows"][0]["lines"] = [{
            "line": 0,
            "content": [{"style": "alert", "text": "Instructions"}],
        }]
        return InterpreterOutput("[Please press SPACE.]", "char_input", value)

    def submit(self, value):
        self.inputs.append(value)
        return InterpreterOutput("You have won.", "line_input", presentation("End", 2))


def help_menu_presentation(generation):
    text = (
        "Help\n"
        "N = next subject                 P = previous\n"
        "ENTER = read subject             Q = resume game\n\n"
        "> Instructions\n"
        "  Commands"
    )
    return {
        "schema_version": 1,
        "protocol": "remglk",
        "generation": generation,
        "windows": [{
            "id": 1, "type": "grid", "rock": 2, "text": text,
            "left": 0, "top": 0, "width": 80, "height": 8,
            "gridwidth": 80, "gridheight": 8,
        }],
        "changes": [{"id": 1, "type": "grid", "text": text}],
        "input_requests": [{"id": 1, "type": "char", "gen": generation}],
        "flat_text": "",
        "protocol_updates": [],
    }


class HelpArticleLoopSession(StructuredFakeSession):
    def start(self, game_path):
        return InterpreterOutput("", "char_input", help_menu_presentation(1))

    def submit(self, value):
        self.inputs.append(value)
        if len(self.inputs) == 1:
            article = presentation("Instructions", 2, "char")
            return InterpreterOutput(
                "The guide says games may wait until you press ENTER or some other key, "
                "so that text can be read.\n[Please press SPACE.]",
                "char_input",
                article,
            )
        if len(self.inputs) == 2:
            return InterpreterOutput("", "char_input", help_menu_presentation(3))
        return InterpreterOutput("You have won.", "line_input", presentation("End", 4))


class FakeRoles:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append(role)
        if self.fail:
            raise RuntimeError("model failed")
        if role == "annotation":
            result = dict(ANNOTATION)
            if turn_id == 1:
                result["outcome"] = "terminal"
            return result
        if role == "hypothesis-maintenance":
            return {"operations": []}
        if role == "one-shot":
            return dict(DECISION)
        raise AssertionError(role)


class InterfaceRoles(FakeRoles):
    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "interface-player":
            self.calls.append(role)
            return {
                "selected_control_id": "C1",
                "expected_interface_effect": "The instructions option will be selected.",
            }
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class FailingInterfaceRoles(FakeRoles):
    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "interface-player":
            self.calls.append(role)
            raise ModelError("interface specialist unavailable")
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class HelpLoopRoles(FakeRoles):
    def __init__(self):
        super().__init__()
        self.interface_controls = []

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "annotation":
            self.calls.append(role)
            result = dict(ANNOTATION)
            if turn_id == 3:
                result["outcome"] = "terminal"
            return result
        if role == "interface-player":
            self.calls.append(role)
            controls = data["current_interface"]["controls"]
            self.interface_controls.append([item["key"] for item in controls])
            wanted = "ENTER" if len(self.interface_controls) == 1 else "Q"
            selected = next(item["control_id"] for item in controls if item["key"] == wanted)
            return {
                "selected_control_id": selected,
                "expected_interface_effect": (
                    "Read the selected instructions."
                    if wanted == "ENTER" else "Resume ordinary gameplay."
                ),
            }
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class BlankLineRoles(FakeRoles):
    def __init__(self):
        super().__init__()
        self.decision_context = None

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "one-shot":
            self.calls.append(role)
            self.decision_context = data
            return {
                **DECISION,
                "input": {"kind": "line", "text": " "},
            }
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class WindowContextRoles(FakeRoles):
    def __init__(self):
        super().__init__()
        self.annotation_inputs = []

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "annotation":
            self.calls.append(role)
            self.annotation_inputs.append(data)
            result = dict(ANNOTATION)
            if turn_id == 1:
                result["location_label"] = "Inside"
                result["outcome"] = "terminal"
            return result
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class RepeatingRoles(FakeRoles):
    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append(role)
        if role == "annotation":
            return dict(ANNOTATION)
        if role == "hypothesis-maintenance":
            return {"operations": []}
        if role == "repeat-adjudicator":
            return {
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": "No relevant changed circumstance is supplied.",
            }
        if role == "one-shot-repair":
            return dict(DECISION)
        if role == "one-shot":
            return dict(DECISION)
        raise AssertionError(role)


class SequenceDecisionRoles(RepeatingRoles):
    def __init__(self, commands):
        super().__init__()
        self.commands = iter(commands)

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "annotation":
            self.calls.append(role)
            return dict(ANNOTATION)
        if role == "hypothesis-maintenance":
            self.calls.append(role)
            return {"operations": []}
        if role == "repeat-adjudicator":
            self.calls.append(role)
            return {
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": "No relevant changed circumstance is supplied.",
            }
        if role == "one-shot":
            self.calls.append(role)
            return {**DECISION, "input": {"kind": "line", "text": next(self.commands)}}
        raise AssertionError(role)


class FailingRepeatRepairRoles(RepeatingRoles):
    def __init__(self):
        super().__init__()
        self.decision_calls = 0

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "annotation":
            self.calls.append(role)
            return dict(ANNOTATION)
        if role == "hypothesis-maintenance":
            self.calls.append(role)
            return {"operations": []}
        if role == "repeat-adjudicator":
            self.calls.append(role)
            return {
                "verdict": "insufficient_evidence",
                "evidence": [],
                "reason": "No relevant changed circumstance is supplied.",
            }
        if role in {"one-shot", "one-shot-repair"}:
            self.calls.append(role)
            self.decision_calls += 1
            if self.decision_calls == 3:
                raise StructuredModelError("structured completion must be a JSON object", "[]", finish_reason="length")
            return dict(DECISION)
        raise AssertionError(role)


class HypothesisRoles(FakeRoles):
    def __init__(self, *, degrade=False):
        super().__init__()
        self.degrade = degrade
        self.decision_context = None

    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        self.calls.append(role)
        if role == "annotation":
            result = dict(ANNOTATION)
            if turn_id == 1:
                result["outcome"] = "terminal"
            return result
        if role == "hypothesis-maintenance":
            if self.degrade:
                raise ModelError("maintenance failed")
            return {"operations": [{
                "operation": "create",
                "hypothesis_id": None,
                "statement": "The brass key may open a locked door.",
                "disproof_condition": "The game explicitly says the brass key does not fit the locked door.",
                "decision_relevance": "Determines whether another way through the locked door is needed.",
                "reason": "The opening mentions a brass key.",
                "evidence_turn_ids": [turn_id],
            }]}
        if role == "one-shot":
            self.decision_context = data
            return dict(DECISION)
        raise AssertionError(role)


class ExhaustedDecisionRoles(FakeRoles):
    def call(self, role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
        if role == "one-shot":
            self.calls.append(role)
            raise ModelError("one-shot attempts exhausted")
        return super().call(
            role, data, schema, generation,
            turn_id=turn_id, decision_id=decision_id, version=version,
        )


class RunnerTests(unittest.TestCase):
    def _config(self):
        return AppConfig(run=RunConfig(max_turns=5, human_checkpoint=False), model=ModelConfig(model_id="test", managed=False))

    def _hypothesis_config(self):
        return replace(self._config(), features=FeatureConfig(hypotheses=True))

    def _interface_config(self, mode):
        return replace(
            self._config(),
            interpreter=InterpreterConfig(backend="remglk"),
            interface_player=InterfacePlayerConfig(intake_adapter_mode=mode),
        )

    def test_end_to_end_fake_run_retains_transcript_events_and_no_reflection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            session = FakeSession()
            displayed = []
            runner = GameRunner(
                config=self._config(), store=store, session=session, roles=FakeRoles(),
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=displayed.append,
            )
            status = runner.run(story)
            self.assertEqual("terminal", status)
            self.assertEqual(["look"], [item.text for item in session.inputs])
            self.assertIn("Opening text.", store.transcript_path.read_text(encoding="utf-8"))
            self.assertIn("You have won.", store.transcript_path.read_text(encoding="utf-8"))
            self.assertFalse((store.directory / "reflection.md").exists())
            self.assertTrue(store.mechanics_path.is_file())
            self.assertIn("Manifest status: terminal", store.mechanics_path.read_text(encoding="utf-8"))
            self.assertEqual("terminal", store.read_manifest()["status"])
            self.assertEqual([], store.verify())
            self.assertIn("tmux attach -f ignore-size -t fake-game-session", displayed[0])
            self.assertIn("Do not use attach -r", displayed[0])
            self.assertTrue(any("Opening text." in item for item in displayed))
            self.assertTrue(any("You have won." in item for item in displayed))
            self.assertTrue(any("DECISION · D0000 · ONE SHOT" in item for item in displayed))
            self.assertTrue(any("Intent: Inspect." in item for item in displayed))
            self.assertTrue(any("Expected consequence: The game may describe nearby details." in item for item in displayed))

    def test_interface_intake_off_preserves_existing_decision_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = InterfaceRoles()
            session = NumberedChoiceSession()
            runner = GameRunner(
                config=self._config(), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(["look"], [item.text for item in session.inputs])
            self.assertNotIn("interface_intake_observed", [item["type"] for item in store.events()])
            self.assertNotIn("interface-player", roles.calls)

    def test_interface_intake_shadow_records_without_changing_decision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = InterfaceRoles()
            session = NumberedChoiceSession()
            runner = GameRunner(
                config=self._interface_config("shadow"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(["look"], [item.text for item in session.inputs])
            events = [item for item in store.events() if item["type"] == "interface_intake_observed"]
            self.assertEqual(2, len(events))
            self.assertEqual("ready", events[0]["data"]["status"])
            self.assertEqual("shadow_only", events[0]["data"]["authority"])
            self.assertNotIn("interface-player", roles.calls)

    def test_interface_intake_enabled_uses_constrained_specialist_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = InterfaceRoles()
            session = NumberedChoiceSession()
            runner = GameRunner(
                config=self._interface_config("enabled"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual([InterpreterInput("1", "line")], session.inputs)
            self.assertIn("interface-player", roles.calls)
            self.assertNotIn("one-shot", roles.calls)
            decisions = [item for item in store.events() if item["type"] == "interface_player_decision"]
            self.assertEqual(1, len(decisions))
            self.assertEqual("specialist_model", decisions[0]["data"]["source"])
            self.assertEqual("1", decisions[0]["data"]["selected_control"]["key"])
            metrics = derive_metrics(store)
            self.assertEqual(1, metrics["interface_player_decisions"])
            self.assertEqual(1, metrics["interface_player_model_decisions"])
            self.assertEqual({"declined": 1, "ready": 1}, metrics["interface_intake_statuses"])
            mechanics = store.mechanics_path.read_text(encoding="utf-8")
            self.assertIn("Conservative interface intake ran in **enabled** mode", mechanics)
            self.assertIn("Interface decision source: **specialist_model**", mechanics)

    def test_interface_intake_enabled_dispatches_known_continuation_without_model(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = InterfaceRoles()
            session = CharacterPromptSession()
            runner = GameRunner(
                config=self._interface_config("enabled"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual([InterpreterInput("SPACE", "key")], session.inputs)
            self.assertNotIn("interface-player", roles.calls)
            self.assertNotIn("one-shot", roles.calls)
            metrics = derive_metrics(store)
            self.assertEqual(1, metrics["interface_player_deterministic_decisions"])

    def test_bare_space_prompt_bypasses_general_player_and_repeat_guard(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = InterfaceRoles()
            session = BareSpacePromptSession()
            runner = GameRunner(
                config=self._interface_config("enabled"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual([InterpreterInput("SPACE", "key")], session.inputs)
            self.assertNotIn("interface-player", roles.calls)
            self.assertNotIn("one-shot", roles.calls)
            self.assertFalse(any(
                event["type"].startswith("repeat_") for event in store.events()
            ))

    def test_immediate_identical_menu_return_temporarily_suppresses_reactivation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = HelpLoopRoles()
            session = HelpArticleLoopSession()
            runner = GameRunner(
                config=self._interface_config("enabled"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(
                [InterpreterInput("ENTER", "key"), InterpreterInput("SPACE", "key"),
                 InterpreterInput("Q", "key")],
                session.inputs,
            )
            self.assertIn("ENTER", roles.interface_controls[0])
            self.assertNotIn("ENTER", roles.interface_controls[1])
            suppressions = [
                event for event in store.events()
                if event["type"] == "interface_control_suppressed"
            ]
            self.assertEqual(1, len(suppressions))
            self.assertEqual(0, suppressions[0]["data"]["prior_activation_turn_id"])
            self.assertEqual(1, derive_metrics(store)["interface_control_suppressions"])
            self.assertIn(
                "withheld for this decision only",
                store.mechanics_path.read_text(encoding="utf-8"),
            )
            decisions = [
                event for event in store.events()
                if event["type"] == "interface_player_decision"
            ]
            self.assertEqual(
                decisions[0]["data"]["objective"]["statement"],
                decisions[2]["data"]["objective"]["statement"],
            )
            self.assertEqual("application_default", decisions[2]["data"]["objective"]["source"])

    def test_human_override_replaces_rejected_model_intent_for_next_interface(self) -> None:
        proposed = {**DECISION, "intent": "Search the attic."}
        carried = _previous_decision_after_dispatch(
            proposed, InterpreterInput("help", "line"), human_override=True,
        )
        self.assertEqual(
            "Use the help or information interface opened at the human checkpoint.",
            carried["intent"],
        )
        self.assertEqual({"kind": "line", "text": "help"}, carried["input"])
        unchanged = _previous_decision_after_dispatch(
            proposed, InterpreterInput("look", "line"), human_override=False,
        )
        self.assertEqual("Search the attic.", unchanged["intent"])

    def test_interface_specialist_failure_fails_open_to_ordinary_player(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = FailingInterfaceRoles()
            session = NumberedChoiceSession()
            runner = GameRunner(
                config=self._interface_config("enabled"), store=store, session=session, roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual([InterpreterInput("look", "line")], session.inputs)
            self.assertEqual(["interface-player", "one-shot"], [
                role for role in roles.calls if role in {"interface-player", "one-shot"}
            ])
            self.assertEqual(1, derive_metrics(store)["interface_player_degraded"])
            self.assertIn(
                "Interface delegation failed open; the ordinary player retained control.",
                store.mechanics_path.read_text(encoding="utf-8"),
            )

    def test_hypothesis_maintenance_precedes_and_informs_command_selection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = HypothesisRoles()
            runner = GameRunner(
                config=self._hypothesis_config(), store=store, session=FakeSession(), roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(
                ["annotation", "hypothesis-maintenance", "one-shot", "annotation"],
                roles.calls,
            )
            hypothesis = roles.decision_context["active_hypotheses"][0]
            self.assertEqual("H0001", hypothesis["id"])
            self.assertEqual([0], hypothesis["latest_evidence_turn_ids"])
            self.assertIn("does not fit", hypothesis["disproof_condition"])
            self.assertIn("another way", hypothesis["decision_relevance"])
            self.assertNotIn("history", hypothesis)
            self.assertIn("hypothesis_maintenance_completed", [event["type"] for event in store.events()])
            self.assertIn(
                "Hypothesis maintenance proposed",
                store.mechanics_path.read_text(encoding="utf-8"),
            )

    def test_structured_window_context_is_opt_in_and_location_comparison_is_shadow_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = WindowContextRoles()
            displayed = []
            config = replace(
                self._config(),
                features=FeatureConfig(window_context_annotation=True),
            )
            runner = GameRunner(
                config=config,
                store=store,
                session=StructuredFakeSession(),
                roles=roles,
                checkpoint=ConsoleCheckpoint(False),
                runtime=None,
                output_function=displayed.append,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(2, len(store.turns()))
            self.assertTrue(all(turn.presentation is not None for turn in store.turns()))
            self.assertTrue(all("window_context" in item for item in roles.annotation_inputs))
            diagnostics = [
                event for event in store.events() if event["type"] == "window_location_diagnostic"
            ]
            epochs = [
                event for event in store.events() if event["type"] == "presentation_epoch_observed"
            ]
            self.assertEqual(2, len(diagnostics))
            self.assertEqual(2, len(epochs))
            self.assertTrue(all(event["data"]["authority"] == "shadow_only" for event in diagnostics))
            self.assertTrue(all(event["data"]["authority"] == "shadow_only" for event in epochs))
            metrics = derive_metrics(store)
            self.assertEqual(2, metrics["structured_game_output_turns"])
            self.assertEqual(2, metrics["window_location_matched_turns"])
            self.assertEqual(1.0, metrics["window_location_match_rate"])
            self.assertEqual(2, metrics["presentation_epoch_observations"])
            self.assertEqual(1, metrics["presentation_epoch_transitions"])
            self.assertLess(displayed[0].index("WINDOW 1"), displayed[0].index("WINDOW 2"))
            self.assertLess(displayed[0].index("WINDOW 2"), displayed[0].index("INPUT REQUEST"))
            report = store.mechanics_path.read_text(encoding="utf-8")
            self.assertIn("Screen-ordered game display", report)
            self.assertIn("Exact structured presentation", report)
            self.assertIn("comparison is **shadow-only**", report)

    def test_current_presentation_reaches_player_only_when_explicitly_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = HypothesisRoles()
            config = replace(
                self._config(),
                presentation=PresentationConfig(player_context_mode="current"),
            )
            runner = GameRunner(
                config=config,
                store=store,
                session=StructuredFakeSession(),
                roles=roles,
                checkpoint=ConsoleCheckpoint(False),
                runtime=None,
                output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            current = roles.decision_context["current_presentation"]
            self.assertEqual("gameplay_lane", current["routing"]["lane"])
            self.assertEqual("Outside Score: 0", current["nonbuffer_display"]["windows"][0]["rows"][0]["text"])
            self.assertNotIn("current_presentation", str(roles.decision_context["immediate_history"]))
            self.assertNotIn("current_presentation", str(roles.decision_context["retrieved_history"]))

    def test_character_prompt_recovers_blank_line_proposal_and_continues(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.zblorb"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = BlankLineRoles()
            session = CharacterPromptSession()
            runner = GameRunner(
                config=self._config(),
                store=store,
                session=session,
                roles=roles,
                checkpoint=ConsoleCheckpoint(False),
                runtime=None,
                output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual([InterpreterInput("SPACE", "key")], session.inputs)
            requirement = roles.decision_context["interpreter_input_requirement"]
            self.assertEqual("key", requirement["kind"])
            self.assertEqual("application_controlled_protocol_constraint", requirement["authority"])
            recoveries = [
                event for event in store.events()
                if event["type"] == "interpreter_input_recovered"
            ]
            self.assertEqual(1, len(recoveries))
            self.assertEqual(
                {"kind": "line", "text": " "},
                recoveries[0]["data"]["original_input"],
            )
            self.assertEqual(1, derive_metrics(store)["interpreter_input_recoveries"])
            self.assertIn(
                "recovered before dispatch",
                store.mechanics_path.read_text(encoding="utf-8"),
            )

    def test_input_recovery_converts_common_forms_and_uses_bounded_fallbacks(self) -> None:
        value, detail = _recover_input_for_ready_state(InterpreterInput("yes", "line"), "char_input")
        self.assertEqual(InterpreterInput("y", "key"), value)
        self.assertIsNotNone(detail)
        value, detail = _recover_input_for_ready_state(InterpreterInput("UP", "key"), "line_input")
        self.assertEqual(InterpreterInput("up", "line"), value)
        self.assertIsNotNone(detail)
        value, detail = _recover_input_for_ready_state(InterpreterInput("x" * 201, "line"), "line_input")
        self.assertEqual(InterpreterInput("look", "line"), value)
        self.assertIn("continuity fallback", detail["reason"])

    def test_location_metrics_exclude_empty_or_zero_height_grid_comparisons(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = make_store(Path(temporary))
            store.append_event("window_location_diagnostic", {
                "location_label": "Hoosegow",
                "grid_windows_compared": 1,
                "matches": 0,
                "comparisons": [{
                    "text": "",
                    "whole_label_contained": False,
                    "window_geometry": {"gridheight": 0, "height": 0},
                }],
            }, turn_id=0)
            store.append_event("window_location_diagnostic", {
                "location_label": "Jail Cell",
                "grid_windows_compared": 1,
                "matches": 1,
                "comparisons": [{
                    "text": "Jail Cell  Score: 0/24",
                    "whole_label_contained": True,
                    "window_geometry": {"gridheight": 1, "height": 1},
                }],
            }, turn_id=1)
            metrics = derive_metrics(store)
            self.assertEqual(1, metrics["window_location_comparable_turns"])
            self.assertEqual(1, metrics["window_location_matched_turns"])
            self.assertEqual(1.0, metrics["window_location_match_rate"])

    def test_hypothesis_maintenance_failure_is_explicit_and_nonfatal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            runner = GameRunner(
                config=self._hypothesis_config(), store=store, session=FakeSession(),
                roles=HypothesisRoles(degrade=True), checkpoint=ConsoleCheckpoint(False),
                runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertIn("hypothesis_maintenance_degraded", [event["type"] for event in store.events()])
            self.assertEqual(1, derive_metrics(store)["degraded_hypothesis_maintenance"])

    def test_exhausted_primary_decision_continues_and_dispatches_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            displayed = []
            session = FakeSession()
            runner = GameRunner(
                config=self._config(), store=store, session=session,
                roles=ExhaustedDecisionRoles(), checkpoint=ConsoleCheckpoint(False),
                runtime=None, output_function=displayed.append,
            )
            self.assertEqual("terminal", runner.run(story))
            self.assertEqual(["look"], [item.text for item in session.inputs])
            self.assertEqual(1, derive_metrics(store)["deterministic_decision_fallbacks"])
            mechanics = store.mechanics_path.read_text(encoding="utf-8")
            self.assertIn("Run continued using deterministic_interaction_input", mechanics)
            self.assertTrue(any("one-shot exhausted its structured attempts" in item for item in displayed))

    def test_failed_run_directory_and_raw_opening_are_retained(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            runner = GameRunner(
                config=self._config(), store=store, session=FakeSession(), roles=FakeRoles(fail=True),
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            with self.assertRaisesRegex(RuntimeError, "model failed"):
                runner.run(story)
            self.assertTrue(store.directory.is_dir())
            self.assertIn("Opening text.", store.transcript_path.read_text(encoding="utf-8"))
            self.assertEqual("failed", store.read_manifest()["status"])
            self.assertIn("run_failed", [event["type"] for event in store.events()])
            self.assertTrue(store.mechanics_path.is_file())
            self.assertIn("Manifest status: failed", store.mechanics_path.read_text(encoding="utf-8"))

    def test_process_termination_stops_after_annotating_final_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            roles = FakeRoles()
            original_call = roles.call

            def nonterminal(role, data, schema, generation, *, turn_id, decision_id=None, version="v1"):
                if role == "annotation":
                    return dict(ANNOTATION)
                return original_call(role, data, schema, generation, turn_id=turn_id, decision_id=decision_id, version=version)

            roles.call = nonterminal
            runner = GameRunner(
                config=self._config(), store=store, session=FakeSession("terminated"), roles=roles,
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("interpreter_terminated", runner.run(story))
            self.assertEqual(2, len(store.turns()))

    def test_exhausted_repeat_repair_warns_and_uses_normal_checkpoint_policy(self) -> None:
        for checkpoint_enabled in (False, True):
            with self.subTest(checkpoint_enabled=checkpoint_enabled), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                story = root / "story.z5"
                story.write_text("fixture", encoding="utf-8")
                store = make_store(root / "runs", f"repeat-{checkpoint_enabled}")
                displayed = []
                answers = iter(["", "", "", ""])
                checkpoint = ConsoleCheckpoint(
                    checkpoint_enabled,
                    lambda prompt: next(answers),
                )
                runner = GameRunner(
                    config=replace(
                        self._config(),
                        run=RunConfig(
                            max_turns=2,
                            human_checkpoint=checkpoint_enabled,
                            max_repeat_repair_rounds=1,
                        ),
                    ),
                    store=store,
                    session=FakeSession(),
                    roles=RepeatingRoles(),
                    checkpoint=checkpoint,
                    runtime=None,
                    output_function=displayed.append,
                )
                with redirect_stdout(io.StringIO()):
                    self.assertEqual("max_turns", runner.run(story))
                self.assertEqual(["look", "inventory"], [item.text for item in runner.session.inputs])
                self.assertTrue(any("repeat repair exhausted" in item for item in displayed))
                self.assertIn("repeat_repair_exhausted", [event["type"] for event in store.events()])

    def test_human_override_can_repeat_without_model_repeat_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            answers = iter(["", "", "", "look"])
            runner = GameRunner(
                config=replace(self._config(), run=RunConfig(max_turns=2, human_checkpoint=True)),
                store=store,
                session=FakeSession(),
                roles=SequenceDecisionRoles(["look", "north"]),
                checkpoint=ConsoleCheckpoint(True, lambda prompt: next(answers)),
                runtime=None,
                output_function=lambda value: None,
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual("max_turns", runner.run(story))
            self.assertEqual(["look", "look"], [item.text for item in runner.session.inputs])
            self.assertNotIn("repeat_proposal_detected", [event["type"] for event in store.events()])

    def test_human_quit_override_finalizes_without_dispatching_to_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            session = FakeSession()
            answers = iter(["end this run", " quit "])
            displayed = []
            runner = GameRunner(
                config=replace(self._config(), run=RunConfig(max_turns=5, human_checkpoint=True)),
                store=store,
                session=session,
                roles=FakeRoles(),
                checkpoint=ConsoleCheckpoint(True, lambda prompt: next(answers)),
                runtime=None,
                output_function=displayed.append,
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual("human_quit", runner.run(story))
            self.assertEqual([], session.inputs)
            self.assertTrue(session.closed)
            self.assertEqual("human_quit", store.read_manifest()["status"])
            self.assertIn("Manifest status: human_quit", store.mechanics_path.read_text(encoding="utf-8"))
            event_types = [event["type"] for event in store.events()]
            self.assertIn("human_checkpoint", event_types)
            self.assertIn("human_quit_requested", event_types)
            self.assertNotIn("command_selected", event_types)
            self.assertNotIn("command_executed", event_types)
            self.assertEqual(1, derive_metrics(store)["human_quit_requests"])
            self.assertTrue(any("ending the run" in item for item in displayed))

    def test_create_run_manifest_hashes_game_and_prompts_and_disables_reflection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture story", encoding="utf-8")
            prompts = Path(__file__).resolve().parents[1] / "prompts"
            no_think = GenerationConfig(
                extra_body={"chat_template_kwargs": {"enable_thinking": False}}
            )
            config = replace(
                self._hypothesis_config(),
                model=replace(
                    self._config().model,
                    annotation=no_think,
                    decision=replace(no_think, temperature=0.2),
                ),
            )
            store, runner = create_run(
                game_path=story,
                config=config,
                runs_root=root / "runs",
                prompts_path=prompts,
                checkpoint=ConsoleCheckpoint(False),
            )
            try:
                manifest = store.read_manifest()
                self.assertEqual("z5", manifest["game"]["format"])
                self.assertEqual(64, len(manifest["game"]["sha256"]))
                self.assertEqual(64, len(manifest["prompts"]["annotation"]["sha256"]))
                self.assertEqual(
                    ["repeat_adjudication_v1"],
                    [
                        schema["name"]
                        for schema in manifest["prompts"]["repeat-adjudicator"]["schemas"]
                    ],
                )
                self.assertTrue(
                    (store.directory / manifest["prompts"]["repeat-adjudicator"]["snapshot"]).is_file()
                )
                self.assertEqual(
                    ["hypothesis_maintenance_v1"],
                    [schema["name"] for schema in manifest["prompts"]["hypothesis-maintenance"]["schemas"]],
                )
                self.assertEqual(
                    ["replacement_decision_v1"],
                    [schema["name"] for schema in manifest["prompts"]["one-shot-repair"]["schemas"]],
                )
                self.assertEqual(
                    ["turn_annotation_v1"],
                    [schema["name"] for schema in manifest["prompts"]["annotation"]["schemas"]],
                )
                snapshot = store.directory / manifest["prompts"]["annotation"]["snapshot"]
                self.assertTrue(snapshot.is_file())
                self.assertEqual(
                    (prompts / manifest["prompts"]["annotation"]["filename"]).read_text(encoding="utf-8"),
                    snapshot.read_text(encoding="utf-8"),
                )
                self.assertFalse(manifest["features"]["per_run_reflection"])
                self.assertEqual(
                    {"enable_thinking": False},
                    manifest["model"]["generation"]["annotation"]["extra_body"][
                        "chat_template_kwargs"
                    ],
                )
                self.assertEqual(
                    {"enable_thinking": False},
                    manifest["model"]["generation"]["decision"]["extra_body"][
                        "chat_template_kwargs"
                    ],
                )
                self.assertEqual(
                    "omlx_native_structured_outputs",
                    manifest["model"]["schema_enforcement"],
                )
            finally:
                runner.retrieval.close()

    def test_enabled_interface_intake_snapshots_reviewed_specialist_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture story", encoding="utf-8")
            prompts = Path(__file__).resolve().parents[1] / "prompts"
            store, runner = create_run(
                game_path=story,
                config=self._interface_config("enabled"),
                runs_root=root / "runs",
                prompts_path=prompts,
                checkpoint=ConsoleCheckpoint(False),
            )
            try:
                manifest = store.read_manifest()
                specialist = manifest["prompts"]["interface-player"]
                self.assertEqual("interface-player-v1.system.txt", specialist["filename"])
                self.assertEqual([], specialist["schemas"])
                snapshot = store.directory / specialist["snapshot"]
                self.assertEqual(
                    (prompts / "interface-player-v1.system.txt").read_bytes(),
                    snapshot.read_bytes(),
                )
                self.assertEqual(
                    (
                        Path(__file__).resolve().parents[1]
                        / "fixtures/interface-player/INTERFACE-PLAYER-v1.2.system.txt"
                    ).read_bytes(),
                    snapshot.read_bytes(),
                )
            finally:
                runner.retrieval.close()

    def test_hypothesis_free_run_snapshots_its_distinct_annotation_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture story", encoding="utf-8")
            prompts = Path(__file__).resolve().parents[1] / "prompts"
            base = self._config()
            config = replace(
                base,
                features=replace(base.features, hypotheses=False),
            )
            store, runner = create_run(
                game_path=story,
                config=config,
                runs_root=root / "runs",
                prompts_path=prompts,
                checkpoint=ConsoleCheckpoint(False),
            )
            try:
                manifest = store.read_manifest()
                annotation = manifest["prompts"]["annotation"]
                self.assertEqual("v2", annotation["version"])
                self.assertEqual("annotation-v2.system.txt", annotation["filename"])
                self.assertEqual(
                    "c7e2c179f861ff928e5d20d443c32e44a4140d5062447d958c6c5582c512154e",
                    annotation["sha256"],
                )
                self.assertEqual(
                    ["turn_annotation_no_hypotheses_v1"],
                    [schema["name"] for schema in annotation["schemas"]],
                )
                self.assertNotIn("hypothesis-maintenance", manifest["prompts"])
                self.assertFalse(manifest["features"]["hypotheses"])
                self.assertTrue(manifest["features"]["candidate_change_verification"])
                verifier = manifest["prompts"]["candidate-change-verifier"]
                self.assertEqual("v1", verifier["version"])
                self.assertEqual("candidate-change-verifier-v1.system.txt", verifier["filename"])
                self.assertEqual(
                    ["candidate_change_verification_v2"],
                    [schema["name"] for schema in verifier["schemas"]],
                )
                self.assertEqual(
                    "3f51f8e55eed92c6c957d26f8d49234feff10f773a2c3529dfcd357aaac8ea1c",
                    verifier["sha256"],
                )
                verifier_snapshot = store.directory / verifier["snapshot"]
                self.assertEqual(
                    (prompts / "candidate-change-verifier-v1.system.txt").read_text(encoding="utf-8"),
                    verifier_snapshot.read_text(encoding="utf-8"),
                )
                snapshot = store.directory / annotation["snapshot"]
                self.assertEqual(
                    (prompts / "annotation-v2.system.txt").read_text(encoding="utf-8"),
                    snapshot.read_text(encoding="utf-8"),
                )
            finally:
                runner.retrieval.close()

    def test_create_run_routes_glulx_to_opt_in_remglk_backend_and_records_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.gblorb"
            story.write_bytes(b"FORM fixture")
            bin_root = root / "stack" / "bin"
            bin_root.mkdir(parents=True)
            bocfel = bin_root / "bocfel"
            glulxe = bin_root / "glulxe"
            bocfel.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            glulxe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            bocfel.chmod(0o755)
            glulxe.chmod(0o755)
            glulxe_sha256 = hashlib.sha256(glulxe.read_bytes()).hexdigest()
            (root / "stack" / "build-manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "components": {
                            "remglk": {"name": "RemGlk", "version": "0.3.2"},
                            "bocfel": {"name": "Bocfel", "version": "2.5"},
                            "glulxe": {
                                "name": "Glulxe",
                                "version": "0.6.1",
                                "executable_sha256": glulxe_sha256,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            base = self._config()
            config = replace(
                base,
                interpreter=InterpreterConfig(
                    backend="remglk",
                    bocfel_path=str(bocfel),
                    glulxe_path=str(glulxe),
                ),
            )
            store, runner = create_run(
                game_path=story,
                config=config,
                runs_root=root / "runs",
                prompts_path=Path(__file__).resolve().parents[1] / "prompts",
                checkpoint=ConsoleCheckpoint(False),
            )
            try:
                manifest = store.read_manifest()
                self.assertIsInstance(runner.session, RemGlkSession)
                self.assertEqual("remglk", manifest["interpreter"]["protocol"])
                self.assertEqual("glulx", manifest["interpreter"]["vm"])
                self.assertEqual(str(glulxe), manifest["interpreter"]["executable"])
                self.assertEqual(64, len(manifest["interpreter"]["executable_sha256"]))
                self.assertEqual("Glulxe 0.6.1", manifest["interpreter"]["version"])
                self.assertIsNone(manifest["interpreter"]["version_probe_output"])
                self.assertEqual(
                    "verified_bootstrap_manifest",
                    manifest["interpreter"]["components"]["source"],
                )
                self.assertEqual(
                    "RemGlk",
                    manifest["interpreter"]["components"]["io_library"]["name"],
                )
            finally:
                runner.retrieval.close()

    def test_interactive_run_pauses_and_retries_same_command_after_viewer_detaches(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            answers = iter(["", "", ""])
            checkpoint = ConsoleCheckpoint(True, lambda prompt: next(answers))
            displayed = []
            runner = GameRunner(
                config=replace(self._config(), run=RunConfig(max_turns=5, human_checkpoint=True)),
                store=store,
                session=BlockingOnceSession(),
                roles=FakeRoles(),
                checkpoint=checkpoint,
                runtime=None,
                output_function=displayed.append,
            )
            with redirect_stdout(io.StringIO()):
                self.assertEqual("terminal", runner.run(story))
            event_types = [event["type"] for event in store.events()]
            self.assertIn("command_dispatch_blocked", event_types)
            self.assertEqual(1, event_types.count("command_executed"))
            self.assertTrue(any("Detach the viewer" in item for item in displayed))

    def test_report_failure_warns_without_changing_status_or_masking_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            displayed = []
            runner = GameRunner(
                config=self._config(), store=store, session=FakeSession(), roles=FakeRoles(),
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=displayed.append,
            )
            with patch("hegelplayer.runner.write_mechanics_report", side_effect=OSError("disk full")):
                self.assertEqual("terminal", runner.run(story))
            self.assertEqual("terminal", store.read_manifest()["status"])
            self.assertTrue(any("hegel-report" in value and "disk full" in value for value in displayed))

            failed_store = make_store(root / "failed-runs", "failed")
            failed_runner = GameRunner(
                config=self._config(), store=failed_store, session=FakeSession(), roles=FakeRoles(fail=True),
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            with patch("hegelplayer.runner.write_mechanics_report", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(RuntimeError, "model failed"):
                    failed_runner.run(story)
            self.assertEqual("failed", failed_store.read_manifest()["status"])

    def test_interrupted_run_gets_a_terminal_report(self) -> None:
        class InterruptingSession(FakeSession):
            def start(self, game_path):
                raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            runner = GameRunner(
                config=self._config(), store=store, session=InterruptingSession(), roles=FakeRoles(),
                checkpoint=ConsoleCheckpoint(False), runtime=None, output_function=lambda value: None,
            )
            self.assertEqual("interrupted", runner.run(story))
            self.assertTrue(store.mechanics_path.is_file())
            self.assertIn("Manifest status: interrupted", store.mechanics_path.read_text(encoding="utf-8"))

    def test_structurally_failed_repeat_repair_continues_to_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            story = root / "story.z5"
            story.write_text("fixture", encoding="utf-8")
            store = make_store(root / "runs")
            displayed = []
            runner = GameRunner(
                config=replace(
                    self._config(),
                    run=RunConfig(max_turns=2, human_checkpoint=False, max_repeat_repair_rounds=1),
                ),
                store=store,
                session=FakeSession(),
                roles=FailingRepeatRepairRoles(),
                checkpoint=ConsoleCheckpoint(False),
                runtime=None,
                output_function=displayed.append,
            )
            self.assertEqual("max_turns", runner.run(story))
            event_types = [event["type"] for event in store.events()]
            self.assertIn("repeat_repair_failed", event_types)
            self.assertNotIn("run_failed", event_types)
            self.assertEqual(2, event_types.count("human_checkpoint"))
            self.assertEqual(["look", "inventory"], [item.text for item in runner.session.inputs])
            self.assertTrue(any("repeat repair round failed" in value.lower() for value in displayed))


if __name__ == "__main__":
    unittest.main()
