# Prototype to Shipped Repo — GBS Playbook 02 // Sven

Turn any local folder into a secret-scanned, CI-green, MIT GitHub release in one repeatable pass.

This repository pairs a drop-in Grok Bot skill with a zero-dependency pre-ship audit CLI and a 5-card monochrome visual playbook featuring Sven (GBS).

## What's inside

| Path | Purpose |
| --- | --- |
| `skill/SKILL.md` | Drop-in Grok Bot skill: the end-to-end shipping workflow (scaffold → tests → secret scan → CI → verify → launch card → launch copy) |
| `scripts/preship_audit.py` | Standalone Python 3 audit CLI (standard library only) |
| `templates/ci-minimal.yml` | Reusable GitHub Actions CI template (tests + audit, full history) |
| `tests/test_preship_audit.py` | Automated tests: clean repo, dirty repo with planted fake secrets, history leaks, allowlist, merge gate, exit codes |
| `scripts/collect_results.py` | Runs the tests and audits and records real outputs in `results/` |
| `scripts/render_launch_card.py` | Renders `results/launch_card.png` straight from `results/verification.json` |
| `scripts/render_cards.py` | Renders the 5 playbook cards (requires Pillow and numpy) |
| `CITATION.cff` | Citation metadata for this release |
| `cards/` | The 5-card visual playbook (1600×1050 PNG) |

## The 5 pre-ship gates

1. **Clean Tree & `.gitignore` Hygiene**
2. **Zero-Secret History & Working-Tree Scan**
3. **License & Reproducible Build/Tests**
4. **Green CI Workflow First**
5. **Proof-Backed README & Launch Card**

## Merge gate

An owner's approval to merge, push or publish ("okay, merge") never skips the clean-room audit. CI-green alone never means ready to merge.

- Before any merge, push or publish, state whether the full clean-room audit passed on the exact commit being merged, pushed or published. The full audit covers security bugs, keys, secrets, passwords, and private or legal data.
- If the audit hasn't run, or the commit changed since it ran, run it first. Merge, push or publish only after an overall PASS.
- When asked about readiness, report three separate statuses: **CI**, **clean room**, and **owner approval**.

Commit first, then audit and check that same commit:

```bash
python3 scripts/preship_audit.py /path/to/your-repo
python3 scripts/preship_audit.py merge-check /path/to/your-repo
```

Every audit of a git repository root writes a record to `preship-audit-record.json` inside that worktree's git metadata directory (locate it with `git rev-parse --git-path preship-audit-record.json`). The record names the full commit SHA and is replaced by each later audit, so a failed or partial rerun invalidates an earlier PASS. It is never committed.

`merge-check` exits 0 only when the record is PASS for the current HEAD, the working tree and index are clean, and the git refs haven't changed. It exits 1 when the record is missing, failed, invalid or stale, and 2 for bad usage or a missing target. There is no bypass flag. Dirty trees, partial history scans, shallow clones, and files the scan couldn't fully read do not produce a PASS record.

This command verifies the automated audit. It doesn't run a merge or push, and it doesn't check CI or owner approval; its output marks those as not checked. Run the rest of the full clean-room audit separately. The local record is a consistency check, not protection against someone editing git metadata.

## Prerequisites

- Python 3.9+ and `git`.
- `scripts/preship_audit.py`, `scripts/collect_results.py`, and the test suite use only the Python standard library.
- Re-rendering images is optional: `scripts/render_launch_card.py` needs Pillow, and `scripts/render_cards.py` needs Pillow **and numpy** (`python3 -m pip install pillow numpy`).

## Quickstart

