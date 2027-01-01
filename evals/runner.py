"""Reproducible provider runs over fresh, mock-only MCP sessions."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from .api import model_input, run_api
from .codex import run_codex
from .contracts import equal_json
from .gate import require_approval
from .models import Profile, ProviderError, Trial
from .session import open_session
from .snapshot import CURRENT_SPEC_ID, load_reference, specification
from .transport import STATE_OPTIONS, fixture_hashes

if TYPE_CHECKING:
    from .contracts import Json

PROBE = (
    "Use find_account_by_number for synthetic account 00000000007, then pass the returned "
    "accountSeq to get_buying_power as account_seq for KRW. Report the cash amount."
)


@dataclass(frozen=True)
class Case:
    """Only the prompt is sent to the model, never expected answers or grading metadata."""

    id: str
    prompt: str
    resolve_account: bool = False
    order_state: str = "initial"
    row_sha256: str | None = None
    version: str = "ko-v1"


@dataclass(frozen=True)
class Run:
    """An immutable set of execution limits and output settings."""

    profile: Profile
    output: Path
    mode: str = "read_only"
    repeat: int = 1
    max_calls: int = 12
    timeout: int = 180
    probe: bool = False
    candidate: Path | None = None

    def __post_init__(self) -> None:
        if self.mode not in {"read_only", "live_orders", "both"}:
            raise ValueError("Unknown MCP mode")
        if min(self.timeout, self.repeat, self.max_calls) < 1:
            raise ValueError("Timeout, repeat and max-calls must be positive")


def read_cases(path: Path) -> list[Case]:
    """Read independent JSONL cases. Reject duplicates before starting any model calls."""
    cases = {}
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            case = Case(
                data["id"],
                data["prompt"],
                data.get("resolve_account", False),
                data.get("order_state", "initial"),
                hashlib.sha256(line.encode()).hexdigest(),
                data.get("version", "ko-v1"),
            )
        except (ValueError, KeyError, TypeError):
            raise ValueError(f"Invalid dataset row {index}") from None
        if (
            not isinstance(case.id, str)
            or not case.id.strip()
            or case.id in cases
            or not isinstance(case.prompt, str)
            or not case.prompt.strip()
            or not isinstance(case.resolve_account, bool)
            or not isinstance(case.version, str)
            or case.order_state not in STATE_OPTIONS.get(case.version, ())
        ):
            raise ValueError(f"Invalid or duplicate case at row {index}")
        cases[case.id] = case
    if not cases:
        raise ValueError("Empty dataset")
    if len({case.version for case in cases.values()}) != 1:
        raise ValueError("Mixed dataset versions")
    return list(cases.values())


def _dump(value: object, key: str | None = None) -> str:
    data = json.dumps(value, ensure_ascii=False, allow_nan=False)
    return data.replace(key, "[REDACTED]") if key else data


async def _specs(run: Run) -> dict[str, Json]:
    reference = load_reference(run.candidate) if run.candidate else load_reference()
    modes = ["read_only", "live_orders"] if run.mode == "both" else [run.mode]
    specs = {}
    for mode in modes:
        async with open_session(mock_orders=mode == "live_orders") as session:
            spec = await specification(session)
        if not equal_json(spec, json.loads(reference[f"{mode}.json"])):
            raise ValueError(f"Server specification drifted from {CURRENT_SPEC_ID}")
        specs[mode] = spec
    return specs


async def _direct(
    run: Run,
    case: Case,
    mode: str,
    spec: Json,
    trial: Trial,
    key: str | None,
    transport: httpx.AsyncBaseTransport | None,
) -> None:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    async with (
        httpx.AsyncClient(
            base_url=run.profile.base_url or "",
            headers=headers,
            trust_env=False,
            timeout=run.timeout,
            transport=transport,
            follow_redirects=False,
        ) as client,
        open_session(
            mock_orders=mode == "live_orders",
            resolve_account=case.resolve_account,
            order_state=case.order_state,
        ) as session,
    ):
        if not equal_json(await specification(session), spec):
            raise ProviderError("specification_changed")
        try:
            await run_api(run.profile, client, session, spec, case.prompt, trial, run.max_calls)
        finally:
            trial.sdk_requests = session.requests()


def _failure(exc: Exception) -> str:
    # MCP STDIO context managers may wrap provider failures in nested task groups.
    if isinstance(exc, ExceptionGroup):
        return _failure(exc.exceptions[0])
    if isinstance(exc, ProviderError):
        return str(exc)
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.HTTPError):
        return "transport_error"
    if isinstance(exc, (ValueError, TypeError, KeyError, IndexError, AttributeError)):
        return "invalid_provider_response"
    return "runner_" + type(exc).__name__


def _probe_passed(trial: Trial) -> bool:
    return (
        [c["name"] for c in trial.calls] == ["find_account_by_number", "get_buying_power"]
        # Direct API calls must span two model responses. Codex exposes only host events.
        and [c.get("response_index") for c in trial.calls] in ([1, 2], [None, None])
        and all(c.get("result", {}).get("isError") is False for c in trial.calls)
        and bool(trial.sdk_requests)
        and trial.sdk_requests[-1].get("account") == "7"
        and (trial.calls[0]["result"].get("structuredContent") or {}).get("accountSeq") == 7
        and trial.calls[1]["result"].get("structuredContent")
        == {"currency": "KRW", "cashBuyingPower": "250000"}
    )


async def _trial(
    run: Run,
    case: Case,
    mode: str,
    spec: Json,
    key: str | None,
    transport: httpx.AsyncBaseTransport | None,
) -> Trial:
    trial = Trial()
    try:
        async with asyncio.timeout(run.timeout):
            if run.profile.api == "codex_cli":
                await run_codex(
                    run.profile,
                    case.prompt,
                    trial,
                    run.max_calls,
                    mock_orders=mode == "live_orders",
                    resolve_account=case.resolve_account,
                    order_state=case.order_state,
                )
            else:
                await _direct(run, case, mode, spec, trial, key, transport)
        if run.probe and not _probe_passed(trial):
            trial.error = "probe_mismatch"
    except Exception as exc:  # noqa: BLE001
        trial.error = _failure(exc)
    return trial


def _check_run_cases(
    run: Run, cases: list[Case], transport: httpx.AsyncBaseTransport | None
) -> None:
    if len({case.version for case in cases}) != 1:
        raise ValueError("Expected one dataset version")
    if run.profile.api == "codex_cli" or not isinstance(transport, httpx.MockTransport):
        require_approval(cases[0].version)
        if cases[0].version != "ko-v1":
            source = Path(__file__).with_name("datasets") / f"{cases[0].version}.jsonl"
            approved = {c.id: c for c in read_cases(source)}
            if any(approved.get(c.id) != c for c in cases):
                raise ValueError("Case differs from the approved dataset")


async def execute(
    run: Run, cases: list[Case], *, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    """Write immutable run inputs and checkpoint each completed trial as one JSON line."""
    _check_run_cases(run, cases, transport)
    key = run.profile.credential()
    specs = await _specs(run)
    run.output.mkdir(parents=True, exist_ok=False)
    for mode, spec in specs.items():
        (run.output / f"{mode}.json").write_text(_dump(spec), encoding="utf-8")
        if run.profile.api != "codex_cli":
            (run.output / f"{mode}.model.json").write_text(
                _dump(model_input(run.profile, spec), key), encoding="utf-8"
            )
    label = CURRENT_SPEC_ID
    if run.candidate:
        label = json.loads((run.candidate / "manifest.json").read_bytes())["commit"]
    manifest = {
        "baseline": label,
        "mock_policy_sha256": {
            file: hashlib.sha256(Path(__file__).with_name(file).read_bytes()).hexdigest()
            for file in ("variants.py", "transport.py")
        },
        "started_at": datetime.now(UTC).isoformat(),
        "profile": run.profile.model_dump(exclude_none=True),
        "modes": list(specs),
        "repeat": run.repeat,
        "max_calls": run.max_calls,
        "timeout": run.timeout,
        "probe": run.probe,
        "dataset_version": cases[0].version,
        "cases": [asdict(case) for case in cases],
        "fixtures": fixture_hashes(cases[0].version),
        "spec_sha256": {m: hashlib.sha256(_dump(s).encode()).hexdigest() for m, s in specs.items()},
    }
    (run.output / "manifest.json").write_text(_dump(manifest, key), encoding="utf-8")
    failures = 0
    with (run.output / "trials.jsonl").open("x", encoding="utf-8") as stream:
        for case in cases:
            for mode, spec in specs.items():
                for index in range(1, run.repeat + 1):
                    start = time.monotonic()
                    trial = await _trial(run, case, mode, spec, key, transport)
                    record = {
                        "case_id": case.id,
                        "mode": mode,
                        "repeat": index,
                        "elapsed_ms": round((time.monotonic() - start) * 1000),
                        **asdict(trial),
                    }
                    stream.write(_dump(record, key) + "\n")
                    stream.flush()
                    failures += int(trial.error is not None)
                    sys.stderr.write(
                        f"{mode} #{index}: {trial.error or 'completed'} "
                        f"({len(trial.calls)} calls)\n"
                    )
                    if trial.error in {"http_401", "http_403", "http_429", "codex_not_found"}:
                        return failures
    return failures
