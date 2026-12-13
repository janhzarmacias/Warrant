"""Modelo de lenguaje por una API compatible con OpenAI (Foundry, Azure OpenAI u otra).

Un modelo aquí solo propone: cada salida se valida y, si falla, se usa la regla determinista.
La clave sale del entorno o de `.env`; nunca se registra.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import httpx
from opentelemetry import trace

log = logging.getLogger(__name__)


class ModelError(Exception):
    """El modelo no respondió o no respondió con la forma pedida."""

    detail = ""  # explicación del servicio, si la dio; no se registra en logs


@dataclass
class Meter:
    calls: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = field(default_factory=Decimal)


_meter: contextvars.ContextVar[Meter | None] = contextvars.ContextVar("model_meter", default=None)


@contextmanager
def metered():
    """Acumula el consumo de modelo hecho dentro del bloque (también desde hilos que copien el contexto)."""
    meter = Meter()
    reset = _meter.set(meter)
    try:
        yield meter
    finally:
        _meter.reset(reset)


def _explanation(response) -> str:
    try:
        body = response.json()
        return str((body.get("error") or body).get("message", ""))[:400]
    except (AttributeError, ValueError):
        return ""


def load_env(path: Path) -> None:
    """Lee `.env` sin pisar lo que ya está en el entorno."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#") and value:
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class ChatModel:
    def __init__(self, base_url: str, api_key: str, name: str, price_input: str = "0", price_output: str = "0",
                 timeout: float = 10, client: httpx.Client | None = None,
                 token: Callable[[], str] | None = None, api: str = "chat") -> None:
        self.api = api  # "chat" (chat/completions) o "responses"
        self.name = name
        self.prices = (Decimal(price_input or "0"), Decimal(price_output or "0"))
        self._headers = {"api-key": api_key, "Authorization": f"Bearer {api_key}"} if api_key else {}
        self._token = token  # inicio de sesión de Entra ID en lugar de clave
        self.client = client or httpx.Client(base_url=base_url.rstrip("/") + "/", timeout=timeout)

    @classmethod
    def from_env(cls) -> ChatModel | None:
        env = os.environ
        if not env.get("MODEL_NAME"):
            return None
        return cls(env["MODEL_BASE_URL"], env.get("MODEL_API_KEY", ""), env["MODEL_NAME"],
                   env.get("MODEL_PRICE_INPUT", "0"), env.get("MODEL_PRICE_OUTPUT", "0"))

    def _request(self, system: str, user: str, schema: dict) -> tuple[str, dict]:
        """Ruta y cuerpo según la API: algunos modelos o recursos solo ofrecen una de las dos."""
        shape = {"type": "object", "additionalProperties": False, "required": list(schema), "properties": schema}
        if self.api == "responses":
            return "responses", {
                "model": self.name, "instructions": system, "input": user,
                "text": {"format": {"type": "json_schema", "name": "respuesta", "strict": True, "schema": shape}}}
        return "chat/completions", {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "respuesta", "strict": True, "schema": shape}}}

    def _text(self, data: dict) -> str:
        if self.api == "responses":
            return next(part["text"] for item in data["output"] if item.get("type") == "message"
                        for part in item["content"] if part.get("type") == "output_text")
        return data["choices"][0]["message"]["content"]

    def json(self, system: str, user: str, schema: dict) -> dict:
        path, body = self._request(system, user, schema)
        meter = _meter.get() or Meter()
        meter.calls += 1
        try:
            headers = {"Authorization": f"Bearer {self._token()}"} if self._token else self._headers
            response = self.client.post(path, json=body, headers=headers)
            response.raise_for_status()
            data = response.json()
            self._count(meter, data.get("usage") or {})
            answer = json.loads(self._text(data))
            if not isinstance(answer, dict):
                raise TypeError("no es un objeto")
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, StopIteration) as exc:
            meter.failures += 1
            status = getattr(getattr(exc, "response", None), "status_code", "")
            log.warning("modelo no disponible (%s %s); se usan las reglas", type(exc).__name__, status)
            error = ModelError(f"{type(exc).__name__} {status}".strip())
            error.detail = _explanation(getattr(exc, "response", None))
            raise error from exc
        return answer

    def _count(self, meter: Meter, usage: dict) -> None:
        tokens_in = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)))
        tokens_out = int(usage.get("completion_tokens", usage.get("output_tokens", 0)))
        cost = (tokens_in * self.prices[0] + tokens_out * self.prices[1]) / Decimal(1_000_000)
        meter.input_tokens += tokens_in
        meter.output_tokens += tokens_out
        meter.cost_usd += cost
        span = trace.get_current_span()
        span.set_attributes({"warrant.model": self.name, "warrant.input_tokens": tokens_in,
                             "warrant.output_tokens": tokens_out, "warrant.cost_usd": float(cost)})
