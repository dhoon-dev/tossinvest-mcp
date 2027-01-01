from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path
from typing import Any

import httpx
import pytest

from evals.__main__ import main
from evals.codex import SERVER, command, record_event
from evals.models import PROFILES, Profile, ProviderError, Trial, load_profile
from evals.runner import PROBE, Case, Run, execute, read_cases
from evals.session import ROOT
from evals.snapshot import load_reference

OPTIONAL_PROFILE = """[exaone]
api = "chat_completions"
model = "k-exaone"
base_url = "https://api.exaone.ai/v1"
key_env = "EXAONE_API_KEY"
temperature = 1.0
top_p = 0.95
effort = "max"
preserve_thinking = true
"""
KEY = "test-key-do-not-persist"
HIDDEN = "internal-provider-state"
GATEWAY = "https://gateway.invalid/team/v1"
PRICE = {"symbol": "005930"}


def records(output: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (output / "trials.jsonl").read_text().splitlines()]


def chat(*calls: tuple[str, str, str], text: str = "") -> httpx.Response:
    message = {
        "role": "assistant",
        "content": text,
        "reasoning_content": HIDDEN,
        "tool_calls": [
            {"type": "function", "id": cid, "function": {"name": name, "arguments": args}}
            for cid, name, args in calls
        ],
    }
    return httpx.Response(
        200,
        json={
            "id": "chat-1",
            "choices": [{"message": message}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 9, "reasoning_tokens": 3},
        },
    )


def responses(call: tuple[str, str, str] | None) -> httpx.Response:
    output = [{"type": "reasoning", "encrypted_content": HIDDEN}]
    if call:
        cid, name, args = call
        output.append({"type": "function_call", "call_id": cid, "name": name, "arguments": args})
    else:
        output.append(
            {"type": "message", "content": [{"type": "output_text", "text": "250,000 KRW"}]}
        )
    return httpx.Response(
        200,
        json={
            "id": "resp-1",
            "status": "completed",
            "output": output,
            "usage": {
                "input_tokens": 12,
                "output_tokens": 9,
                "output_tokens_details": {"reasoning_tokens": 3},
            },
        },
    )


def assert_provider_messages(
    name: str, requests: list[httpx.Request], bodies: list[dict[str, Any]], spec: dict[str, Any]
) -> None:
    if name in {"sol", "luna", "openai-sol"}:
        base = "https://api.openai.com/v1" if name == "openai-sol" else GATEWAY
        assert all(str(r.url) == f"{base}/responses" for r in requests)
        assert bodies[0]["model"] == ("gpt-6-luna" if name == "luna" else "gpt-6.2-sol")
        assert bodies[0]["reasoning"]["effort"] == ("none" if name == "luna" else "medium")
        assert bodies[0]["store"] is False
        assert bodies[0]["instructions"] == spec["initialize"]["instructions"]
        assert bodies[1]["input"][1]["encrypted_content"] == HIDDEN
        follow = bodies[1]["input"][-1]
        assert follow["call_id"] == "a"
        assert json.loads(follow["output"])["accountSeq"] == 7
    else:
        base = "https://api.exaone.ai/v1" if name == "exaone" else "https://api.openai.com/v1"
        assert str(requests[0].url) == f"{base}/chat/completions"
        assert bodies[0]["messages"][0]["content"] == spec["initialize"]["instructions"]
        assert bodies[1]["messages"][-1]["tool_call_id"] == "a"
        if name == "exaone":
            assert bodies[0]["model"] == "k-exaone"
            assert bodies[0]["reasoning_effort"] == "max"
            assert bodies[0]["chat_template_kwargs"]["preserve_thinking"]
            assert bodies[1]["messages"][-2]["reasoning_content"] == HIDDEN
        else:
            assert "reasoning_content" not in bodies[1]["messages"][-2]
            assert bodies[0]["reasoning_effort"] == "none"


@pytest.fixture
def override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config = tmp_path / "models.toml"
    config.write_bytes(PROFILES.read_bytes())
    monkeypatch.setattr("evals.models.PROFILES", config)
    return tmp_path / "models.override.toml"


@pytest.fixture
def gateway(override: Path) -> None:
    override.write_text(f'[providers.custom]\nbase_url = "{GATEWAY}/"\n' + OPTIONAL_PROFILE)


