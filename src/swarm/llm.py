"""Claude access: one shared client, a concurrency limit, cost accounting.

Every model call in the swarm goes through `LLM.call`. It streams (long outputs and tool inputs
can be large), registers the client-side refusal-fallback middleware, charges the budget, and
reports usage to the run store.

Provider: Google Vertex AI when `ANTHROPIC_VERTEX_PROJECT_ID` is set (credentials from gcloud
application-default login; region from `CLOUD_ML_REGION`, default "global"); otherwise the Claude
API, with credentials resolved by the SDK (`ANTHROPIC_API_KEY`, or an `ant auth login` profile).
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable

import anthropic
from anthropic import (AsyncAnthropic, AsyncAnthropicVertex, BetaFallbackState,
                       BetaRefusalFallbackMiddleware)

# USD per million tokens (input, output), Anthropic first-party list prices. Vertex bills
# separately at similar rates; these are an estimate used for budgets and comparisons.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-4-8": (5.0, 25.0),
}
# Haiku 5.5's list price applies to prompts up to 100K tokens; longer prompts cost this instead.
LONG_PROMPT_PRICES: dict[str, tuple[int, tuple[float, float]]] = {
    "claude-haiku-5-5": (100_000, (0.50, 2.50)),
}
CACHE_WRITE = 1.25
CACHE_READ = 0.10
FALLBACK_MODEL = "claude-opus-4-8"


def price_of(model: str, prompt_tokens: int = 0) -> tuple[float, float]:
    for key, (limit, value) in LONG_PROMPT_PRICES.items():
        if model.startswith(key) and prompt_tokens > limit:
            return value
    for key, value in PRICES.items():
        if model.startswith(key):
            return value
    return PRICES["claude-opus-5-5"]


def usage_cost(model: str, usage: Any) -> tuple[float, dict[str, int]]:
    u = {
        "input": getattr(usage, "input_tokens", 0) or 0,
        "output": getattr(usage, "output_tokens", 0) or 0,
        "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
    }
    pin, pout = price_of(model, u["input"] + u["cache_write"] + u["cache_read"])
    cost = (
        u["input"] * pin
        + u["cache_write"] * pin * CACHE_WRITE
        + u["cache_read"] * pin * CACHE_READ
        + u["output"] * pout
    ) / 1e6
    return cost, u


@dataclass
class CallRecord:
    model: str
    cost: float
    usage: dict[str, int]
    stop_reason: str
    tag: dict[str, Any] = field(default_factory=dict)


class LLM:
    """Shared model access for all agents in a run."""

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "medium",
        concurrency: int = 8,
        project_id: str | None = None,
        region: str | None = None,
        on_call: Callable[[CallRecord], None] | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.sem = asyncio.Semaphore(concurrency)
        self.on_call = on_call
        self.mid_stream_retries = 0
        common = dict(
            max_retries=8,
            timeout=anthropic.Timeout(900.0, connect=20.0),
            middleware=[BetaRefusalFallbackMiddleware([{"model": FALLBACK_MODEL}])],
        )
        project_id = project_id or os.environ.get("ANTHROPIC_VERTEX_PROJECT_ID")
        if project_id:
            self.client = AsyncAnthropicVertex(
                project_id=project_id,
                region=region or os.environ.get("CLOUD_ML_REGION", "global"),
                **common,
            )
        else:
            self.client = AsyncAnthropic(**common)

    async def call(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: dict[str, Any] | None = None,
        model: str | None = None,
        effort: str | None = None,
        max_tokens: int = 32000,
        fallback_state: BetaFallbackState | None = None,
        tag: dict[str, Any] | None = None,
    ) -> Any:
        """One model request. Returns the final (beta) Message."""
        output_config: dict[str, Any] = {"effort": effort or self.effort}
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        kwargs: dict[str, Any] = dict(
            model=model or self.model,
            thinking={"type": "adaptive"},
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            output_config=output_config,
            cache_control={"type": "ephemeral"},
        )
        if tools:
            kwargs["tools"] = tools
        state = fallback_state or BetaFallbackState()
        message = None
        for attempt in range(5):
            try:
                async with self.sem:
                    with state:
                        async with self.client.beta.messages.stream(**kwargs) as stream:
                            message = await stream.get_final_message()
                break
            except (anthropic.APIConnectionError, anthropic.InternalServerError):
                # The SDK retries failed requests, but not a stream that drops midway. The history
                # is append-only, so re-sending the identical request is safe. The aborted
                # attempt's tokens are not reported back, so they are not charged.
                self.mid_stream_retries += 1
                if attempt == 4:
                    raise
                await asyncio.sleep(min(60.0, 5.0 * 2**attempt))
        served_by = getattr(message, "model", None) or kwargs["model"]
        cost, usage = usage_cost(served_by, message.usage)
        record = CallRecord(served_by, cost, usage, str(message.stop_reason), dict(tag or {}))
        if self.on_call:
            self.on_call(record)
        return message


def final_text(message: Any) -> str:
    texts = [b.text for b in message.content if getattr(b, "type", "") == "text"]
    return texts[-1] if texts else ""


def parse_json(message: Any) -> dict[str, Any] | None:
    """The JSON object a structured-output response carries, or None."""
    if str(message.stop_reason) not in ("end_turn", "stop_sequence"):
        return None
    text = final_text(message).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None
