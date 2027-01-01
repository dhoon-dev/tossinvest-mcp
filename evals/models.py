"""Typed model profiles and common execution records for evaluation runs."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

if TYPE_CHECKING:
    from .contracts import Json

PROFILES = Path(__file__).with_name("models.toml")
OPENAI = "https://api.openai.com/v1"
EXAONE = "https://api.exaone.ai/v1"


class Profile(BaseModel):
    """Only explicit model settings may cross the provider boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    api: Literal["codex_cli", "responses", "chat_completions"]
    model: str | None = Field(default=None, min_length=1)
    base_url: str | None = None
    key_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*_API_KEY$")
    effort: str | None = None
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    top_p: float | None = Field(default=None, gt=0, le=1)
    preserve_thinking: bool = False
    approve_mock_orders: bool = False

    @model_validator(mode="after")
    def check_endpoint(self) -> Self:
        """Keep official credentials on their own origins and reject incompatible options."""
        if self.api == "codex_cli":
            if (
                self.base_url
                or self.key_env
                or self.temperature is not None
                or self.top_p
                or self.preserve_thinking
            ):
                raise ValueError("Codex uses local CLI authentication and model settings")
            return self
        if not self.model or not self.base_url:
            raise ValueError("API profiles need model and base_url")
        if self.base_url.rstrip("/").endswith(("/responses", "/chat/completions")):
            raise ValueError("Set the API base URL without the operation path")
        endpoint = urlsplit(self.base_url)
        local = endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not endpoint.hostname
            or endpoint.username is not None
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("Expected a base URL without credentials, query or fragment")
        if endpoint.scheme != "https" and not (local and endpoint.scheme == "http"):
            raise ValueError("Use HTTPS except for loopback servers")
        if self.key_env and self.key_env.startswith("TOSSINVEST"):
            raise ValueError("Brokerage credentials cannot be used as model keys")
        for key, url in (("OPENAI_API_KEY", OPENAI), ("EXAONE_API_KEY", EXAONE)):
            if (self.key_env == key) != (self.base_url.rstrip("/") == url):
                raise ValueError(f"{key} must be paired with {url}")
        self._check_options()
        return self

    def _check_options(self) -> None:
        url = (self.base_url or "").rstrip("/")
        if self.approve_mock_orders:
            raise ValueError("Only the Codex mock server supports host approval settings")
        if url == EXAONE and (
            self.api != "chat_completions"
            or self.model != "k-exaone"
            or self.effort not in {None, "low", "high", "max"}
        ):
            raise ValueError("K-EXAONE uses Chat Completions with low, high or max effort")
        if self.preserve_thinking and self.api != "chat_completions":
            raise ValueError("preserve_thinking requires Chat Completions")
        if url == OPENAI and self.api == "chat_completions":
            if self.model == "gpt-6-luna" and self.effort != "none":
                raise ValueError("Luna requires none effort for Chat Completions tools")
            if self.model in {"gpt-6.2-sol", "gpt-6.3-astra"}:
                raise ValueError("Use Responses for this model's tool calls")

    def credential(self) -> str | None:
        """Resolve only the selected environment variable. Never serialize this value."""
        if not self.key_env:
            return None
        value = os.environ.get(self.key_env)
        if not value or not value.strip():
            raise ValueError(f"Missing environment variable {self.key_env}")
        return value


def _table(config: Json, name: str) -> Json:
    table = config.get(name, {})
    if not isinstance(table, dict):
        raise ValueError("Expected a TOML table for model or provider settings")
    return table


def _settings(path: Path | None, name: str) -> Json:
    base = tomllib.loads((path or PROFILES).read_text(encoding="utf-8"))
    override = PROFILES.with_suffix(".override.toml")
    local = {}
    if path is None and override.exists():
        local = tomllib.loads(override.read_text(encoding="utf-8"))

    model = _table(base, name) | _table(local, name)
    if name == "providers" or not model:
        raise ValueError("Unknown model profile")
    provider = model.pop("provider", None)
    if provider is None:
        return model
    if not isinstance(provider, str) or not provider:
        raise ValueError("Expected a provider name")
    defaults = _table(_table(base, "providers"), provider)
    overrides = _table(_table(local, "providers"), provider)
    if not defaults and not overrides:
        raise ValueError("Unknown model provider")
    data = defaults | overrides | model
    if not data.get("base_url") and path is None:
        raise ValueError(f"Set [providers.{provider}].base_url in models.override.toml")
    return data


def load_profile(path: Path | None, name: str, *, effort: str | None = None) -> Profile:
    """Layer local settings over the defaults unless a standalone TOML was selected."""
    data = _settings(path, name)
    if effort is not None:
        data["effort"] = effort
    try:
        return Profile.model_validate(data)
    except ValidationError as exc:
        raise ValueError(exc.errors()[0]["msg"]) from None


@dataclass
class Trial:
    """Public observations for one prompt, excluding provider internals."""

    calls: list[Json] = field(default_factory=list)
    responses: list[Json] = field(default_factory=list)
    sdk_requests: list[Json] = field(default_factory=list)
    answer: str = ""
    error: str | None = None


class ProviderError(Exception):
    """A safe failure code suitable for an evaluation record."""