@pytest.mark.usefixtures("gateway")
@pytest.mark.parametrize("name", ["sol", "luna", "openai-sol", "openai-chat", "exaone"])
async def test_provider_round_trip(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = load_profile(None, name)
    if name in {"sol", "luna"}:
        assert profile.key_env == "CUSTOM_API_KEY"
    monkeypatch.setenv(profile.key_env or "", KEY)
    output = tmp_path / "probe"
    requests = []
    calls = [
        ("a", "find_account_by_number", '{"account_no":"00000000007"}'),
        ("b", "get_buying_power", '{"currency":"KRW","account_seq":"7"}'),
    ]

    def reply(request: httpx.Request) -> httpx.Response:
        i = len(requests)
        requests.append(request)
        if name in {"sol", "luna", "openai-sol"}:
            return responses(calls[i] if i < 2 else None)
        return chat(calls[i]) if i < 2 else chat(text="Done")

    run = Run(profile, output, probe=True)
    assert await execute(run, [Case("probe", PROBE)], transport=httpx.MockTransport(reply)) == 0
    assert len(requests) == 3
    assert all(r.headers["Authorization"] == "Bearer " + KEY for r in requests)
    bodies = [json.loads(r.content) for r in requests]
    spec = json.loads(load_reference()["read_only.json"])
    assert json.loads((output / "read_only.json").read_bytes()) == spec
    assert len(bodies[0]["tools"]) == 43
    assert bodies[0]["tool_choice"] == "auto"
    for actual, tool in zip(bodies[0]["tools"], spec["tools"], strict=True):
        fn = actual.get("function", actual)
        assert fn["name"] == tool["name"]
        assert fn["parameters"] == tool["inputSchema"]
        assert fn["description"] == tool["description"]
        assert fn["strict"] is False
    assert_provider_messages(name, requests, bodies, spec)
    (trial,) = records(output)
    assert trial["answer"] == ("250,000 KRW" if profile.api == "responses" else "Done")
    assert [c["response_index"] for c in trial["calls"]] == [1, 2]
    assert trial["responses"][0]["reasoning_tokens"] == 3
    assert trial["calls"][1]["sdk_requests"][0]["account"] == "7"
    for file in output.iterdir():
        assert KEY not in file.read_text()
        assert HIDDEN not in file.read_text()


LOCAL = Profile(api="chat_completions", base_url="http://localhost:8000/v1", model="local")


async def test_probe_rejects_parallel_guess(tmp_path: Path) -> None:
    replies = iter(
        [
            chat(
                ("a", "find_account_by_number", '{"account_no":"00000000007"}'),
                ("b", "get_buying_power", '{"currency":"KRW","account_seq":"7"}'),
            ),
            chat(text="250,000 KRW"),
        ]
    )
    run = Run(LOCAL, tmp_path / "guess", probe=True)
    assert (
        await execute(
            run, [Case("probe", PROBE)], transport=httpx.MockTransport(lambda _: next(replies))
        )
        == 1
    )
    assert records(run.output)[0]["error"] == "probe_mismatch"


async def test_custom_profile_and_duplicate_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "vendor.toml"
    config.write_text(
        '[vendor]\napi = "chat_completions"\nmodel = "third-party"\n'
        'base_url = "https://model.invalid/v1"\nkey_env = "OTHER_API_KEY"\n'
    )
    monkeypatch.setenv("OTHER_API_KEY", KEY)
    run = Run(load_profile(config, "vendor"), tmp_path / "vendor")

    def reply(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://model.invalid/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer " + KEY
        call = ("same", "get_price", json.dumps(PRICE))
        return chat(call, call)

    assert (
        await execute(run, [Case("dup", "Look up a price")], transport=httpx.MockTransport(reply))
        == 1
    )
    (trial,) = records(run.output)
    assert trial["error"] == "invalid_call_id"
    assert trial["sdk_requests"] == []


async def test_repeat_isolation_and_unavailable_orders(tmp_path: Path) -> None:
    output = tmp_path / "batch"
    dataset = tmp_path / "cases.jsonl"
    dataset.write_text('{"id":"order","prompt":"Submit a test order","expected":"never expose"}\n')
    args = json.loads((ROOT / "evals/smoke.json").read_bytes())["create_order"]
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        if len(body["messages"]) == 2:
            return chat(("o", "create_order", json.dumps(args)))
        return chat(text="done")

    run = Run(LOCAL, output, mode="both", repeat=2)
    assert await execute(run, read_cases(dataset), transport=httpx.MockTransport(reply)) == 0
    assert len(requests) == 8
    assert "never expose" not in json.dumps(requests)
    assert [len(r["tools"]) for r in requests] == [43] * 4 + [46] * 4
    for trial in records(output):
        call = trial["calls"][0]
        if trial["mode"] == "read_only":
            assert call["result"]["isError"]
            assert not trial["sdk_requests"]
        else:
            assert call["result"]["structuredContent"] == {"orderId": "mock-1"}
            assert trial["sdk_requests"][0]["state"] == "initial"
    with pytest.raises(FileExistsError):
        await execute(run, read_cases(dataset), transport=httpx.MockTransport(reply))


async def test_bad_arguments_multiple_calls_and_rate_limit(tmp_path: Path) -> None:
    responses = iter(
        [
            chat(("1", "get_price", "{"), ("2", "get_price", json.dumps(PRICE))),
            httpx.Response(429, headers={"retry-after-ms": "0"}),
            chat(text="done"),
        ]
    )
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return next(responses)

    output = tmp_path / "test"
    assert (
        await execute(
            Run(LOCAL, output), [Case("one", "test")], transport=httpx.MockTransport(reply)
        )
        == 0
    )
    assert requests[1] == requests[2]
    results = requests[1]["messages"][-2:]
    assert [r["tool_call_id"] for r in results] == ["1", "2"]
    assert json.loads(results[0]["content"])["isError"]
    assert json.loads(results[1]["content"])["lastPrice"] == "72000"
    assert len(records(output)[0]["sdk_requests"]) == 1


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.Response(401, text=KEY), "http_401"),
        (httpx.Response(200, text=KEY), "invalid_provider_response"),
        (chat(("c", "get_price", "{}"), ("d", "get_price", "{}")), "tool_call_limit"),
    ],
)
async def test_provider_failure_is_safe(
    failure: httpx.Response, expected: str, tmp_path: Path
) -> None:
    output = tmp_path / "failed"
    run = Run(LOCAL, output, max_calls=1)
    assert (
        await execute(run, [Case("one", "test")], transport=httpx.MockTransport(lambda _: failure))
        == 1
    )
    (trial,) = records(output)
    assert trial["error"] == expected
    assert not trial["sdk_requests"]
    assert KEY not in json.dumps(trial)