```bash
# Audit any repository folder (human-readable report)
python3 scripts/preship_audit.py /path/to/your-repo

# Machine-readable report
python3 scripts/preship_audit.py /path/to/your-repo --json

# Options: --no-history, --allow GLOB (repeatable), --output FILE
# Intentional fixtures can also be listed in .preshipaudit-allow at the repo root

# Run the test suite
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Exit codes: `0` clean (warnings allowed), `1` one or more FAIL findings, `2` bad target.

### What the audit checks

- **Secrets** in tracked files, untracked-but-not-ignored files, and every blob in full git history (all refs): `xai-` keys, `sk-` keys, GitHub tokens (`ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`), fine-grained `github_pat_`, AWS access key IDs, Google API keys, Slack tokens, PEM private keys. Detected values are masked in the report.
- **`.env` files** tracked, untracked-and-not-ignored, or present anywhere in history (`.env.example` / `.sample` / `.template` are allowed).
- **Repo hygiene**: `LICENSE`, `README.md`, `.gitignore`, `.github/workflows/*.yml|yaml`; MIT text check; clean working tree; recommended `.gitignore` entries.
- **Heavy artifacts**: files inside `node_modules/`, `.venv/`, `target/`, `__pycache__/`, `.toolchains/` and similar; compiled binaries (`*.wasm`, `*.so`, `*.pyc`, ELF/PE/Mach-O/wasm magic); files over 5 MiB.

## Install the Grok Bot skill

Copy `skill/SKILL.md` into your Grok Bot skills directory as `prototype-to-shipped-repo/SKILL.md`, then ask: "Ship /path/to/folder using the prototype-to-shipped-repo skill."

## Verified results

All outputs below come from real local runs recorded in [`results/`](results/) by `python3 scripts/collect_results.py`.

**Unit tests** (`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`):

```
test_clean_repo_json_schema (test_preship_audit.CleanRepoTests.test_clean_repo_json_schema) ... ok
test_clean_repo_passes_text (test_preship_audit.CleanRepoTests.test_clean_repo_passes_text) ... ok
test_env_example_is_allowed (test_preship_audit.CleanRepoTests.test_env_example_is_allowed) ... ok
test_allowlist_exempts_intentional_fixture (test_preship_audit.DirtyRepoTests.test_allowlist_exempts_intentional_fixture) ... ok
test_dirty_repo_detects_every_planted_secret (test_preship_audit.DirtyRepoTests.test_dirty_repo_detects_every_planted_secret) ... ok
test_dirty_repo_detects_missing_license_env_and_artifacts (test_preship_audit.DirtyRepoTests.test_dirty_repo_detects_missing_license_env_and_artifacts) ... ok
test_dirty_repo_fails (test_preship_audit.DirtyRepoTests.test_dirty_repo_fails) ... ok
test_env_removed_from_head_still_found_in_history (test_preship_audit.DirtyRepoTests.test_env_removed_from_head_still_found_in_history) ... ok
test_ignored_local_env_only_warns (test_preship_audit.DirtyRepoTests.test_ignored_local_env_only_warns) ... ok
test_missing_ci_workflow_fails (test_preship_audit.DirtyRepoTests.test_missing_ci_workflow_fails) ... ok
test_secret_removed_from_head_still_found_in_history (test_preship_audit.DirtyRepoTests.test_secret_removed_from_head_still_found_in_history) ... ok
test_secret_values_are_never_printed (test_preship_audit.DirtyRepoTests.test_secret_values_are_never_printed) ... ok
test_untracked_unignored_env_fails (test_preship_audit.DirtyRepoTests.test_untracked_unignored_env_fails) ... ok
test_committed_secret_blocks_merge_check (test_preship_audit.MergeGateTests.test_committed_secret_blocks_merge_check) ... ok
test_failed_audit_replaces_previous_pass (test_preship_audit.MergeGateTests.test_failed_audit_replaces_previous_pass) ... ok
test_merge_check_fails_on_stale_sha (test_preship_audit.MergeGateTests.test_merge_check_fails_on_stale_sha) ... ok
test_merge_check_fails_on_uncommitted_changes (test_preship_audit.MergeGateTests.test_merge_check_fails_on_uncommitted_changes) ... ok
test_merge_check_fails_when_other_refs_change (test_preship_audit.MergeGateTests.test_merge_check_fails_when_other_refs_change) ... ok
test_merge_check_has_no_approval_bypass (test_preship_audit.MergeGateTests.test_merge_check_has_no_approval_bypass) ... ok
test_merge_check_in_linked_worktree (test_preship_audit.MergeGateTests.test_merge_check_in_linked_worktree) ... ok
test_merge_check_needs_repository_root (test_preship_audit.MergeGateTests.test_merge_check_needs_repository_root) ... ok
test_merge_check_passes_for_audited_head (test_preship_audit.MergeGateTests.test_merge_check_passes_for_audited_head) ... ok
test_merge_check_rejects_corrupt_record (test_preship_audit.MergeGateTests.test_merge_check_rejects_corrupt_record) ... ok
test_merge_check_rejects_hidden_index_changes (test_preship_audit.MergeGateTests.test_merge_check_rejects_hidden_index_changes) ... ok
test_merge_check_requires_record (test_preship_audit.MergeGateTests.test_merge_check_requires_record) ... ok
test_partial_history_audit_cannot_pass_merge_check (test_preship_audit.MergeGateTests.test_partial_history_audit_cannot_pass_merge_check) ... ok
test_bad_target_exit_2 (test_preship_audit.MiscTests.test_bad_target_exit_2) ... ok
test_duplicate_history_findings_are_reported_once (test_preship_audit.MiscTests.test_duplicate_history_findings_are_reported_once) ... ok
test_non_git_folder_warns_but_scans (test_preship_audit.MiscTests.test_non_git_folder_warns_but_scans) ... ok
test_output_creates_missing_parent_directories (test_preship_audit.MiscTests.test_output_creates_missing_parent_directories) ... ok
test_output_file_written (test_preship_audit.MiscTests.test_output_file_written) ... ok
test_shallow_clone_history_scan_warns (test_preship_audit.MiscTests.test_shallow_clone_history_scan_warns) ... ok
test_this_repository_is_clean (test_preship_audit.MiscTests.test_this_repository_is_clean) ... ok

----------------------------------------------------------------------
Ran 33 tests

OK
```

**Self-audit of this repository** (`python3 scripts/preship_audit.py .`):

```
PRE-SHIP AUDIT  .
git repository: yes   tracked files: 25   untracked (not ignored): 0
------------------------------------------------------------------------
[PASS] required files & MIT license  (1 CI workflow file(s))
[PASS] clean working tree
[PASS] .gitignore hygiene
[PASS] secrets in working tree & index  (25 file(s) scanned)
[PASS] secrets in full git history  (15 commit(s), 86 unique blob(s) scanned)
[PASS] heavy artifacts & binaries
[PASS] artifacts in git history
------------------------------------------------------------------------
RESULT: CLEAN - ready for the remaining pre-ship gates  |  7/7 checks passed, 0 fail, 0 warn
```

The history-scan counts above reflect the commit history at the time the report was recorded.

**Demo: a planted dirty repository** (fake credentials assembled at runtime, shown masked):

```
PRE-SHIP AUDIT  ./demo-dirty
git repository: yes   tracked files: 6   untracked (not ignored): 0
------------------------------------------------------------------------
[FAIL] required files & MIT license  (0 CI workflow file(s))
[PASS] clean working tree
[WARN] .gitignore hygiene
[FAIL] secrets in working tree & index  (6 file(s) scanned)
[FAIL] secrets in full git history  (4 commit(s), 8 unique blob(s) scanned)
[FAIL] heavy artifacts & binaries
[PASS] artifacts in git history
------------------------------------------------------------------------
  FAIL  LICENSE: required file missing: LICENSE
  FAIL  .github/workflows/: no CI workflow (*.yml / *.yaml) found
  WARN  .gitignore: .gitignore does not ignore .env (suggested: .env)
  WARN  .gitignore: .gitignore does not ignore virtualenvs (suggested: .venv/)
  WARN  .gitignore: .gitignore does not ignore node_modules (suggested: node_modules/)
  WARN  .gitignore: .gitignore does not ignore build output (suggested: target/)
  FAIL  .env: .env file is tracked by git
  FAIL  settings.py line 1: github-token detected in tracked file [ghp_************]
  FAIL  .env: .env file appears in git history (removing it from HEAD is not enough: rewrite history or rotate the credentials)
  FAIL  settings.py line 1: github-token detected in git history (commit 8dd0d2539516) [ghp_************]
  FAIL  old_config.py line 1: xai-api-key detected in git history (commit 7017a45f0ed7) [xai-************]
  FAIL  .venv/lib/mod.py: file inside '.venv/' is tracked
------------------------------------------------------------------------
RESULT: FINDINGS - fix before git push  |  2/7 checks passed, 8 fail, 4 warn
```

![Launch card rendered from results/verification.json](results/launch_card.png)


## Visual playbook

| Card | File |
| --- | --- |
| Cover | [`cards/card_01_cover.png`](cards/card_01_cover.png) |
| 01 / The 5 pre-ship gates | [`cards/card_02_gates.png`](cards/card_02_gates.png) |
| 02 / Secret & artifact hygiene | [`cards/card_03_secrets.png`](cards/card_03_secrets.png) |
| 03 / Green CI + real numbers | [`cards/card_04_ci_bench.png`](cards/card_04_ci_bench.png) |
| 04 / Drop-in Grok Bot skill | [`cards/card_05_quickstart.png`](cards/card_05_quickstart.png) |

![Cover](cards/card_01_cover.png)


## Reproduce everything

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
python3 scripts/preship_audit.py .
python3 scripts/collect_results.py
python3 scripts/render_launch_card.py results/verification.json results/launch_card.png
python3 scripts/render_cards.py
```

## License

MIT License — Copyright (c) 2026 Benjamin Frohman. See [LICENSE](LICENSE).
