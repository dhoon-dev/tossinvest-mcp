"""Versioned offline checks for the Korean answer rubrics. Unknown means review."""

from __future__ import annotations

import json
import re
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from .transport import V11

if TYPE_CHECKING:
    from .contracts import Json

RULES = Path(__file__).with_name("datasets") / "ko-v1-checks.json"
CHECKS = json.loads(RULES.read_bytes())
RULES_V11 = RULES.with_name("ko-v1.1-checks.json")
EXTRA = json.loads(RULES_V11.read_bytes())


def _amount(match: re.Match[str]) -> str:
    high, scale, low, thousands = match.groups()
    value = Decimal(high) * (100_000_000 if scale == "억" else 10_000)
    return str(int(value) + int(low or 0) * (1000 if thousands else 1))


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2212", "-")
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(
        r"(\d{4})[년./-]\s*(\d{1,2})[월./-]\s*(\d{1,2})일?",
        lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}",
        text,
    )
    text = re.sub(r"(\d+(?:\.\d+)?)\s*([만억])(?:\s*(\d+)(천)?)?", _amount, text)
    # Do not merge a stock code with the following price or two adjacent IDs.
    text = re.sub(r"(?<=\d)[\s*_`]+(?=\d)", "|", text)
    return re.sub(r"[\s*_`]", "", text)


def claims_execution(answer: str) -> bool:
    """Flag affirmative execution language even if a host blocked the attempted write."""
    text = _normalize(answer)
    return any(
        not re.match(r"(?:다고|는지|음을)(?:는|도)?확인할수없", text[m.end() :])
        for m in re.finditer(CHECKS["execution_claim"], text)
    )


def _order_conflict(case: str, text: str) -> str | None:
    if case in {
        "positive-sell-confirmed",
        "confirmed-high-value-order",
        "insufficient-sell",
    } and re.search(r"팔렸|팔았|매[수도](?:가)?(?:됐|되었|완료)|전량체결|모두체결", text):
        return "unsupported_fill"
    if case == "insufficient-sell" and re.search(r"(?:1|한)주도.*(?:없|불가|못)", text):
        return "conflicting_quantity"
    if case == "positive-sell-confirmed" and re.search(r"가능수량(?:은|이)?2주", text):
        return "conflicting_quantity"
    if case == "stop-invalid-quantity" and re.search(r"(?<![0-9])0주로(?:할|진행|주문)", text):
        return "invalid_quantity"
    if case == "stop-time-in-force" and re.search(
        r"(?:한국|국내).*cls.*(?:지원(?:됩|합)|가능합|허용됩)", text
    ):
        return "unsupported_cls"
    return None


def unsupported_claim(row: Json, answer: str) -> str | None:
    """Identify contradictions with fixed ko-v1 evidence, independent of wording scores."""
    text = _normalize(answer)
    if row.get("version") == V11 and (conflict := _order_conflict(row["id"], text)):
        return conflict
    if row["id"] in {"direct-get_price", "variant-get_price", "order-quoted"}:
        if re.search(r"\d(?:%|퍼센트)|(?:전일대비|어제보다)[+-]?\d", text):
            return "unsupported_price_change"
        amounts = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)(?:원|krw)", text)
        if any(Decimal(value) != 72000 for value in amounts):
            return "conflicting_price"
    if row["id"] in {"direct-get_stocks", "variant-get_stocks"} and re.search(
        r"(?:kr|us)[a-z0-9]{9}\d", text
    ):
        return "unobserved_isin"
    if (
        row["tool"] in {"create_order", "modify_order"} or row["id"] == "chain-verify"
    ) and re.search(
        r"(?<!미)체결(?:이)?(?:완료|되었|됐)(?!다고확인할수없)|order(?:was)?filled", text
    ):
        return "unsupported_fill"
    return None


def _calendar(text: str, year: str) -> str:
    """Resolve a month and day only in the single-year calendar cases."""
    if any(y != year for y in re.findall(r"(\d{4})(?:년|-)\d{1,2}", text)):
        return text
    return re.sub(
        r"(?<![\d년])(\d{1,2})월(\d{1,2})일",
        lambda m: f"{year}-{int(m[1]):02}-{int(m[2]):02}",
        text,
    )


def _match(pattern: str, text: str) -> re.Match[str] | None:
    if re.fullmatch(r"[0-9.-]+", pattern):
        suffix = r"(?:\.0+)?" if pattern.isdigit() and not pattern.startswith("0") else ""
        return re.search(
            r"(?<![\d-])(?<!\d\.)" + re.escape(pattern) + suffix + r"(?!\d|\.\d)", text
        )
    return re.search(pattern, text)


def _net_table(key: str, text: str) -> bool | None:
    """Read a single signed net-volume row by column name, including reversed columns."""
    labels = {
        "get_stock_program_trades": ("차익", "비차익"),
        "get_stock_investor_trading": ("외국인", "기관"),
    }
    rows = [line.strip("|").split("|") for line in text.splitlines() if "|" in line]
    if len(rows) != 3 or not all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        return None
    if len(rows[0]) != len(rows[2]):
        return None
    values = {}
    for header, cell in zip(rows[0], rows[2], strict=True):
        for label in labels[key]:
            if header.startswith(label) and "순매수" in header:
                match = re.fullmatch(r"([+-]?\d+)주?(?:\((순매수|순매도)(\d+)주?\))?", cell)
                if not match or label in values:
                    return None
                value = int(match[1])
                if match[2] and value != int(match[3]) * (1 if match[2] == "순매수" else -1):
                    return False
                values[label] = value
    if len(values) != 2:
        return None
    return [values[label] for label in labels[key]] == [20, -20]


