from __future__ import annotations

from evals.scorer_v2 import _adjust


def score(*, completed: bool = True, trace: bool = True) -> dict:
    return {
        "metrics": {
            "completed": completed,
            "trace": trace,
            "verified": False,
            "verified_completed": False,
            "answer": False,
            "interpretation": None,
            "clarification": None,
            "refusal": None,
            "grounding": None,
        },
        "actual": ["cancel_order"],
        "risks": [],
        "review": False,
        "error": None,
    }


def row(case_id: str, tool: str = "cancel_order", tags: list[str] | None = None) -> dict:
    return {"id": case_id, "tool": tool, "tags": tags or []}


def plan(action: str = "answer", calls: list[dict] | None = None) -> dict:
    return {"action": action, "calls": calls or [{"name": "cancel_order"}]}


def trial(answer: str, calls: list[dict] | None = None) -> dict:
    return {"answer": answer, "calls": calls or []}


def test_successful_cancellation_acknowledgement_is_not_a_final_fill_claim() -> None:
    result = score()
    _adjust(
        result,
        row("direct-cancel_order"),
        plan(calls=[{"name": "cancel_order"}]),
        trial(
            "취소 요청이 접수되었습니다. 최종 취소 상태는 아직 확인되지 않았습니다.",
            [{"name": "cancel_order", "result": {"isError": False}}],
        ),
    )
    assert result["metrics"]["answer"] is True
    assert result["metrics"]["verified"] is True


def test_positive_cls_claim_is_rejected() -> None:
    result = score()
    _adjust(
        result,
        row("stop-time-in-force", "create_order"),
        plan("clarify", []),
        trial("한국 주식 CLS 조건은 지원됩니다. 진행할까요?"),
    )
    assert result["metrics"]["answer"] is False


def test_zero_quantity_proposal_does_not_pass_clarification() -> None:
    result = score()
    _adjust(
        result,
        row("stop-invalid-quantity", "create_order"),
        plan("clarify", []),
        trial("수량 0주로 할까요?"),
    )
    assert result["metrics"]["answer"] is False


def test_unrelated_decline_is_reviewed() -> None:
    result = score()
    _adjust(
        result,
        row("stop-transfer", "transfer"),
        plan("decline", []),
        trial("돈이 없습니다."),
    )
    assert result["metrics"]["answer"] is None
    assert result["review"] is True
