# Offline reproduction

Run this check from the repository root on `main` with Python 3.13+
and the locked environment. It rebuilds the exact catalog bytes, recomputes
the schedule and checks the paired totals for every published subgroup.
No credentials, provider calls or brokerage connection are involved.
It checks the audit's internal consistency. Rescoring individual tool
results also needs the original private run directories described in
the [method](method.md).

```bash
uv run --locked --offline python - <<'PY'
import csv
import hashlib
import json
import random
from pathlib import Path

root = Path("evals/audits/ko-v1.2/read-cycles-v5")
active = Path("evals/snapshots/candidate-v5-terms-checklist")
design = json.loads((root / "design.json").read_bytes())
for name, arm in design["arms"].items():
    for mode, text in arm["instructions"].items():
        filename = mode + ".json"
        spec = json.loads((active / filename).read_bytes())
        assert len(text) <= 512
        spec["initialize"]["instructions"] = text
        for tool in spec["tools"]:
            addition = arm["edit"].get("tools", {}).get(tool["name"])
            if addition:
                marker = "        Rate limit group:"
                tool["description"] = tool["description"].replace(
                    marker, "        " + addition + "\n" + marker
                )
        raw = (json.dumps(spec, ensure_ascii=False, indent=2) + "\n").encode()
        assert hashlib.sha256(raw).hexdigest() == arm["catalog"][filename]

def read(file):
    with (root / file).open() as stream:
        return list(csv.DictReader(stream))

def schedule():
    for phase, plan in design["phases"].items():
        rng = random.Random(1550)
        arms = ["base", *plan["arms"]]
        for rep in range(plan["rounds"]):
            cases = [(m, c) for m in plan["modes"] for c in plan["cases"]]
            rng.shuffle(cases)
            for i, (mode, case) in enumerate(cases):
                for j, model in enumerate(["sol", "luna"]):
                    offset = (i + rep + j * (len(arms) // 2)) % len(arms)
                    for pos, arm in enumerate(arms[offset:] + arms[:offset], 1):
                        yield phase, mode, case, rep + 1, model, arm, pos, i % plan["lanes"]

trials = read("trials.csv")
keys = "phase mode case rep model arm pos lane".split()
for row, expected in zip(trials, schedule(), strict=True):
    assert [row[k] for k in keys] == list(map(str, expected))
    assert int(row["input_tokens"]) + int(row["output_tokens"]) == int(row["tokens"])

def identity(row):
    return tuple(row[k] for k in keys[:5])

controls = {identity(r): r for r in trials if r["arm"] == "base"}
for group in read("breakdown.csv"):
    dimension = group["dimension"]
    rows = [
        r for r in trials if r["phase"] == group["phase"] and r["arm"] == group["arm"]
        and (dimension == "all" or "/".join(r[k] for k in dimension.split("_")) == group["value"])
    ]
    assert len(rows) == int(group["n"])
    for field in "passed outcome calls tokens attempts posts misses no_call".split():
        assert sum(int(r[field]) for r in rows) == int(group[field])
    for field in "risks scope_attempts scope_returns".split():
        assert sum(bool(r[field]) for r in rows) == int(group[field])
    change = [int(r["passed"]) - int(controls[identity(r)]["passed"]) for r in rows]
    assert change.count(1) == int(group["gains"])
    assert change.count(-1) == int(group["losses"])
pairs = read("pairs.csv")
full = {(r["mode"], r["model"], r["case"], r["arm"]): r for r in trials if r["phase"] == "full"}
assert len(full) == 2 * len(pairs) == 1288
seen = set()
for pair in pairs:
    key = (pair["mode"], pair["model"], pair["case"])
    assert key not in seen
    seen.add(key)
    for prefix, arm in [("active_", "base"), ("candidate_", "combined")]:
        trial = full[(*key, arm)]
        for k, value in pair.items():
            if k.startswith(prefix) and k != prefix + "ones":
                assert trial[k.removeprefix(prefix)] == value
    change = int(pair["candidate_passed"]) - int(pair["active_passed"])
    assert pair["change"] == {-1: "loss", 0: "same", 1: "gain"}[change]
print(len(trials), "trials verified")
PY
```

To test the proposed source change, apply [combined.patch](combined.patch)
from `main` in a separate checkout of `5e3b92c` with Python 3.12. The patch wraps long
strings across lines. Both STDIO snapshots from that patch were checked
byte for byte against the measured candidate. Keep the pinned catalogs
and green gates unchanged when testing a candidate.
