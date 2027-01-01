---
name: toss-commit-changes
description: Stage, commit, amend, or consolidate changes in tossinvest-mcp. Use for commit requests, message drafting, and compliance checks. Review unpushed commits for related work before creating a new commit.
---

# Toss Commit Changes

## Choose the commit

For a review, staging-only request, or message draft, stay within that
scope. When committing, honor any explicit request for a separate commit
or a specific grouping. Inspect both the working tree and the index.

```bash
git status --short --branch
git diff --name-status
git diff --cached --name-status
git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}'
```

When an upstream exists, inspect the whole unpushed range. Read candidate
messages and diffs, including intervening commits.

```bash
git log --reverse --format='%h %s%n%b' --stat '@{upstream}..HEAD'
```

Use `git show "$target"` to inspect a possible match by commit ID.
Prefer folding a change into an unpushed commit when both serve one
purpose, can be reviewed and reverted together, and leave a valid result
at each commit. A correction, missing test, or documentation for the
same feature often belongs with it. File overlap alone is insufficient.
Keep distinct fixes, evaluation tooling, measured evidence, and production
adoption separate when they need independent review or rollback.
Split mixed work by intent. Leave unrelated history alone.

## Protect the existing history

Before rewriting, verify the target and all affected descendants are
unpublished and within `@{upstream}..HEAD`. Refresh stale tracking data
when needed. Check `git branch --remotes --contains "$target"` and
inspect the affected range for shared, signed, tagged, merge, or pinned
baseline commits. Keep those intact. Never push as part of consolidation.

Check for affected hashes in reports and approval gates. Preserve the
original evidence and verify any updated references against it. If the
upstream is missing, publication is uncertain, or a rewrite would lose
intent, evidence, or independent rollback, create a separate commit.

## Apply the decision

Stage only the intended paths or hunks. Review `git diff --cached` and
run `git diff --cached --check`. Preserve unrelated staged, unstaged,
and untracked work. Use an isolated worktree when needed. Before a
rewrite, save the original tip on a uniquely named local backup branch,
record the target's original parent as `base`, and capture the intended
tree with `expected=$(git write-tree)`.

- For a matching HEAD, amend with `git commit --amend`. Keep the message
  with `--no-edit` only if it still describes the combined change.
- For an earlier match, make a compliant local commit, then run
  `git rebase -i --no-autosquash --no-update-refs "$base"` with a
  controlled sequence editor. Move only the new commit immediately
  after its target and use `fixup` or `squash`. Preserve intervening
  commits and their order. If the change depends on a later commit
  or conflicts cannot be resolved safely, abort the rebase and keep
  the new commit separate.

## Commit messages

- Allowed types: `feat`, `fix`, `chore`, `docs`, `test`, `refactor`, `ci`.
- Title format: `<type>: <summary>` or `<type>(scope): <summary>`.
- Title length: 50 characters or fewer.
- Body required after one blank line.
- Body lines: 72 characters or fewer.
- English only unless the user explicitly requests translation.

Let the local `commit-msg` hook run if configured. Never bypass it with
`--no-verify`. If the hook fails, fix the message and retry.

## Verify the result

For a rewrite, run `git diff --exit-code "$expected" HEAD`. Investigate
any difference and verify intentional reference updates. Inspect the
rewritten sequence and run focused checks. Validate from the unchanged
parent through HEAD. For a separate commit set `base=HEAD^`.

```bash
uv run --locked python scripts/check_commit_messages.py --range "$base..HEAD"
git status --short --branch
git show --stat --oneline --no-renames HEAD
```

Report which changes were folded or kept separate and why. Include
the resulting hashes and titles, verification, and any backup branch.

## Message Examples

```text
ci: enforce commit message rules

Add a shared validator, local commit-msg hook, and CI check so
repository commit messages follow the documented format.
```

```text
chore: bump tossinvest sdk

Pin tossinvest-openapi to the v1.0.2 release tag.

Align read-only MCP tool schemas with SDK enums and defaults.
```
