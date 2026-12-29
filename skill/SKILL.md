---
name: prototype-to-shipped-repo
description: Turn any local prototype folder into a secret-scanned, CI-green, MIT-licensed GitHub repository with proof-backed README and a data-backed launch card, in one repeatable pass. Use when asked to package, ship, publish, open-source, or "make a repo out of" a local folder or prototype.
---

# Prototype to Shipped Repo (GBS Playbook 02 // Sven)

A repeatable shipping flow with five pre-ship gates. A folder is only "shipped"
when every gate passes on the exact commit that will be public. Never report a
gate as passed without the command output that proves it.

## The 5 pre-ship gates

1. **Clean tree & `.gitignore` hygiene** - git repo exists, working tree committed,
   `.gitignore` ignores `.env`, caches, virtualenvs, `node_modules/`, build output.
2. **Zero-secret history & working-tree scan** - no keys (`xai-`, `sk-`, `ghp_`,
   `github_pat_`, AWS, PEM private keys) and no `.env` files in the working tree,
   the index, or any commit in history.
3. **License & reproducible build/tests** - MIT `LICENSE`, and the project's own
   build and test commands pass from a fresh checkout.
4. **Green CI workflow first** - `.github/workflows/*.yml` runs the same tests and
   the audit; it must be green before anything is announced.
5. **Proof-backed README & launch card** - every number in the README and launch
   graphic is read from a results file produced by a real run.

## Merge gate

An owner's approval to merge, push or publish ("okay, merge") never skips the
clean-room audit. CI-green alone never means ready to merge.

- Before any merge, push or publish, state whether the full clean-room audit
  passed on the exact commit being merged, pushed or published. The full audit
  covers security bugs, keys, secrets, passwords, and private or legal data.
- If the audit hasn't run, or the commit changed since it ran, run it first.
  Merge, push or publish only after an overall PASS.
- When asked about readiness, report three separate statuses: **CI**,
  **clean room**, and **owner approval**.

Commit first, then audit and check that same commit:

```bash
python3 <playbook>/scripts/preship_audit.py "$TARGET"
python3 <playbook>/scripts/preship_audit.py merge-check "$TARGET"
```

Every audit of a git repository root writes a record to
`preship-audit-record.json` inside that worktree's git metadata directory (locate it with
`git rev-parse --git-path preship-audit-record.json`). The record names the full
commit SHA and is replaced by each later audit, so a failed or partial rerun
invalidates an earlier PASS. It is never committed.

`merge-check` exits 0 only when the record is PASS for the current HEAD, the
working tree and index are clean, and the git refs haven't changed. It exits 1
when the record is missing, failed, invalid or stale, and 2 for bad usage or a
missing target. There is no bypass flag. Dirty trees, partial history scans,
shallow clones, and files the scan couldn't fully read do not produce a PASS record.

This command verifies the automated audit. It doesn't run a merge or push, and
it doesn't check CI or owner approval; its output marks those as not checked.
Run the rest of the full clean-room audit separately. The local record is a
consistency check, not protection against someone editing git metadata.

## Inputs

- `TARGET`: path to the local folder.
- `REPO_NAME`: desired GitHub repository name.
- `VISIBILITY`: `private` or `public` (default: ask; never make private work public without explicit instruction).

## Workflow

### 0. Inventory (read-only)
```bash
cd "$TARGET"
find . -path ./.git -prune -o -type f -print | sed 's|^\./||' | sort > /tmp/inventory.txt
du -sh . ; ls -la
```
Note the language/toolchain, existing tests, large files, and anything that looks
like credentials or local machine paths. Do not modify originals you were asked
to preserve; copy into a new folder instead.

### 1. Scaffold
```bash
git init -b main                      # if not already a repo
cp <playbook>/LICENSE LICENSE         # MIT, "Copyright (c) <year> <owner>"
cp <playbook>/templates/ci-minimal.yml .github/workflows/ci.yml
```
Write a `.gitignore` for the toolchain (at minimum: `.env`, `.env.*`,
`__pycache__/`, `.venv/`, `node_modules/`, `target/`). Add a `README.md` skeleton:
what it is, install, usage, tests, license.

### 2. Tests / build
Run the project's real tests (e.g. `python3 -m unittest discover -s tests -v`,
`cargo test`, `npm test`, `lake build`). Record the exact pass/fail counts from
the output. If there are no tests, add at least a smoke test of the main entry point.

### 3. Secret & artifact scan (gates 1-2)
```bash
python3 <playbook>/scripts/preship_audit.py "$TARGET"          # human report
python3 <playbook>/scripts/preship_audit.py "$TARGET" --json --output preship_audit.json
```
Exit `0` = clean, `1` = findings, `2` = bad target. Fix every FAIL:
- Secret found: remove it, replace with an environment-variable lookup, and
  **rotate the credential** - a secret that was ever committed is compromised.
- Secret only in history: rewrite history (e.g. `git filter-repo`) only with the
  owner's explicit approval, and rotate regardless.
- Tracked `.env`, `node_modules/`, `.venv/`, `target/`, `*.wasm` or binaries:
  `git rm -r --cached <path>` and add it to `.gitignore`.
- Intentional fixtures (e.g. a shipped `.wasm` build): list the glob in
  `.preshipaudit-allow` with a comment explaining why.
Re-run until the exit code is `0`. Optionally cross-check with a dedicated
scanner (`trufflehog filesystem .` / `gitleaks detect`) if installed.

### 4. Commit locally
```bash
git add -A
git status --short          # confirm nothing ignored slipped in
git commit -m "Initial release: <name>"
python3 <playbook>/scripts/preship_audit.py .   # audit the committed tree
```

### 5. CI workflow (gate 4)
Make sure `.github/workflows/ci.yml` checks out full history (`fetch-depth: 0`),
runs the tests, and runs `preship_audit.py`. Complete the merge gate above first.
Push and wait for the run **only
after the owner has approved publishing**; confirm the conclusion is `success`
from the Actions API/UI, not from assumption.

### 6. Benchmark / results capture
If the project makes performance claims, run its benchmark and write results to
a JSON file (e.g. `benchmarks/results.json`). Never hand-type numbers.

### 7. Proof-backed README & launch card (gate 5)
- README sections: overview, install, usage, **Verified results** (pasted from the
  real test/audit/benchmark output), reproducibility commands, license.
- Launch card: render from the JSON results, e.g.
  `python3 <playbook>/scripts/render_launch_card.py results/verification.json cards/launch_card.png`.
- Inspect every rendered PNG visually: no clipped or overlapping text, numbers
  match the JSON.

### 8. Launch copy (non-slop)
Write the post from facts only: what it does, one verified number, the repo link,
the license. No invented metrics, no hype adjectives, no claims the tests do not
show. Show the draft to the owner; **never post, push, or change visibility
without explicit approval.**

## Publishing boundary

Complete the [merge gate](#merge-gate) immediately before publishing.

Pushing to GitHub, creating a repository, changing visibility, cutting a release,
and posting on X are externally visible actions. Prepare everything locally,
verify all gates, then hand the owner the exact commands/drafts for approval.

## Bundled files

- `scripts/preship_audit.py` - zero-dependency audit CLI (text + `--json`).
- `templates/ci-minimal.yml` - CI template (tests + audit, full history).
- `scripts/render_launch_card.py` - renders the launch card from results JSON.
- `cards/` - the 5-card visual playbook.