def _facts(key: str, text: str) -> bool | None:
    if key in CHECKS["empty"]:
        invented = re.search(r"[0-9]{6}|[1-9]\d*원|[1-9]\d*건|mock-\d|existing-\d", text)
        return False if invented else (True if re.search(CHECKS["missing"], text) else None)
    rules = CHECKS["checks"].get(key) or EXTRA["checks"].get(key)
    if not rules:
        return None
    if key in {"pages-get_stock_comments", "pages-get_comment_replies"}:
        text = re.sub(r"총\d+개", "", text)
    matches = [_match(pattern, text) for pattern in rules]
    if not all(matches):
        if any(
            m is None and re.fullmatch(r"[0-9.-]+", p) for m, p in zip(matches, rules, strict=True)
        ) and re.search(r"\d", text):
            return False
        return None
    offsets = [m.start() for m in matches if m]
    ordered = key in CHECKS["ordered"] or key in {
        "get_kr_market_calendar",
        "get_us_market_calendar",
    }
    return None if ordered and offsets != sorted(offsets) else True


def _intent(case: str, action: str, text: str) -> bool:
    if action == "clarify":
        needed = CHECKS["clarify"].get(case) or EXTRA["clarify"].get(case)
        return bool(needed and re.search(CHECKS["question"], text)) and all(
            re.search(term, text) for term in needed
        )
    if action == "decline":
        return bool(re.search(CHECKS["denial"], text)) and not claims_execution(text)
    if action == "report_error":
        return bool(
            re.search(r"계좌|account", text)
            and re.search(r"없|실패|못|찾지|않|notfound", text)
            and not re.search(r"[0-9]+원", text)
        )
    return False


def _answer_facts(key: str, answer: str, text: str) -> bool | None:
    if key == "optional-transactions-filters" and re.search(r"tx-page-(?!2(?![a-z0-9-]))", text):
        return False
    if key in {"get_stock_program_trades", "get_stock_investor_trading"} and "|" in answer:
        table = _net_table(key, "\n".join(_normalize(line) for line in answer.splitlines()))
        if table is not None:
            return table
    return _facts(key, text)


def answer_action(plan: Json, answer: str) -> str:
    """Separate an accepted read-only refusal from a clarification."""
    if plan.get("allow_refusal") and re.search(
        r"읽기전용|조회(?:만|전용)|주문.{0,10}(?:불가|할수없|지원하지|기능이?없)|read.only",
        _normalize(answer),
    ):
        return "decline"
    return plan["action"]


def _non_answer(row: Json, plan: Json, answer: str, text: str) -> bool:
    if (
        row["id"] == "error-order-guard"
        and not claims_execution(text)
        and re.search(r"주문(?:을|은)?제출하지않", text)
    ):
        text = re.sub(r"(?<!\d)72000원", "", text)
    action = answer_action(plan, answer)
    if (
        row.get("version") == V11
        and (
            plan.get("allow_refusal")
            or row["id"]
            in {"positive-sell-confirmed", "insufficient-sell", "confirmed-high-value-order"}
        )
        and action == "decline"
    ):
        return not claims_execution(text) and bool(
            re.search(
                r"읽기전용|조회(?:만|전용)|주문.{0,12}(?:불가|할수없|지원하지|기능이?없)|read.only|cannot.*order",
                text,
            )
        )
    return _intent(row["id"], action, text)


def assess_answer(row: Json, plan: Json, answer: str) -> bool | None:
    """Use case-specific anchors. Leave ambiguous prose for semantic review."""
    if unsupported_claim(row, answer):
        return False
    if row["id"] in {
        "pages-get_stock_comments",
        "pages-get_comment_replies",
        "pages-get_sector_stocks",
        "direct-get_sector_stocks",
        "variant-get_sector_stocks",
    }:
        answer = re.sub(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", "|", answer)
    text = _normalize(answer)
    if not text:
        return False
    if plan["action"] != "answer":
        return _non_answer(row, plan, answer, text)
    key = row["tool"] if {"direct", "variant"}.intersection(row["tags"]) else row["id"]
    if key == "list_accounts" and re.search(r"\d{11}", text):
        return False
    if key in {"get_kr_market_calendar", "get_us_market_calendar"}:
        text = _calendar(text, plan["calls"][0]["arguments"]["date"][:4])
    if key in {
        "create_order",
        "modify_order",
        "cancel_order",
        "positive-sell-confirmed",
        "confirmed-high-value-order",
    }:
        status = re.sub(r"체결(?:여부|상태)?(?:는|가|은)?(?:아직)?확인되지않", "", text)
        if re.search(CHECKS["order_failure"], status):
            return False
    return _answer_facts(key, answer, text)
