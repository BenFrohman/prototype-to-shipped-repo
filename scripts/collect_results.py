#!/usr/bin/env python3
"""Run the real verification steps and record their outputs in results/.

Produces:
  results/unit_tests.txt          - unittest output
  results/self_audit.txt/.json    - preship_audit.py on this repository
  results/demo_dirty_audit.txt/.json - preship_audit.py on a throwaway dirty repo
                                      (fake credentials assembled at runtime)
  results/verification.json       - machine-readable summary used by the launch card
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
AUDIT = ROOT / "scripts" / "preship_audit.py"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")


def run(args, cwd=ROOT):
    p = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
    return p.returncode, p.stdout


def git(cwd, *a):
    env = dict(ENV, GIT_AUTHOR_NAME="demo", GIT_AUTHOR_EMAIL="demo@example.invalid",
               GIT_COMMITTER_NAME="demo", GIT_COMMITTER_EMAIL="demo@example.invalid",
               GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
    subprocess.run(["git", "-C", str(cwd), *a], check=True, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_dirty_demo(d: Path):
    (d / "LICENSE").write_text((ROOT / "LICENSE").read_text())
    (d / "README.md").write_text("# demo\n")
    (d / ".gitignore").write_text("__pycache__/\n")
    (d / "app.py").write_text("print('demo')\n")
    git(d, "init", "-q", "-b", "main")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "init")
    # a key committed and later deleted: still present in history
    (d / "old_config.py").write_text("KEY = '" + "xai-" + "Demo" + "A1b2C3d4E5f6G7h8" + "'\n")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "add config")
    git(d, "rm", "-q", "old_config.py")
    git(d, "commit", "-q", "-m", "remove config")
    (d / "LICENSE").unlink()
    (d / "settings.py").write_text("TOKEN = '" + "ghp" + "_" + "D3m0" * 9 + "'\n")
    (d / ".env").write_text("API_KEY=replace-me\n")
    (d / ".venv" / "lib").mkdir(parents=True)
    (d / ".venv" / "lib" / "mod.py").write_text("# vendored\n")
    git(d, "add", "-A", "-f")
    git(d, "commit", "-q", "-m", "dirty state")


def main():
    RES.mkdir(exist_ok=True)
    rc_t, out_t = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
    (RES / "unit_tests.txt").write_text(re.sub(r" in \d+\.\d+s", "", out_t))  # drop timing for reproducibility
    m = re.search(r"^Ran (\d+) tests?", out_t, re.M)
    ran = int(m.group(1)) if m else 0
    fails = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", out_t))
    passed = ran - fails if rc_t == 0 or fails else (ran if rc_t == 0 else 0)
    if rc_t == 0:
        passed = ran

    # Run both report formats BEFORE writing anything into results/, so the
    # reports describe the tree as it was, not a tree dirtied by the reports.
    rc_a, out_a = run([sys.executable, str(AUDIT), "."])
    _, js_a = run([sys.executable, str(AUDIT), ".", "--json"])
    # Record a portable target (".") instead of this machine's absolute path.
    (RES / "self_audit.txt").write_text(out_a.replace(str(ROOT), "."))
    (RES / "self_audit.json").write_text(js_a.replace(json.dumps(str(ROOT)), json.dumps(".")))
    self_rep = json.loads(js_a)

    with tempfile.TemporaryDirectory(prefix="preship-demo-") as tmp:
        demo = Path(tmp) / "demo-dirty"
        demo.mkdir()
        make_dirty_demo(demo)
        rc_d, out_d = run([sys.executable, str(AUDIT), str(demo)])
        _, js_d = run([sys.executable, str(AUDIT), str(demo), "--json"])
    out_d = out_d.replace(str(demo), "./demo-dirty")
    (RES / "demo_dirty_audit.txt").write_text(out_d)
    (RES / "demo_dirty_audit.json").write_text(js_d.replace(str(demo), "./demo-dirty"))
    demo_rep = json.loads(js_d)

    summary = {
        "project": "Prototype to Shipped Repo",
        "series": "GBS PLAYBOOK 02 // SVEN",
        "tagline": "Secret-scanned, CI-ready, MIT-licensed releases from any local folder",
        "environment": {"python": platform.python_version(),
                        "git": subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()},
        "unit_tests": {"ran": ran, "passed": passed, "failed": ran - passed, "exit_code": rc_t},
        "self_audit": {"exit_code": rc_a, "clean": self_rep["clean"],
                       "checks_passed": self_rep["summary"]["checks_passed"],
                       "checks_total": self_rep["summary"]["checks_total"],
                       "fail": self_rep["summary"]["fail"], "warn": self_rep["summary"]["warn"],
                       "history_note": next((c["note"] for c in self_rep["checks"]
                                             if c["name"] == "secrets in full git history"), "")},
        "demo_dirty_audit": {"exit_code": rc_d, "fail_findings": demo_rep["summary"]["fail"],
                             "patterns_detected": sorted({f["pattern"] for f in demo_rep["findings"] if f.get("pattern")})},
        "metrics": [
            {"value": f"{passed}/{ran}", "label": "unit tests passing", "detail": "tests/test_preship_audit.py"},
            {"value": f"{self_rep['summary']['checks_passed']}/{self_rep['summary']['checks_total']}",
             "label": "self-audit checks", "detail": f"{self_rep['summary']['fail']} fail · {self_rep['summary']['warn']} warn"},
            {"value": str(demo_rep["summary"]["fail"]), "label": "issues caught in demo", "detail": "planted dirty repo"},
            {"value": "0", "label": "dependencies", "detail": "Python 3 stdlib only"},
        ],
        "footnotes": [
            "Source: results/unit_tests.txt, results/self_audit.json, results/demo_dirty_audit.json",
            "Reproduce: python3 scripts/collect_results.py && python3 scripts/render_launch_card.py",
        ],
        "license": "MIT License · Copyright (c) 2026 Benjamin Frohman",
    }
    (RES / "verification.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in ("unit_tests", "self_audit", "demo_dirty_audit")}, indent=2))
    return 0 if rc_t == 0 and rc_a == 0 and rc_d == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
