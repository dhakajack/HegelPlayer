from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from hegelplayer.config import ConfigError, load_config
from hegelplayer.schemas import DECISION_SCHEMA, SchemaError, validate


ROOT = Path(__file__).resolve().parents[1]


class ConfigSchemaTests(unittest.TestCase):
    def test_default_configuration_loads_and_disables_recycling(self) -> None:
        config = load_config(ROOT / "hegelplayer.toml")
        self.assertEqual("one_shot", config.run.decision_mode)
        self.assertFalse(config.features.recycling)
        self.assertEqual(2, config.model.annotation.max_attempts)
        self.assertEqual(2, config.model.decision.max_attempts)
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
            "hypothesis_operations": [],
        }
        validate(valid, DECISION_SCHEMA)
        with self.assertRaises(SchemaError):
            validate({**valid, "secret_reasoning": "long narrative"}, DECISION_SCHEMA)
        with self.assertRaises(SchemaError):
            validate({**valid, "input": {"kind": "shell", "text": "whoami"}}, DECISION_SCHEMA)

    def test_generation_extra_body_cannot_replace_security_critical_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source = (ROOT / "hegelplayer.toml").read_text(encoding="utf-8")
            path = Path(temporary) / "invalid.toml"
            path.write_text(source + '\n[model.annotation.extra_body]\nresponse_format = "text"\n', encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "response_format"):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
