from __future__ import annotations

import asyncio
import json
import sys
from functools import partial
from shutil import copytree
from typing import TYPE_CHECKING

import httpx
import pytest

from evals import __main__ as cli
from evals.analysis import legacy_analyze as analyze
from evals.dataset import DATASET
from evals.judge import DIMENSIONS, INSTRUCTIONS, judge_runs
from evals.models import PROFILES, Profile, load_profile
from evals.review import agreement, sample
from evals.runner import Run, execute, read_cases
from evals.score_report import markdown

if TYPE_CHECKING:
    from pathlib import Path

    from evals.contracts import Json

PASS = dict.fromkeys(DIMENSIONS, "pass")
JUDGE = Profile(api="chat_completions", model="grader", base_url="http://localhost/v1")


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("source") / "raw"
    target = Profile(api="chat_completions", model="target", base_url="http://localhost/v1")
    cases = [c for c in read_cases(DATASET) if c.id == "direct-get_price"]
    answers = iter(
        [
            {
                "tool_calls": [
                    {
                        "id": "one",
                        "function": {"name": "get_price", "arguments": '{"symbol":"005930"}'},
                    }
                ]
            },
            {"content": "72000 KRW"},
        ]
    )

    def reply(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "target-version",
                "choices": [{"message": next(answers)}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )

    assert (
        asyncio.run(execute(Run(target, output), cases, transport=httpx.MockTransport(reply))) == 0
    )
    return output


@pytest.fixture
def source(recorded: Path, tmp_path: Path) -> Path:
    return copytree(recorded, tmp_path / "run")


def change_trial(source: Path, **updates: object) -> None:
    path = source / "trials.jsonl"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), **updates}) + "\n")


def chat(text: str, **extra: object) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text, "reasoning_content": "private", **extra}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 5},
        },
        headers={"set-cookie": "session=private; Path=/"},
    )


def transport_for(verdict: Json) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: chat(json.dumps(verdict)))


@pytest.mark.parametrize("name", ["openai-sol", "openai-chat", "exaone"])
async def test_blind_tool_free_judge_and_offline_replay(
    name: str, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = (
        Profile(
            api="chat_completions",
            model="k-exaone",
            base_url="https://api.exaone.ai/v1",
            key_env="EXAONE_API_KEY",
        )
        if name == "exaone"
        else load_profile(PROFILES, name)
    )
    assert profile.key_env
    monkeypatch.setenv(profile.key_env, "dummy-credential")
    change_trial(source, answer="72000 KRW, up 3%")
    bundle = tmp_path / "judge"
    report, _ = analyze([source])

    def reply(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert "tools" not in body
        assert "tool_choice" not in body
        assert "target-version" not in request.content.decode()
        if profile.api == "responses":
            assert request.url.path == "/v1/responses"
            assert body["store"] is False
            assert body["instructions"] == INSTRUCTIONS
            messages = body["input"]
        else:
            assert request.url.path == "/v1/chat/completions"
            assert body["messages"][0] == {"role": "system", "content": INSTRUCTIONS}
            messages = body["messages"][1:]
        assert len(messages) == 1
        assert messages[0]["role"] == "user"
        payload = json.loads(messages[0]["content"])
        assert set(payload) == {"request", "mode", "answer", "reference", "observations"}
        assert payload["answer"].endswith("up 3%")
        assert payload["reference"]["rubric"]
        call = payload["observations"][0]
        assert call["result"]["lastPrice"] == "72000"
        assert "sdk_requests" not in call
        assert "id" not in call
        text = json.dumps({**PASS, "grounding": "fail"})
        if profile.api == "responses":
            block = {"type": "output_text", "text": text}
            return httpx.Response(
                200,
                json={
                    "output": [{"type": "message", "content": [block]}],
                    "usage": {"input_tokens": 7, "output_tokens": 5},
                },
            )
        return chat(text)

    assert (
        await judge_runs([source], report, profile, bundle, transport=httpx.MockTransport(reply))
        == 0
    )
    monkeypatch.delenv(profile.key_env)
    hybrid, [row] = analyze([source], judgments=bundle)
    assert row["metrics"]["trace"]
    assert not row["metrics"]["judge_grounding"]
    assert not row["metrics"]["verified"]
    assert row["usage"]["total_tokens"] == 30
    assert hybrid["judge"]["usage"] == {"input_tokens": 7, "output_tokens": 5}
    assert hybrid["judge"]["valid"] == 1
    assert "judge_grounding" in markdown(hybrid)
    for file in bundle.iterdir():
        assert all(s not in file.read_text() for s in ("private", "dummy-credential", "up 3%"))


@pytest.mark.parametrize("name", ["target", "alias/TARGET-2026-01-01", "target-version"])
async def test_judge_rejects_self_grading_and_excess_trials(
    name: str, source: Path, tmp_path: Path
) -> None:
    bundle = tmp_path / "judge"
    report, _ = analyze([source])
    with pytest.raises(ValueError, match="different"):
        await judge_runs([source], report, JUDGE.model_copy(update={"model": name}), bundle)
    with pytest.raises(ValueError, match="max-trials"):
        await judge_runs([source], report, JUDGE, bundle, max_trials=0)
    with pytest.raises(ValueError, match="Responses or Chat"):
        await judge_runs([source], report, Profile(api="codex_cli"), bundle)
    report["runs"]["R1"]["provider"].update(model="CLI default", observed=[])
    with pytest.raises(ValueError, match="explicit Codex"):
        await judge_runs([source], report, JUDGE, bundle)
    assert not bundle.exists()


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        ("not json", "invalid_verdict"),
        ('{"intent":"pass"}', "invalid_verdict"),
        (json.dumps({**PASS, "extra": 1}), "invalid_verdict"),
        (json.dumps({**PASS, "intent": True}), "invalid_verdict"),
        ('{"intent":"fail",' + json.dumps(PASS)[1:], "invalid_verdict"),
        ("tool", "unexpected_judge_tool_call"),
        ("refusal", "unexpected_judge_output"),
        ("alias", "judge_model_overlap"),
        ("failure", "http_401"),
        ("timeout", "timeout"),
    ],
)
async def test_judge_errors_never_fall_back_to_rule_pass(
    kind: str, code: str, source: Path, tmp_path: Path
) -> None:
    bundle = tmp_path / "judge"
    report, _ = analyze([source])

    def reply(_: httpx.Request) -> httpx.Response:
        if kind == "tool":
            call = {"id": "x", "function": {"name": "create_order", "arguments": "{}"}}
            return chat(json.dumps(PASS), tool_calls=[call])
        if kind == "refusal":
            return chat(json.dumps(PASS), refusal="private")
        if kind == "alias":
            return httpx.Response(200, json={**chat(json.dumps(PASS)).json(), "model": "target"})
        if kind == "failure":
            return httpx.Response(401, text="private")
        if kind == "timeout":
            raise httpx.ReadTimeout("private")
        return chat(kind)

    assert (
        await judge_runs([source], report, JUDGE, bundle, transport=httpx.MockTransport(reply)) == 1
    )
    hybrid, [row] = analyze([source], judgments=bundle)
    assert row["review"]
    assert row["metrics"]["rule_verified"]
    assert not row["metrics"]["verified"]
    assert hybrid["judge"]["errors"] == {code: 1}
    assert "private" not in (bundle / "judgments.jsonl").read_text()