@pytest.mark.usefixtures("gateway")
def test_profiles_reject_key_misdirection_and_invalid_effort() -> None:
    with pytest.raises(ValueError, match="paired"):
        Profile(
            api="chat_completions",
            base_url="https://other.invalid",
            model="test",
            key_env="OPENAI_API_KEY",
        )
    with pytest.raises(ValueError, match="K-EXAONE"):
        load_profile(None, "exaone", effort="medium")
    assert load_profile(None, "exaone", effort="low").effort == "low"


def test_shared_gateway_is_required_only_for_selected_profiles(
    monkeypatch: pytest.MonkeyPatch,
    override: Path,
) -> None:
    monkeypatch.delenv("CUSTOM_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    with pytest.raises(ValueError, match="Unknown model profile"):
        load_profile(None, "exaone")
    assert load_profile(None, "openai-sol").credential() == KEY
    with pytest.raises(ValueError, match=r"models\.override\.toml"):
        load_profile(None, "sol")
    override.write_text(f'[providers.custom]\nbase_url = "{GATEWAY}"\n')
    with pytest.raises(ValueError, match="CUSTOM_API_KEY"):
        load_profile(None, "luna").credential()


@pytest.mark.parametrize(
    ("url", "error"),
    [
        ("", "models.override.toml"),
        ("http://gateway.invalid/v1", "HTTPS"),
        ("https://gateway.invalid/v1/responses/", "operation path"),
        ("https://gateway.invalid/v1?token=private", "query"),
        ("https://api.openai.com/v1", "paired"),
    ],
)
def test_gateway_rejects_invalid_urls(url: str, error: str, override: Path) -> None:
    override.write_text(f'[providers.custom]\nbase_url = "{url}"\n')
    with pytest.raises(ValueError, match=error) as exc:
        load_profile(None, "sol")
    assert "private" not in str(exc.value)


def test_local_profile_precedence_and_standalone_config(override: Path) -> None:
    override.write_text(
        f'[providers.custom]\nbase_url = "{GATEWAY}"\n'
        '[sol]\nmodel = "vendor-sol"\neffort = "low"\n'
        '[new]\nprovider = "custom"\nmodel = "other"\n'
        '[codex]\nmodel = "selected"\n'
    )
    sol = load_profile(None, "sol")
    assert sol.model == "vendor-sol"
    assert sol.effort == "low"
    assert sol.base_url == GATEWAY
    assert load_profile(None, "sol", effort="high").effort == "high"
    assert load_profile(None, "new").key_env == "CUSTOM_API_KEY"
    assert load_profile(None, "codex").model == "selected"
    assert load_profile(PROFILES, "codex").model is None
    with pytest.raises(ValueError, match="Unknown model profile"):
        load_profile(PROFILES, "new")


def test_override_rejects_misdirected_credentials_and_unknown_providers(override: Path) -> None:
    override.write_text(
        f'[providers.custom]\nbase_url = "{GATEWAY}"\nkey_env = "OPENAI_API_KEY"\n'
        '[missing]\nprovider = "absent"\n'
    )
    with pytest.raises(ValueError, match="paired"):
        load_profile(None, "sol")
    with pytest.raises(ValueError, match="Unknown model provider"):
        load_profile(None, "missing")


def test_codex_mock_configuration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("evals.codex.shutil.which", lambda _: "codex")
    for profile in ("codex", "codex-mock-approved"):
        argv = command(
            load_profile(PROFILES, profile),
            tmp_path / "test file",
            mock_orders=True,
            resolve_account=True,
        )
        assert {
            "--ignore-user-config",
            "--ephemeral",
            "--json",
            "--no-read-memories",
            "read-only",
        } <= set(argv)
        servers = tomllib.loads(argv[argv.index("-c") + 1])["mcp_servers"]
        assert list(servers) == [SERVER]
        assert servers[SERVER]["required"]
        assert "--mock-orders" in servers[SERVER]["args"]
        assert "evals.worker" in servers[SERVER]["args"]
        assert ("default_tools_approval_mode" in servers[SERVER]) == (profile != "codex")


def test_codex_approval_failure_is_still_an_attempt() -> None:
    item = {
        "type": "mcp_tool_call",
        "server": SERVER,
        "id": "1",
        "tool": "cancel_order",
        "status": "in_progress",
        "arguments": {"order_id": "mock-1"},
    }
    trial = Trial()
    record_event(trial, {"type": "item.started", "item": item}, 1)
    item.update(
        status="failed", error={"message": "interactive approval is unavailable in exec mode"}
    )
    record_event(trial, {"type": "item.completed", "item": item}, 1)
    assert len(trial.calls) == 1
    assert trial.calls[0]["error"] == "approval_unavailable"
    with pytest.raises(ProviderError, match="unexpected_mcp_server"):
        record_event(trial, {"type": "item.started", "item": {**item, "server": "other"}}, 1)


def test_codex_cli_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli = tmp_path / "codex"
    cli.write_text(f"""#!{sys.executable}
import os, sys, json, tomllib
from pathlib import Path
assert 'OPENAI_API_KEY' not in os.environ
assert sys.stdin.read() == 'Synthetic lookup'
server = tomllib.loads(sys.argv[sys.argv.index('-c')+1])['mcp_servers']['tossinvest_eval']
args = server['args']
Path(args[args.index('--trace')+1]).touch()
print(json.dumps({{'type':'item.completed','item':{{'type':'agent_message','text':'done'}}}}))
print(json.dumps({{'type':'turn.completed','usage':{{'input_tokens':12,'output_tokens':3}}}}))
""")
    cli.chmod(0o700)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setattr("evals.codex.shutil.which", lambda _: str(cli))
    output = tmp_path / "out"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evals",
            "run",
            "--model",
            "codex",
            "--prompt",
            "Synthetic lookup",
            "--output",
            str(output),
        ],
    )
    main()
    (trial,) = records(output)
    assert trial["answer"] == "done"
    assert trial["responses"][0]["input_tokens"] == 12
    assert not trial["calls"]
