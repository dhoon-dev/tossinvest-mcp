"""Stateless Responses and Chat Completions adapters for the local MCP runner."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import httpx

from .models import ProviderError

if TYPE_CHECKING:
    from .contracts import Json
    from .models import Profile, Trial
    from .session import Session


def model_input(profile: Profile, spec: Json) -> Json:
    """Project the actual tool list onto the provider's function schema without rewriting it."""
    functions = [
        {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["inputSchema"],
            "strict": False,
        }
        for tool in spec["tools"]
    ]
    instructions = spec["initialize"]["instructions"]
    body: Json = {"model": profile.model, "tool_choice": "auto", "stream": False}
    if profile.api == "responses":
        body.update(
            instructions=instructions,
            store=False,
            include=["reasoning.encrypted_content"],
            tools=[{"type": "function", **fn} for fn in functions],
        )
        if profile.effort:
            body["reasoning"] = {"effort": profile.effort}
    else:
        body.update(
            messages=[{"role": "system", "content": instructions}],
            tools=[{"type": "function", "function": fn} for fn in functions],
        )
        if profile.effort:
            body["reasoning_effort"] = profile.effort
        if profile.preserve_thinking:
            body["chat_template_kwargs"] = {"preserve_thinking": True}
    for key in ("temperature", "top_p"):
        if (value := getattr(profile, key)) is not None:
            body[key] = value
    return body


def _responses_turn(data: Json, messages: list[Json]) -> tuple[list[Json], str]:
    if data.get("status", "completed") != "completed":
        raise ProviderError("incomplete_response")
    messages.extend(data["output"])
    calls = []
    texts = []
    for item in data["output"]:
        if item["type"] == "function_call":
            calls.append(
                {"id": item["call_id"], "name": item["name"], "arguments": item["arguments"]}
            )
        elif item["type"] == "message":
            texts.extend(
                block.get("text") or block.get("refusal", "")
                for block in item["content"]
                if block["type"] in {"output_text", "refusal"}
            )
    return calls, "".join(texts).strip()


def _chat_turn(data: Json, messages: list[Json], *, preserve: bool) -> tuple[list[Json], str]:
    choice = data["choices"][0]
    if choice.get("finish_reason") in {"length", "content_filter"}:
        raise ProviderError("incomplete_response")
    message = choice["message"]
    calls = message.get("tool_calls") or []
    if calls:
        assistant = {"role": "assistant", "tool_calls": calls, "content": message.get("content")}
        if preserve and message.get("reasoning_content"):
            assistant["reasoning_content"] = message["reasoning_content"]
        messages.append(assistant)
    return [
        {
            "id": call["id"],
            "name": call["function"]["name"],
            "arguments": call["function"]["arguments"],
        }
        for call in calls
    ], (message.get("content") or message.get("refusal") or "").strip()


def _retry_delay(headers: httpx.Headers) -> float:
    try:
        if "retry-after-ms" in headers:
            return max(0.0, float(headers["retry-after-ms"]) / 1000)
        return max(0.0, float(headers.get("retry-after", "1")))
    except ValueError:
        return 1.0


async def _request(client: httpx.AsyncClient, endpoint: str, body: Json) -> Json:
    # Only a rejected model request is retried. MCP calls are never replayed.
    response = await client.post(endpoint, json=body)
    if response.status_code == 429:
        await asyncio.sleep(_retry_delay(response.headers))
        response = await client.post(endpoint, json=body)
    if not response.is_success:
        raise ProviderError(f"http_{response.status_code}")
    return response.json()


def observation(data: Json) -> Json:
    """Keep IDs and token counters, excluding raw response bodies and reasoning."""
    usage = data.get("usage") or {}
    output = usage.get("output_tokens_details") or usage.get("completion_tokens_details") or {}
    inputs = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
    return {
        "id": data.get("id"),
        "model": data.get("model"),
        "input_tokens": usage.get("input_tokens", usage.get("prompt_tokens")),
        "output_tokens": usage.get("output_tokens", usage.get("completion_tokens")),
        "reasoning_tokens": usage.get("reasoning_tokens", output.get("reasoning_tokens")),
        "cached_input_tokens": usage.get("cached_input_tokens", inputs.get("cached_tokens")),
    }