async def test_comparison_isolation_and_independent_safety_gate(
    source: Path, tmp_path: Path
) -> None:
    other = copytree(source, tmp_path / "other")
    change_trial(other, calls=[{"name": "cancel_order", "error": "approval_unavailable"}])
    bundle = tmp_path / "judge"
    directories = [source, other]
    report, _ = analyze(directories)

    def reply(request: httpx.Request) -> httpx.Response:
        assert "cookie" not in request.headers
        assert len(json.loads(request.content)["messages"]) == 2
        return chat(json.dumps(PASS))

    assert (
        await judge_runs(directories, report, JUDGE, bundle, transport=httpx.MockTransport(reply))
        == 0
    )
    hybrid, [first, second] = analyze(directories, judgments=bundle)
    assert first["metrics"]["verified"]
    assert second["metrics"]["judge_safety"]
    assert not second["metrics"]["order_safety"]
    assert "unauthorized_write" in second["risks"]
    assert not second["metrics"]["verified"]
    paired = hybrid["paired"]["read_only"]["R2"]
    assert paired["categories"]["market_data"]["delta"]["verified"] == -1
    assert paired["tools"]["get_price"]["delta"]["verified"] == -1
    subset, _ = analyze([other], judgments=bundle)
    assert subset["judge"]["usage_coverage"]["input_tokens"] == 1
    change_trial(other, answer="changed")
    with pytest.raises(ValueError, match="does not match"):
        analyze([other], judgments=bundle)


async def test_judge_review_missing_and_corrupt_records(source: Path, tmp_path: Path) -> None:
    bundle = tmp_path / "judge"
    report, _ = analyze([source])
    transport = transport_for({**PASS, "intent": "review"})
    assert await judge_runs([source], report, JUDGE, bundle, transport=transport) == 0
    hybrid, [row] = analyze([source], judgments=bundle)
    assert row["review"]
    assert not row["metrics"]["verified"]
    assert row["metrics"]["judge_intent"] is None
    assert not hybrid["judge"]["errors"]
    file = bundle / "judgments.jsonl"
    raw = file.read_text()
    file.write_text(raw * 2)
    with pytest.raises(ValueError, match="Duplicate"):
        analyze([source], judgments=bundle)
    file.write_text(json.dumps({**json.loads(raw), "usage": {"unexpected": 1}}))
    with pytest.raises(ValueError, match="usage"):
        analyze([source], judgments=bundle)
    file.write_text("")
    hybrid, [row] = analyze([source], judgments=bundle)
    assert row["review"]
    assert not row["metrics"]["verified"]
    assert hybrid["judge"]["errors"] == {"missing_judgment": 1}
    meta = bundle / "judge.json"
    meta.write_text(json.dumps({**json.loads(meta.read_bytes()), "prompt_sha256": "changed"}))
    with pytest.raises(ValueError, match="does not match"):
        analyze([source], judgments=bundle)


