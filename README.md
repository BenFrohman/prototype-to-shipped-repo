# Prototype to Shipped Repo — GBK Playbook 02 // Kira

Turn any local folder into a secret-scanned, CI-green, MIT GitHub release in one repeatable pass.

This repository pairs a drop-in Grok Bot skill with a zero-dependency pre-ship audit CLI and a 5-card monochrome visual playbook featuring Kira (GBK).

## What's inside

| Path | Purpose |
| --- | --- |
| `skill/SKILL.md` | Drop-in Grok Bot skill: the end-to-end shipping workflow (scaffold → tests → secret scan → CI → verify → launch card → launch copy) |
| `scripts/preship_audit.py` | Standalone Python 3 audit CLI (standard library only) |
| `templates/ci-minimal.yml` | Reusable GitHub Actions CI template (tests + audit, full history) |
| `tests/test_preship_audit.py` | Automated tests: clean repo, dirty repo with planted fake secrets, history leaks, allowlist, exit codes |
| `scripts/collect_results.py` | Runs the tests and audits and records real outputs in `results/` |
| `scripts/render_launch_card.py` | Renders `results/launch_card.png` straight from `results/verification.json` |
| `scripts/render_cards.py` | Renders the 5 playbook cards (requires Pillow) |
| `cards/` | The 5-card visual playbook (1600×1050 PNG) |

## The 5 pre-ship gates

1. **Clean Tree & `.gitignore` Hygiene**
2. **Zero-Secret History & Working-Tree Scan**
3. **License & Reproducible Build/Tests**
4. **Green CI Workflow First**
5. **Proof-Backed README & Launch Card**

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

RESULTS_PLACEHOLDER

## Visual playbook

CARDS_PLACEHOLDER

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