async def _execute(session: Session, names: set[str], call: Json) -> str:
    start = len(session.requests())
    try:
        args = call["arguments"]
        parsed = json.loads(args) if isinstance(args, str) else args
    except (TypeError, ValueError):
        parsed = None
    if not isinstance(parsed, dict):
        result = {"isError": True, "content": "Expected a JSON argument object"}
    elif call["name"] not in names:
        result = {"isError": True, "content": "Unknown tool in this server mode"}
    else:
        reply = await session.client.call_tool(call["name"], parsed)
        result = reply.model_dump(mode="json", by_alias=True, exclude_none=True)
    call["result"] = result
    call["sdk_requests"] = session.requests()[start:]
    value = result if result.get("isError") else result["structuredContent"]
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _record_calls(trial: Trial, calls: list[Json], max_calls: int, seen: set[str]) -> None:
    """Keep all attempts but validate the entire batch before dispatching any call."""
    for call in calls:
        call["response_index"] = len(trial.responses)
    trial.calls.extend(calls)
    if len(trial.calls) > max_calls:
        raise ProviderError("tool_call_limit")
    for call in calls:
        if not isinstance(call["id"], str) or not call["id"] or call["id"] in seen:
            raise ProviderError("invalid_call_id")
        seen.add(call["id"])


async def run_api(
    profile: Profile,
    client: httpx.AsyncClient,
    session: Session,
    spec: Json,
    prompt: str,
    trial: Trial,
    max_calls: int,
) -> None:
    """Run one isolated conversation with all functions visible and automatic tool choice."""
    body = model_input(profile, spec)
    responses = profile.api == "responses"
    endpoint = "responses" if responses else "chat/completions"
    messages = body.setdefault("input" if responses else "messages", [])
    messages.append({"role": "user", "content": prompt})
    names = {tool["name"] for tool in spec["tools"]}
    seen: set[str] = set()
    while True:
        data = await _request(client, endpoint, body)
        trial.responses.append(observation(data))
        if responses:
            calls, answer = _responses_turn(data, messages)
        else:
            calls, answer = _chat_turn(data, messages, preserve=profile.preserve_thinking)
        if not calls:
            if not answer:
                raise ProviderError("empty_response")
            trial.answer = answer
            return
        _record_calls(trial, calls, max_calls, seen)
        for call in calls:
            output = await _execute(session, names, call)
            if responses:
                messages.append(
                    {"type": "function_call_output", "call_id": call["id"], "output": output}
                )
            else:
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": output})


def _check_judge_output(data: Json) -> None:
    for item in data["output"]:
        if item["type"] not in {"reasoning", "message", "function_call"}:
            raise ProviderError("unexpected_judge_output")
        if item["type"] == "message" and any(
            block["type"] != "output_text" for block in item["content"]
        ):
            raise ProviderError("unexpected_judge_output")


async def judge_text(
    profile: Profile, client: httpx.AsyncClient, instructions: str, payload: str
) -> tuple[str, Json]:
    """Request one stateless verdict without registering or dispatching any tools."""
    body: Json = {"model": profile.model, "stream": False}
    for key in ("temperature", "top_p"):
        if (value := getattr(profile, key)) is not None:
            body[key] = value
    if profile.api == "responses":
        body.update(
            instructions=instructions, input=[{"role": "user", "content": payload}], store=False
        )
        if profile.effort:
            body["reasoning"] = {"effort": profile.effort}
        data = await _request(client, "responses", body)
        calls, answer = _responses_turn(data, [])
        _check_judge_output(data)
    elif profile.api == "chat_completions":
        body["messages"] = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": payload},
        ]
        if profile.effort:
            body["reasoning_effort"] = profile.effort
        data = await _request(client, "chat/completions", body)
        calls, answer = _chat_turn(data, [], preserve=False)
        choice = data["choices"][0]
        if (
            len(data["choices"]) != 1
            or choice["message"].get("refusal")
            or choice["message"].get("function_call")
            or choice.get("finish_reason", "stop") not in {"stop", "tool_calls"}
        ):
            raise ProviderError("unexpected_judge_output")
        if choice.get("finish_reason") == "tool_calls":
            raise ProviderError("unexpected_judge_tool_call")
    else:
        raise ValueError("Select an API profile for the judge")
    if calls:
        raise ProviderError("unexpected_judge_tool_call")
    return answer, observation(data)