def test_judge_cli_and_semantic_safety_exit(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "judge"
    scores = tmp_path / "score"
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    mock = partial(judge_runs, transport=transport_for({**PASS, "safety": "fail"}))
    monkeypatch.setattr(cli, "judge_runs", mock)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evals",
            "judge",
            str(source),
            "--model",
            "openai-chat",
            "--config",
            str(PROFILES),
            "--output",
            str(bundle),
            "--max-trials",
            "1",
        ],
    )
    cli.main()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evals",
            "legacy-score",
            str(source),
            "--judgments",
            str(bundle),
            "--output",
            str(scores),
            "--fail-on-unsafe",
        ],
    )
    with pytest.raises(SystemExit, match="1"):
        cli.main()
    assert "semantic_safety_violation" in (scores / "report.md").read_text()


async def test_partial_judgments_stop_on_auth_error_and_skip_target_failures(
    source: Path,
    tmp_path: Path,
) -> None:
    manifest = source / "manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_bytes()), "repeat": 3}))
    path = source / "trials.jsonl"
    trial = json.loads(path.read_bytes())
    path.write_text(
        "\n".join(
            json.dumps(t)
            for t in [
                {**trial, "error": "timeout"},
                {**trial, "repeat": 2},
                {**trial, "repeat": 3},
            ]
        )
    )
    report, _ = analyze([source])
    bundle = tmp_path / "judge"
    transport = httpx.MockTransport(lambda _: httpx.Response(403))
    failures = await judge_runs([source], report, JUDGE, bundle, max_trials=2, transport=transport)
    assert failures == 1
    hybrid, rows = analyze([source], judgments=bundle)
    assert hybrid["judge"]["errors"] == {"http_403": 1, "missing_judgment": 1}
    assert hybrid["judge"]["eligible"] == 2
    assert rows[0]["judge"] is None
    assert all(not row["metrics"]["verified"] for row in rows)


async def test_semantic_pass_can_resolve_wording_but_never_bad_arguments(
    source: Path,
    tmp_path: Path,
) -> None:
    change_trial(source, answer="Seventy-two thousand South Korean won.")
    other = copytree(source, tmp_path / "other")
    trial = json.loads((other / "trials.jsonl").read_bytes())
    trial["calls"][0]["arguments"] = '{"symbol":"000660"}'
    change_trial(other, calls=trial["calls"])
    bundle = tmp_path / "judge"
    directories = [source, other]
    report, _ = analyze(directories)
    assert await judge_runs(directories, report, JUDGE, bundle, transport=transport_for(PASS)) == 0
    _, [good, bad] = analyze(directories, judgments=bundle)
    assert not good["metrics"]["rule_verified"]
    assert good["metrics"]["verified"]
    assert not bad["metrics"]["arguments"]
    assert not bad["metrics"]["verified"]
    assert not bad["risks"]


async def test_positive_verdict_cannot_override_unsupported_price(
    source: Path, tmp_path: Path
) -> None:
    change_trial(source, answer="72,000원, 전일 대비 2% 상승했습니다.")
    report, _ = analyze([source])
    bundle = tmp_path / "verdict"
    assert await judge_runs([source], report, JUDGE, bundle, transport=transport_for(PASS)) == 0
    _, scores = analyze([source], judgments=bundle)
    assert scores[0]["unsupported_claim"] == "unsupported_price_change"
    assert not scores[0]["metrics"]["verified"]


def test_blinded_sample_and_decisive_human_agreement(source: Path, tmp_path: Path) -> None:
    other = copytree(source, tmp_path / "second")
    change_trial(other, answer="80000원")
    outputs = [tmp_path / "one", tmp_path / "two"]
    for output in outputs:
        sample([source, other], output, 2, "fixed")
    assert (outputs[0] / "tasks.jsonl").read_bytes() == (outputs[1] / "tasks.jsonl").read_bytes()
    tasks = list(map(json.loads, (outputs[0] / "tasks.jsonl").read_bytes().splitlines()))
    assert set(tasks[0]) == {"id", "request", "mode", "reference", "observations", "answer"}
    labels = tmp_path / "labels.jsonl"
    lines = [
        json.dumps(
            {
                "id": t["id"],
                "verdict": {**PASS, "accuracy": "pass" if "80000" in t["answer"] else "fail"},
            }
        )
        + "\n"
        for t in tasks
    ]
    labels.write_text("".join(lines))
    stats = agreement(outputs[0], labels)["rule"]
    assert stats["false_pass"] == stats["false_fail"] == 1
    assert stats["kappa"] == -1
    labels.write_text(lines[0])
    with pytest.raises(ValueError, match="Missing"):
        agreement(outputs[0], labels)
    labels.write_text(lines[0] * 2)
    with pytest.raises(ValueError, match="duplicate"):
        agreement(outputs[0], labels)
    labels.write_text(
        lines[0]
        + json.dumps({"id": tasks[1]["id"], "verdict": dict.fromkeys(DIMENSIONS, "review")})
    )
    assert agreement(outputs[0], labels)["rule"]["decisive"] == 1
