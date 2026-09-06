"""TOML configuration with small, explicit validation boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
import tomllib
from typing import Any, Mapping


class ConfigError(ValueError):
    """Configuration is missing, malformed, or internally inconsistent."""


@dataclass(frozen=True)
class GenerationConfig:
    temperature: float = 0.0
    max_tokens: int = 400
    max_attempts: int = 2
    extra_body: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunConfig:
    decision_mode: str = "one_shot"
    max_turns: int = 100
    immediate_context_turns: int = 2
    human_checkpoint: bool = True
    max_repeat_repair_rounds: int = 5


@dataclass(frozen=True)
class FeatureConfig:
    retrieval: bool = True
    hypotheses: bool = False
    candidate_change_verification: bool = True
    window_context_annotation: bool = False
    recycling: bool = False


@dataclass(frozen=True)
class ModelConfig:
    backend: str = "omlx"
    base_url: str = "http://127.0.0.1:8000/v1"
    model_id: str = ""
    managed: bool = True
    timeout_seconds: float = 600.0
    annotation: GenerationConfig = field(default_factory=GenerationConfig)
    decision: GenerationConfig = field(default_factory=lambda: GenerationConfig(temperature=0.2))


@dataclass(frozen=True)
class InterpreterConfig:
    backend: str = "tmux-dfrotz"
    dfrotz_path: str = "dfrotz"
    bocfel_path: str = "build/remglk-stack/bin/bocfel"
    glulxe_path: str = "build/remglk-stack/bin/glulxe"
    width: int = 100
    height: int = 40
    prompt_timeout_seconds: float = 30.0
    quiet_period_seconds: float = 0.25


@dataclass(frozen=True)
class RetrievalConfig:
    enabled: bool = True
    max_turns: int = 6
    max_characters: int = 8000
    candidate_limit: int = 50
    same_location_soft_limit: int = 2
    use_annotations: bool = True


@dataclass(frozen=True)
class PresentationConfig:
    player_context_mode: str = "off"
    current_max_characters: int = 1000


@dataclass(frozen=True)
class InterfacePlayerConfig:
    intake_adapter_mode: str = "off"
    max_consecutive_operations: int = 12


@dataclass(frozen=True)
class AppConfig:
    run: RunConfig = field(default_factory=RunConfig)
    features: FeatureConfig = field(default_factory=FeatureConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    interpreter: InterpreterConfig = field(default_factory=InterpreterConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    presentation: PresentationConfig = field(default_factory=PresentationConfig)
    interface_player: InterfacePlayerConfig = field(default_factory=InterfacePlayerConfig)

    def with_overrides(
        self,
        *,
        decision_mode: str | None = None,
        max_turns: int | None = None,
        human_checkpoint: bool | None = None,
        retrieval: bool | None = None,
        interface_intake: str | None = None,
    ) -> "AppConfig":
        run = replace(
            self.run,
            decision_mode=decision_mode if decision_mode is not None else self.run.decision_mode,
            max_turns=max_turns if max_turns is not None else self.run.max_turns,
            human_checkpoint=human_checkpoint if human_checkpoint is not None else self.run.human_checkpoint,
        )
        features = replace(self.features, retrieval=retrieval if retrieval is not None else self.features.retrieval)
        retrieval_config = replace(
            self.retrieval,
            enabled=retrieval if retrieval is not None else self.retrieval.enabled,
        )
        interface_player = replace(
            self.interface_player,
            intake_adapter_mode=(
                interface_intake
                if interface_intake is not None
                else self.interface_player.intake_adapter_mode
            ),
        )
        result = replace(
            self,
            run=run,
            features=features,
            retrieval=retrieval_config,
            interface_player=interface_player,
        )
        _validate(result)
        return result


def _table(value: object, name: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{name} must be a TOML table")
    return value


def _generation(value: object, default: GenerationConfig) -> GenerationConfig:
    table = _table(value, "model generation")
    extra_body = _table(table.get("extra_body"), "extra_body")
    reserved = {
        "model", "messages", "temperature", "max_tokens", "response_format",
        "structured_outputs", "guided_grammar",
    } & set(extra_body)
    if reserved:
        raise ConfigError(f"model generation extra_body cannot override: {', '.join(sorted(reserved))}")
    return GenerationConfig(
        temperature=float(table.get("temperature", default.temperature)),
        max_tokens=int(table.get("max_tokens", default.max_tokens)),
        max_attempts=int(table.get("max_attempts", default.max_attempts)),
        extra_body=extra_body,
    )


def load_config(path: Path) -> AppConfig:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"could not read configuration {path}: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"invalid TOML in {path}: {error}") from error

    run = _table(data.get("run"), "run")
    features = _table(data.get("features"), "features")
    model = _table(data.get("model"), "model")
    interpreter = _table(data.get("interpreter"), "interpreter")
    retrieval = _table(data.get("retrieval"), "retrieval")
    presentation = _table(data.get("presentation"), "presentation")
    interface_player = _table(data.get("interface_player"), "interface_player")
    annotation_default = GenerationConfig()
    decision_default = GenerationConfig(temperature=0.2)
    config = AppConfig(
        run=RunConfig(
            decision_mode=str(run.get("decision_mode", "one_shot")),
            max_turns=int(run.get("max_turns", 100)),
            immediate_context_turns=int(run.get("immediate_context_turns", 2)),
            human_checkpoint=bool(run.get("human_checkpoint", True)),
            max_repeat_repair_rounds=int(run.get("max_repeat_repair_rounds", 5)),
        ),
        features=FeatureConfig(
            retrieval=bool(features.get("retrieval", True)),
            hypotheses=bool(features.get("hypotheses", False)),
            candidate_change_verification=bool(features.get("candidate_change_verification", True)),
            window_context_annotation=bool(features.get("window_context_annotation", False)),
            recycling=bool(features.get("recycling", False)),
        ),
        model=ModelConfig(
            backend=str(model.get("backend", "omlx")),
            base_url=str(model.get("base_url", "http://127.0.0.1:8000/v1")),
            model_id=str(model.get("model_id", "")),
            managed=bool(model.get("managed", True)),
            timeout_seconds=float(model.get("timeout_seconds", 600.0)),
            annotation=_generation(model.get("annotation"), annotation_default),
            decision=_generation(model.get("decision"), decision_default),
        ),
        interpreter=InterpreterConfig(
            backend=str(interpreter.get("backend", "tmux-dfrotz")),
            dfrotz_path=str(interpreter.get("dfrotz_path", "dfrotz")),
            bocfel_path=str(interpreter.get("bocfel_path", "build/remglk-stack/bin/bocfel")),
            glulxe_path=str(interpreter.get("glulxe_path", "build/remglk-stack/bin/glulxe")),
            width=int(interpreter.get("width", 100)),
            height=int(interpreter.get("height", 40)),
            prompt_timeout_seconds=float(interpreter.get("prompt_timeout_seconds", 30.0)),
            quiet_period_seconds=float(interpreter.get("quiet_period_seconds", 0.25)),
        ),
        retrieval=RetrievalConfig(
            enabled=bool(retrieval.get("enabled", True)),
            max_turns=int(retrieval.get("max_turns", 6)),
            max_characters=int(retrieval.get("max_characters", 8000)),
            candidate_limit=int(retrieval.get("candidate_limit", 50)),
            same_location_soft_limit=int(retrieval.get("same_location_soft_limit", 2)),
            use_annotations=bool(retrieval.get("use_annotations", True)),
        ),
        presentation=PresentationConfig(
            player_context_mode=str(presentation.get("player_context_mode", "off")),
            current_max_characters=int(presentation.get("current_max_characters", 1000)),
        ),
        interface_player=InterfacePlayerConfig(
            intake_adapter_mode=str(interface_player.get("intake_adapter_mode", "off")),
            max_consecutive_operations=int(interface_player.get("max_consecutive_operations", 12)),
        ),
    )
    _validate(config)
    return config


def _validate(config: AppConfig) -> None:
    if config.run.decision_mode not in {"one_shot", "critique_revise", "full_hegel"}:
        raise ConfigError("run.decision_mode must be one_shot, critique_revise, or full_hegel")
    if config.run.max_turns < 1:
        raise ConfigError("run.max_turns must be positive")
    if config.run.immediate_context_turns < 0:
        raise ConfigError("run.immediate_context_turns must not be negative")
    if not 1 <= config.run.max_repeat_repair_rounds <= 20:
        raise ConfigError("run.max_repeat_repair_rounds must be between 1 and 20")
    if config.features.recycling:
        raise ConfigError("recursive decision recycling is not implemented in the baseline")
    if not config.model.model_id.strip():
        raise ConfigError("model.model_id must be configured")
    if config.model.backend not in {"omlx", "openai-compatible"}:
        raise ConfigError("model.backend must be omlx or openai-compatible")
    if config.interpreter.backend not in {"tmux-dfrotz", "remglk"}:
        raise ConfigError("interpreter.backend must be tmux-dfrotz or remglk")
    if not config.interpreter.dfrotz_path.strip():
        raise ConfigError("interpreter.dfrotz_path must not be blank")
    if not config.interpreter.bocfel_path.strip() or not config.interpreter.glulxe_path.strip():
        raise ConfigError("interpreter Bocfel and Glulxe paths must not be blank")
    if config.interpreter.width < 1 or config.interpreter.height < 1:
        raise ConfigError("interpreter width and height must be positive")
    if config.interpreter.prompt_timeout_seconds <= 0 or config.interpreter.quiet_period_seconds <= 0:
        raise ConfigError("interpreter timeout and quiet period must be positive")
    for name, generation in (("annotation", config.model.annotation), ("decision", config.model.decision)):
        if generation.max_tokens < 1:
            raise ConfigError(f"model.{name}.max_tokens must be positive")
        if not 1 <= generation.max_attempts <= 3:
            raise ConfigError(f"model.{name}.max_attempts must be between 1 and 3")
        if generation.temperature < 0:
            raise ConfigError(f"model.{name}.temperature must not be negative")
    if config.retrieval.max_turns < 0 or config.retrieval.max_characters < 0:
        raise ConfigError("retrieval budgets must not be negative")
    if config.retrieval.candidate_limit < 1:
        raise ConfigError("retrieval.candidate_limit must be positive")
    if config.presentation.player_context_mode not in {"off", "current"}:
        raise ConfigError("presentation.player_context_mode must be off or current")
    if config.presentation.current_max_characters < 1:
        raise ConfigError("presentation.current_max_characters must be positive")
    if config.interface_player.intake_adapter_mode not in {"off", "shadow", "enabled"}:
        raise ConfigError("interface_player.intake_adapter_mode must be off, shadow, or enabled")
    if not 1 <= config.interface_player.max_consecutive_operations <= 100:
        raise ConfigError("interface_player.max_consecutive_operations must be between 1 and 100")
    if (
        config.interface_player.intake_adapter_mode != "off"
        and config.interpreter.backend != "remglk"
    ):
        raise ConfigError("interface_player intake adapter requires interpreter.backend = remglk")
