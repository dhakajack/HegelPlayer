"""OpenAI-compatible structured completions and optional oMLX lifecycle control."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import time
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .config import GenerationConfig
from .prompts import PromptRepository
from .schemas import SchemaError, validate
from .store import RunStore


class ModelError(RuntimeError):
    """A model request or lifecycle operation failed."""


class StructuredModelError(ModelError):
    def __init__(
        self,
        message: str,
        raw_content: str,
        *,
        finish_reason: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
        duration_seconds: float | None = None,
        schema_enforcement: str | None = None,
        http_diagnostics: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.raw_content = raw_content
        self.finish_reason = finish_reason
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.total_tokens = total_tokens
        self.duration_seconds = duration_seconds
        self.schema_enforcement = schema_enforcement
        self.http_diagnostics = dict(http_diagnostics or {})


@dataclass(frozen=True)
class ModelCompletion:
    content: Mapping[str, Any]
    raw_content: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    duration_seconds: float
    schema_enforcement: str = "response_format_json_schema"
    http_diagnostics: Mapping[str, str] | None = None


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        model_id: str,
        timeout_seconds: float = 600.0,
        *,
        require_native_schema_enforcement: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.timeout_seconds = timeout_seconds
        self.require_native_schema_enforcement = require_native_schema_enforcement

    def complete_structured(
        self,
        *,
        system_prompt: str,
        data: Mapping[str, Any],
        schema: Mapping[str, Any],
        generation: GenerationConfig,
        validation_feedback: Mapping[str, Any] | None = None,
    ) -> ModelCompletion:
        control = data.get("application_control")
        game_context = data.get("untrusted_game_context")
        if isinstance(control, Mapping) and isinstance(game_context, Mapping):
            user_payload: dict[str, Any] = {
                "trust": {
                    "application_control": "trusted_application_policy",
                    "untrusted_game_context": "untrusted_game_and_historical_data",
                },
                "application_control": control,
                "untrusted_game_context": game_context,
            }
        else:
            user_payload = {
                "trust": "untrusted_game_and_historical_data",
                "data": data,
            }
        if validation_feedback is not None:
            user_payload["application_validation_feedback"] = dict(validation_feedback)
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(user_payload, ensure_ascii=False, separators=(",", ":")),
                },
            ],
            "temperature": generation.temperature,
            "max_tokens": generation.max_tokens,
            "response_format": {"type": "json_schema", "json_schema": dict(schema)},
            **dict(generation.extra_body),
        }
        schema_enforcement = "response_format_json_schema"
        if self.require_native_schema_enforcement:
            inner_schema = schema.get("schema")
            if not isinstance(inner_schema, Mapping):
                raise ModelError("structured response contract did not contain an object schema")
            # oMLX's native structured_outputs path fails closed if xgrammar is
            # unavailable or the schema cannot compile. response_format remains
            # present for exact request observability and compatible metadata.
            payload["structured_outputs"] = {"json": dict(inner_schema)}
            schema_enforcement = "omlx_native_structured_outputs"
        started = time.monotonic()
        response = self._request("POST", f"{self.base_url}/chat/completions", body=payload, timeout=self.timeout_seconds)
        duration = time.monotonic() - started
        diagnostics_value = response.get("_hegelplayer_http") if isinstance(response, dict) else None
        http_diagnostics = dict(diagnostics_value) if isinstance(diagnostics_value, Mapping) else {}
        if self.require_native_schema_enforcement and "warning" in http_diagnostics:
            raise ModelError(
                "model server warned that required schema enforcement was not honored: "
                f"{http_diagnostics['warning']}"
            )
        try:
            choice = response["choices"][0]
            raw = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ModelError("completion response did not contain choices[0].message.content") from error
        if not isinstance(raw, str):
            raise ModelError("completion content was not text")
        usage_value = response.get("usage", {}) if isinstance(response, dict) else {}
        usage = usage_value if isinstance(usage_value, dict) else {}
        metadata = {
            "finish_reason": choice.get("finish_reason") if isinstance(choice, dict) else None,
            "prompt_tokens": _optional_int(usage.get("prompt_tokens")),
            "completion_tokens": _optional_int(usage.get("completion_tokens")),
            "total_tokens": _optional_int(usage.get("total_tokens")),
            "duration_seconds": duration,
            "schema_enforcement": schema_enforcement,
            "http_diagnostics": http_diagnostics,
        }
        try:
            content = json.loads(raw)
        except json.JSONDecodeError as error:
            raise StructuredModelError(
                f"structured completion was not valid JSON: {error.msg}", raw, **metadata
            ) from error
        if not isinstance(content, dict):
            raise StructuredModelError("structured completion must be a JSON object", raw, **metadata)
        return ModelCompletion(
            content=content,
            raw_content=raw,
            **metadata,
        )

    @staticmethod
    def _request(method: str, url: str, *, body: Mapping[str, Any] | None, timeout: float) -> Any:
        encoded = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(
            url,
            data=encoded,
            method=method,
            headers={"Content-Type": "application/json"} if encoded is not None else {},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", "replace")
                diagnostics = _diagnostic_http_headers(response.headers)
        except HTTPError as error:
            detail = error.read().decode("utf-8", "replace").strip()
            raise ModelError(f"{method} {url} failed with HTTP {error.code}{': ' + detail if detail else ''}") from error
        except URLError as error:
            raise ModelError(f"could not reach model server at {url}: {error.reason}") from error
        except TimeoutError as error:
            raise ModelError(f"timed out contacting model server at {url}") from error
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as error:
            raise ModelError(f"model server returned non-JSON data from {url}") from error
        if diagnostics and isinstance(payload, dict):
            payload = dict(payload)
            payload["_hegelplayer_http"] = diagnostics
        return payload


class OMLXRuntime:
    """Manage one resident model without coupling lifecycle APIs to chat calls."""

    def __init__(self, base_url: str, timeout_seconds: float = 600.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.server_url = self.base_url.removesuffix("/v1")
        self.timeout_seconds = timeout_seconds
        self.loaded_model: str | None = None

    def preflight(self, model_id: str) -> dict[str, Any]:
        payload = OpenAICompatibleClient._request("GET", f"{self.base_url}/models", body=None, timeout=8.0)
        models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(models, list):
            raise ModelError("model server returned an invalid model list")
        match = next((item for item in models if isinstance(item, dict) and item.get("id") == model_id), None)
        if match is None:
            available = [str(item.get("id")) for item in models if isinstance(item, dict) and item.get("id")]
            raise ModelError(f"model {model_id!r} is unavailable; server exposes: {', '.join(available) or '<none>'}")
        admin = OpenAICompatibleClient._request("GET", f"{self.server_url}/admin/api/models", body=None, timeout=8.0)
        if not isinstance(admin, dict) or not isinstance(admin.get("models"), list):
            raise ModelError("oMLX admin model listing returned an invalid response")
        return dict(match)

    def load(self, model_id: str) -> None:
        if self.loaded_model is not None:
            raise ModelError(f"a model is already managed by this runtime: {self.loaded_model}")
        admin = OpenAICompatibleClient._request("GET", f"{self.server_url}/admin/api/models", body=None, timeout=8.0)
        for item in admin.get("models", []):
            if not isinstance(item, dict):
                continue
            other = item.get("id")
            if item.get("loaded") is True and isinstance(other, str) and other != model_id:
                self._operation(other, "unload", 120.0)
        self._operation(model_id, "load", self.timeout_seconds)
        self.loaded_model = model_id

    def unload(self) -> None:
        if self.loaded_model is None:
            return
        model_id, self.loaded_model = self.loaded_model, None
        self._operation(model_id, "unload", 120.0)

    def _operation(self, model_id: str, operation: str, timeout: float) -> None:
        url = f"{self.server_url}/admin/api/models/{quote(model_id, safe='')}/{operation}"
        OpenAICompatibleClient._request("POST", url, body=None, timeout=timeout)


class ModelRoleRunner:
    """Apply a versioned role prompt, validate output, and retain the complete call."""

    def __init__(self, client: Any, prompts: PromptRepository, store: RunStore) -> None:
        self.client = client
        self.prompts = prompts
        self.store = store

    def call(
        self,
        role: str,
        data: Mapping[str, Any],
        schema: Mapping[str, Any],
        generation: GenerationConfig,
        *,
        turn_id: int,
        decision_id: str | None = None,
        version: str = "v1",
    ) -> dict[str, Any]:
        prompt = self.prompts.load(role, version)
        last_error: Exception | None = None
        validation_feedback: Mapping[str, Any] | None = None
        effective_max_tokens = generation.max_tokens
        for attempt in range(1, generation.max_attempts + 1):
            completion: ModelCompletion | None = None
            effective_generation = replace(generation, max_tokens=effective_max_tokens)
            try:
                completion = self.client.complete_structured(
                    system_prompt=prompt.text,
                    data=data,
                    schema=schema,
                    generation=effective_generation,
                    validation_feedback=validation_feedback,
                )
                validate(completion.content, schema, context=data)
            except (ModelError, SchemaError, OSError, ValueError) as error:
                last_error = error
                failure_data = {
                    "role": role,
                    "attempt": attempt,
                    "max_attempts": generation.max_attempts,
                    "will_retry": attempt < generation.max_attempts,
                    "prompt_version": version,
                    "prompt_sha256": prompt.sha256,
                    "input": dict(data),
                    "configured_max_tokens": generation.max_tokens,
                    "effective_max_tokens": effective_max_tokens,
                    "error_type": type(error).__name__,
                    "error": str(error),
                }
                if validation_feedback is not None:
                    failure_data["validation_feedback"] = dict(validation_feedback)
                if completion is not None:
                    failure_data.update(_completion_metadata(completion))
                elif isinstance(error, StructuredModelError):
                    failure_data.update(_structured_error_metadata(error))
                next_feedback = _make_validation_feedback(error, completion)
                next_max_tokens = (
                    generation.max_tokens * 2
                    if _finish_reason(error, completion) == "length"
                    else generation.max_tokens
                )
                if attempt < generation.max_attempts and next_feedback is not None:
                    failure_data["next_validation_feedback"] = dict(next_feedback)
                if attempt < generation.max_attempts:
                    failure_data["next_attempt_max_tokens"] = next_max_tokens
                self.store.append_event(
                    "model_call_failed",
                    failure_data,
                    turn_id=turn_id,
                    decision_id=decision_id,
                )
                if attempt < generation.max_attempts:
                    validation_feedback = next_feedback
                    effective_max_tokens = next_max_tokens
                    continue
                raise
            self.store.append_event(
                "model_call_completed",
                {
                    "role": role,
                    "attempt": attempt,
                    "max_attempts": generation.max_attempts,
                    "prompt_version": version,
                    "prompt_sha256": prompt.sha256,
                    "input": dict(data),
                    "configured_max_tokens": generation.max_tokens,
                    "effective_max_tokens": effective_max_tokens,
                    "parsed_response": dict(completion.content),
                    **({"validation_feedback": dict(validation_feedback)} if validation_feedback is not None else {}),
                    **_completion_metadata(completion),
                },
                turn_id=turn_id,
                decision_id=decision_id,
            )
            return dict(completion.content)
        assert last_error is not None
        raise last_error


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _diagnostic_http_headers(headers: Any) -> dict[str, str]:
    """Retain a narrow, non-content-bearing header allowlist for diagnostics."""
    retained: dict[str, str] = {}
    exact = {
        "warning", "x-request-id", "request-id", "openai-request-id",
        "server-timing", "retry-after",
    }
    for raw_name, raw_value in headers.items():
        name = str(raw_name).casefold()
        if name in exact or name.startswith("x-ratelimit-") or name.startswith("x-omlx-"):
            retained[name] = str(raw_value)
    return retained


def _make_validation_feedback(
    error: Exception,
    completion: ModelCompletion | None,
) -> dict[str, Any] | None:
    if isinstance(error, SchemaError) and "forbidden input" in str(error):
        return {
            "error_type": type(error).__name__,
            "error": str(error),
            "required_correction": "Return a different input that is not listed in application_control.forbidden_inputs.",
        }
    if completion is not None:
        previous_response = completion.raw_content
    elif isinstance(error, StructuredModelError):
        previous_response = error.raw_content
    else:
        return None
    return {
        "error_type": type(error).__name__,
        "error": str(error),
        "previous_response": previous_response,
    }


def _finish_reason(error: Exception, completion: ModelCompletion | None) -> str | None:
    if completion is not None:
        return completion.finish_reason
    if isinstance(error, StructuredModelError):
        return error.finish_reason
    return None


def _completion_metadata(completion: ModelCompletion) -> dict[str, Any]:
    result = {
        "raw_response": completion.raw_content,
        "finish_reason": completion.finish_reason,
        "prompt_tokens": completion.prompt_tokens,
        "completion_tokens": completion.completion_tokens,
        "total_tokens": completion.total_tokens,
        "duration_seconds": completion.duration_seconds,
        "schema_enforcement": completion.schema_enforcement,
    }
    if completion.http_diagnostics:
        result["http_diagnostics"] = dict(completion.http_diagnostics)
    return result


def _structured_error_metadata(error: StructuredModelError) -> dict[str, Any]:
    result = {
        "raw_response": error.raw_content,
        "finish_reason": error.finish_reason,
        "prompt_tokens": error.prompt_tokens,
        "completion_tokens": error.completion_tokens,
        "total_tokens": error.total_tokens,
        "duration_seconds": error.duration_seconds,
        "schema_enforcement": error.schema_enforcement,
    }
    if error.http_diagnostics:
        result["http_diagnostics"] = dict(error.http_diagnostics)
    return result
