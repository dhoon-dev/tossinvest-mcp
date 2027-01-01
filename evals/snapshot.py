"""Capture or verify deterministic MCP specifications through the STDIO client."""

from __future__ import annotations

import hashlib
import json
import subprocess
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from mcp.types import PaginatedRequestParams

from .session import ROOT, open_session

if TYPE_CHECKING:
    from .session import Session

BASELINE_COMMIT = "8b155a0fd5bcbf79e26f7618f551e27a7f975916"
BASELINE = Path(__file__).with_name("snapshots") / BASELINE_COMMIT[:7]
# Preserve the experimental label so archived comparisons resolve this exact catalog.
ORDER_GUIDANCE = BASELINE.parent / "candidate-v5-terms-checklist"
COMPACT_GUIDANCE = BASELINE.parent / "candidate-f9f96b5e94769b7e"
# Archived catalogs keep their original lock and package metadata.
ARCHIVED_MANIFESTS = {
    BASELINE: "e7d44c3a6cc37554870dd5eeefcddc76002f4a92f3c2ecdabf7c330b33152ee8",
    ORDER_GUIDANCE: "d4c5be52f5b2219febd5d166e983e46d955e14a29629c2a494104b8c2a2bafd1",
    COMPACT_GUIDANCE: "aaae3b7692aba7f91ceaea7eca8b936d981d364388688612c8f4d1c71229c159",
    BASELINE.parent
    / "candidate": "d1ca19bd04df04e8b14703168c0610a0c131f0f654122bf5b0757edf998eb0b8",
}
CURRENT_SPEC_ID = "candidate-2f556047f6b7ed28"
CURRENT = BASELINE.parent / CURRENT_SPEC_ID
PACKAGES = ("mcp", "pydantic", "tossinvest-openapi", "tossinvest-extensions", "tossinvest-mcp")


async def specification(session: Session) -> dict[str, object]:
    """Preserve the negotiated initialization result and complete ordered tools/list."""
    tools = []
    cursor = None
    while True:
        page = await session.client.list_tools(params=PaginatedRequestParams(cursor=cursor))
        tools.extend(
            tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in page.tools
        )
        cursor = page.nextCursor
        if not cursor:
            break
    return {
        "initialize": session.initialization.model_dump(
            mode="json", by_alias=True, exclude_none=True
        ),
        "tools": tools,
    }


def _serialize(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


async def capture() -> dict[str, bytes]:
    """Collect both actual mode specifications without calling any tool."""
    files = {}
    for mode in ("read_only", "live_orders"):
        async with open_session(mock_orders=mode == "live_orders") as session:
            files[f"{mode}.json"] = _serialize(await specification(session))
    return files


def manifest(files: dict[str, bytes], commit: str) -> dict[str, object]:
    """Identify the source, dependencies, and exact bytes used for this reference."""
    return {
        "commit": commit,
        "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "packages": {name: version(name) for name in PACKAGES},
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
    }


def verify(files: dict[str, bytes], reference: Path = CURRENT) -> None:
    """Report specification or dependency drift against a selected snapshot."""
    baseline = load_reference(reference)
    if files.keys() != baseline.keys():
        raise ValueError("Expected exactly the read-only and live-order snapshots")
    for name, data in files.items():
        if data != baseline[name]:
            raise ValueError(f"Specification differs from {reference / name}")


def load_reference(directory: Path = CURRENT) -> dict[str, bytes]:
    """Read both files after checking their hashes and dependency versions."""
    raw = (directory / "manifest.json").read_bytes()
    reference = json.loads(raw)
    files: dict[str, bytes] = {
        name: (directory / name).read_bytes() for name in ("read_only.json", "live_orders.json")
    }
    if directory in ARCHIVED_MANIFESTS:
        if hashlib.sha256(raw).hexdigest() != ARCHIVED_MANIFESTS[directory]:
            raise ValueError("Archived manifest changed")
        if {k: hashlib.sha256(v).hexdigest() for k, v in files.items()} != reference["sha256"]:
            raise ValueError("Archived catalog changed")
    elif manifest(files, reference["commit"]) != reference:
        raise ValueError("Snapshot digest, lockfile or installed dependency version changed")
    return files


def save(files: dict[str, bytes], output: Path) -> None:
    """Write a new snapshot directory only for committed server sources."""
    status = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "src", "uv.lock"],  # noqa: S607
        cwd=ROOT,
    )
    if status:
        raise ValueError("Commit server sources and lockfile before labeling a snapshot")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT)  # noqa: S607
    commit = revision.decode().strip()
    metadata = manifest(files, commit)
    output.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        (output / name).write_bytes(data)
    (output / "manifest.json").write_bytes(_serialize(metadata))
