#!/usr/bin/env python3
"""preship_audit.py - zero-dependency pre-ship audit for any repository folder.

Checks, before `git push`:
  1. tree      - git repository present, required files (LICENSE, README.md,
                 .gitignore, .github/workflows/*.yml|yaml), LICENSE is MIT,
                 clean working tree, .gitignore hygiene.
  2. secrets   - secret patterns in tracked / untracked-not-ignored files AND in
                 every blob ever committed (full git history, all refs).
                 .env-style files tracked, untracked, or anywhere in history.
  3. artifacts - heavy build/dependency directories, caches, compiled binaries
                 and large files (>5 MiB) that are tracked or would be added.

Exit code 0 = clean (warnings allowed), 1 = one or more FAIL findings,
2 = usage / target error.

Only the Python 3 standard library is used. Secret values are never printed:
findings show a masked preview (prefix + asterisks).

Intentional fixtures: list path globs (one per line, `#` comments allowed) in
`.preshipaudit-allow` at the repository root, or pass `--allow GLOB`.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.1.0"
LARGE_FILE_BYTES = 5 * 1024 * 1024
MAX_BLOB_BYTES = 20 * 1024 * 1024

# --- secret patterns -------------------------------------------------------
# Each regex is written so that its own source text does NOT match itself
# (e.g. a character class directly follows the literal prefix), which keeps
# this file clean under its own audit.
SECRET_PATTERNS = [
    ("xai-api-key", re.compile(rb"\bxai-[A-Za-z0-9]{20,}")),
    ("openai-style-sk-key", re.compile(rb"\bsk-(?:proj-|ant-|live-|svcacct-)?[A-Za-z0-9_\-]{20,}")),
    ("github-token", re.compile(rb"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}")),
    ("github-fine-grained-pat", re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("aws-access-key-id", re.compile(rb"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(rb"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("slack-token", re.compile(rb"\bxox[baprs]-[0-9A-Za-z\-]{10,}")),
    ("private-key-pem", re.compile(rb"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----")),
]

ENV_ALLOW = re.compile(r"^\.env\.(?:example|sample|template|dist)$")


def is_env_file(name: str) -> bool:
    if ENV_ALLOW.match(name):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


HEAVY_DIRS = {
    "node_modules", ".venv", "venv", "env_venv", "target", "__pycache__",
    ".toolchains", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".next", "site-packages", ".cargo-home", ".lake",
}
BINARY_EXTS = {
    ".wasm", ".so", ".dylib", ".dll", ".exe", ".o", ".a", ".pyc", ".pyo",
    ".class", ".bin", ".rlib", ".rmeta",
}
BINARY_MAGICS = [
    (b"\x00asm", "wasm module"),
    (b"\x7fELF", "ELF binary"),
    (b"MZ", "PE/DOS executable"),
    (b"\xcf\xfa\xed\xfe", "Mach-O binary"),
    (b"\xfe\xed\xfa\xcf", "Mach-O binary"),
    (b"!<arch>\n", "static library archive"),
]

GITIGNORE_RECOMMENDED = {
    ".env": [".env", ".env*", "*.env", "**/.env"],
    "python caches": ["__pycache__/", "__pycache__", "*.pyc", "*.py[cod]"],
    "virtualenvs": [".venv/", ".venv", "venv/", "venv"],
    "node_modules": ["node_modules/", "node_modules"],
    "build output": ["target/", "target", "dist/", "build/", "out/"],
}


class Audit:
    def __init__(self, root: Path, allow: list[str], scan_history: bool = True):
        self.root = root
        self.allow = list(allow)
        self.scan_history = scan_history
        self.findings: list[dict] = []
        self.checks: list[dict] = []
        self.is_git = False
        self.tracked: list[str] = []
        self.untracked: list[str] = []
        self.unscanned: list[str] = []

    # -- helpers ----------------------------------------------------------
    def git(self, *args: str, binary: bool = False):
        p = subprocess.run(["git", "-C", str(self.root), *args],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if binary:
            return p.returncode, p.stdout
        return p.returncode, p.stdout.decode("utf-8", "replace")

    def allowed(self, path: str) -> bool:
        return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(os.path.basename(path), g)
                   for g in self.allow)

    def add(self, check: str, severity: str, path: str, message: str, **extra):
        f = {"check": check, "severity": severity, "path": path, "message": message}
        f.update(extra)
        self.findings.append(f)

    def record(self, name: str, group: str, before: int, note: str = ""):
        new = self.findings[before:]
        status = "fail" if any(f["severity"] == "fail" for f in new) else (
            "warn" if any(f["severity"] == "warn" for f in new) else "pass")
        self.checks.append({"name": name, "gate": group, "status": status,
                            "findings": len(new), "note": note})

    # -- discovery --------------------------------------------------------
    def discover(self):
        rc, out = self.git("rev-parse", "--is-inside-work-tree")
        self.is_git = rc == 0 and out.strip() == "true"
        if self.is_git:
            _, out = self.git("ls-files", "-z", "--cached")
            self.tracked = sorted({p for p in out.split("\0") if p})
            _, out = self.git("ls-files", "-z", "--others", "--exclude-standard")
            self.untracked = sorted({p for p in out.split("\0") if p})
        else:
            files = []
            for dp, dns, fns in os.walk(self.root):
                dns[:] = [d for d in dns if d != ".git"]
                for fn in fns:
                    files.append(os.path.relpath(os.path.join(dp, fn), self.root))
            self.untracked = sorted(files)
        allow_file = self.root / ".preshipaudit-allow"
        if allow_file.is_file():
            for line in allow_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    self.allow.append(line)

    # -- gate 1: tree & hygiene --------------------------------------------
    def check_tree(self):
        b = len(self.findings)
        if not self.is_git:
            self.add("git-repo", "warn", ".", "not a git repository: history cannot be scanned and "
                     "tracked/ignored status is unknown; run 'git init' and commit before shipping")
        for req in ("LICENSE", "README.md", ".gitignore"):
            if not (self.root / req).is_file():
                # accept common LICENSE variants as a warning, not a pass
                alts = [a for a in ("LICENSE.md", "LICENSE.txt", "COPYING") if (self.root / a).is_file()]
                if req == "LICENSE" and alts:
                    self.add("required-files", "warn", alts[0], f"license found as {alts[0]} (LICENSE preferred)")
                else:
                    self.add("required-files", "fail", req, f"required file missing: {req}")
        wf = self.root / ".github" / "workflows"
        ymls = sorted(list(wf.glob("*.yml")) + list(wf.glob("*.yaml"))) if wf.is_dir() else []
        if not ymls:
            self.add("required-files", "fail", ".github/workflows/", "no CI workflow (*.yml / *.yaml) found")
        lic = self.root / "LICENSE"
        if lic.is_file():
            txt = lic.read_text(encoding="utf-8", errors="replace")
            if "MIT License" in txt and "Permission is hereby granted, free of charge" in txt:
                if not re.search(r"Copyright \(c\) \d{4}", txt):
                    self.add("license", "warn", "LICENSE", "MIT text present but no 'Copyright (c) <year>' line")
            else:
                self.add("license", "warn", "LICENSE", "LICENSE is not recognized as the MIT License")
        self.record("required files & MIT license", "tree", b,
                    f"{len(ymls)} CI workflow file(s)")

        b = len(self.findings)
        if self.is_git:
            _, out = self.git("status", "--porcelain")
            dirty = [l for l in out.splitlines() if l.strip()]
            if dirty:
                self.add("clean-tree", "warn", ".", f"working tree has {len(dirty)} uncommitted change(s); "
                         "commit or discard before the final audit so the audited tree is the shipped tree")
            rc, _ = self.git("rev-parse", "--verify", "HEAD")
            if rc != 0:
                self.add("clean-tree", "warn", ".", "repository has no commits yet")
        self.record("clean working tree", "tree", b)

        b = len(self.findings)
        gi = self.root / ".gitignore"
        if gi.is_file():
            lines = {l.strip() for l in gi.read_text(encoding="utf-8", errors="replace").splitlines()}
            lines |= {l.lstrip("/") for l in lines}
            for label, pats in GITIGNORE_RECOMMENDED.items():
                if not any(p in lines for p in pats):
                    self.add("gitignore-hygiene", "warn", ".gitignore",
                             f".gitignore does not ignore {label} (suggested: {pats[0]})")
        self.record(".gitignore hygiene", "tree", b)

    # -- gate 2: secrets ---------------------------------------------------
    def scan_bytes(self, data: bytes, path: str, where: str, commit: str | None = None):
        if self.allowed(path):
            return
        for name, rx in SECRET_PATTERNS:
            for m in rx.finditer(data):
                line = data.count(b"\n", 0, m.start()) + 1
                tok = m.group(0)
                preview = tok[:4].decode("latin-1") + "*" * min(12, max(4, len(tok) - 4))
                extra = {"pattern": name, "line": line, "location": where, "preview": preview}
                if commit:
                    extra["commit"] = commit[:12]
                self.add("secret-pattern", "fail", path,
                         f"{name} detected in {where}" + (f" (commit {commit[:12]})" if commit else ""),
                         **extra)

    def check_secrets_worktree(self):
        b = len(self.findings)
        files = sorted(set(self.tracked) | set(self.untracked))
        scanned = 0
        for rel in files:
            p = self.root / rel
            if p.is_symlink() or not p.is_file():
                continue
            if is_env_file(p.name) and not self.allowed(rel):
                tracked = rel in self.tracked
                self.add("env-file", "fail", rel,
                         ".env file is tracked by git" if tracked else
                         ".env file is present and NOT ignored (would be committed by 'git add .')",
                         location="index" if tracked else "working tree")
            try:
                if p.stat().st_size > MAX_BLOB_BYTES:
                    self.unscanned.append(rel)
                    continue
                data = p.read_bytes()
            except OSError:
                self.unscanned.append(rel)
                continue
            scanned += 1
            self.scan_bytes(data, rel, "tracked file" if rel in self.tracked else "working tree")
        # ignored .env files: fine for git, but worth a warning
        for dp, dns, fns in os.walk(self.root):
            dns[:] = [d for d in dns if d not in (".git", "node_modules", ".venv", "target")]
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), self.root)
                if is_env_file(fn) and rel not in files and not self.allowed(rel):
                    self.add("env-file", "warn", rel, ".env file present but ignored by git (keep it that way)")
        self.record("secrets in working tree & index", "secrets", b, f"{scanned} file(s) scanned")

    def check_secrets_history(self):
        b = len(self.findings)
        note = ""
        if not self.is_git or not self.scan_history:
            note = "skipped (no git history)" if not self.is_git else "skipped (--no-history)"
            self.record("secrets in full git history", "secrets", b, note)
            return
        rc, shallow = self.git("rev-parse", "--is-shallow-repository")
        is_shallow = rc == 0 and shallow.strip() == "true"
        if is_shallow:
            self.add("shallow-history", "warn", ".git", "shallow clone: git history is truncated, so the "
                     "history scan only covers the commits present locally; run 'git fetch --unshallow' "
                     "(or check out with fetch-depth: 0) and re-run for a full history scan")
        rc, out = self.git("rev-list", "--all")
        commits = out.split()
        seen_blobs: dict[str, str] = {}
        hist_paths: set[str] = set()
        for c in commits:
            rc, tree = self.git("ls-tree", "-r", "-z", c)
            for entry in tree.split("\0"):
                if not entry:
                    continue
                meta, _, path = entry.partition("\t")
                parts = meta.split()
                if len(parts) < 3 or parts[1] != "blob":
                    continue
                sha = parts[2]
                hist_paths.add(path)
                seen_blobs.setdefault(sha, (path, c))
        env_hist = sorted(p for p in hist_paths if is_env_file(os.path.basename(p)))
        for p in env_hist:
            if not self.allowed(p):
                self.add("env-file", "fail", p, ".env file appears in git history (removing it from HEAD "
                         "is not enough: rewrite history or rotate the credentials)", location="git history")
        for sha, (path, c) in seen_blobs.items():
            rc, size_s = self.git("cat-file", "-s", sha)
            try:
                if int(size_s.strip()) > MAX_BLOB_BYTES:
                    self.unscanned.append(path)
                    continue
            except ValueError:
                self.unscanned.append(path)
                continue
            rc, data = self.git("cat-file", "blob", sha, binary=True)
            if rc != 0:
                self.unscanned.append(path)
            self.scan_bytes(data, path, "git history", commit=c)
        # de-duplicate identical history findings
        uniq, keys = [], set()
        for f in self.findings:
            k = json.dumps({x: f.get(x) for x in ("check", "path", "pattern", "preview", "message")}, sort_keys=True)
            if f.get("location") == "git history" and k in keys:
                continue
            keys.add(k)
            uniq.append(f)
        self.findings = uniq
        note = f"{len(commits)} commit(s), {len(seen_blobs)} unique blob(s) scanned"
        if is_shallow:
            note += "; SHALLOW clone - history truncated, scan incomplete"
        self.record("secrets in full git history", "secrets", b, note)

    # -- gate 3: artifacts -------------------------------------------------
    def check_artifacts(self):
        b = len(self.findings)
        current = sorted(set(self.tracked) | set(self.untracked))
        for rel in current:
            if self.allowed(rel):
                continue
            parts = Path(rel).parts
            heavy = next((d for d in parts[:-1] if d in HEAVY_DIRS), None)
            tracked = rel in self.tracked or not self.is_git
            state = "tracked" if rel in self.tracked else ("untracked and not ignored" if self.is_git else "present")
            if heavy:
                self.add("heavy-artifact", "fail", rel, f"file inside '{heavy}/' is {state}")
                continue
            p = self.root / rel
            ext = p.suffix.lower()
            if ext in BINARY_EXTS:
                self.add("binary-artifact", "fail", rel, f"compiled/binary artifact ({ext}) is {state}")
                continue
            if p.is_file() and not p.is_symlink():
                try:
                    size = p.stat().st_size
                    with open(p, "rb") as fh:
                        head = fh.read(8)
                except OSError:
                    continue
                magic = next((label for sig, label in BINARY_MAGICS if head.startswith(sig)), None)
                if magic:
                    self.add("binary-artifact", "fail", rel, f"{magic} is {state}")
                elif size > LARGE_FILE_BYTES:
                    self.add("large-file", "fail", rel, f"large file ({size / 1048576:.1f} MiB) is {state}")
        # heavy dirs present on disk but ignored: informational warning
        for d in sorted(HEAVY_DIRS):
            if (self.root / d).is_dir() and self.is_git and not any(
                    r == d or r.startswith(d + "/") for r in current):
                self.add("heavy-artifact", "warn", d + "/", f"'{d}/' exists locally and is ignored (good) - "
                         "never force-add it")
        self.record("heavy artifacts & binaries", "artifacts", b)

        b = len(self.findings)
        if self.is_git and self.scan_history:
            rc, out = self.git("rev-list", "--all")
            hist = set()
            for c in out.split():
                _, tree = self.git("ls-tree", "-r", "-z", "--name-only", c)
                hist.update(x for x in tree.split("\0") if x)
            cur = set(current)
            gone = sorted(p for p in hist - cur if not self.allowed(p))
            flagged = set()
            for rel in gone:
                parts = Path(rel).parts
                heavy = next((d for d in parts[:-1] if d in HEAVY_DIRS), None)
                if heavy and heavy not in flagged:
                    flagged.add(heavy)
                    self.add("heavy-artifact", "warn", rel, f"'{heavy}/' was committed in history "
                             "(still in the clone size)")
                elif Path(rel).suffix.lower() in BINARY_EXTS:
                    self.add("binary-artifact", "warn", rel, "binary artifact present in git history")
        self.record("artifacts in git history", "artifacts", b)

    def run(self) -> dict:
        self.discover()
        self.check_tree()
        self.check_secrets_worktree()
        self.check_secrets_history()
        self.check_artifacts()
        fails = sum(1 for f in self.findings if f["severity"] == "fail")
        warns = sum(1 for f in self.findings if f["severity"] == "warn")
        return {
            "tool": "preship_audit",
            "version": VERSION,
            "target": str(self.root),
            "git_repository": self.is_git,
            "tracked_files": len(self.tracked),
            "untracked_not_ignored_files": len(self.untracked),
            "checks": self.checks,
            "findings": self.findings,
            "summary": {"fail": fails, "warn": warns,
                        "checks_passed": sum(1 for c in self.checks if c["status"] == "pass"),
                        "checks_total": len(self.checks)},
            "clean": fails == 0,
            "exit_code": 0 if fails == 0 else 1,
        }


def render_text(rep: dict) -> str:
    out = []
    out.append(f"PRE-SHIP AUDIT  {rep['target']}")
    out.append(f"git repository: {'yes' if rep['git_repository'] else 'no'}   "
               f"tracked files: {rep['tracked_files']}   "
               f"untracked (not ignored): {rep['untracked_not_ignored_files']}")
    out.append("-" * 72)
    for c in rep["checks"]:
        tag = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
        note = f"  ({c['note']})" if c["note"] else ""
        out.append(f"[{tag}] {c['name']}{note}")
    if rep["findings"]:
        out.append("-" * 72)
        for f in rep["findings"]:
            loc = f" line {f['line']}" if "line" in f else ""
            prev = f" [{f['preview']}]" if "preview" in f else ""
            out.append(f"  {f['severity'].upper():4}  {f['path']}{loc}: {f['message']}{prev}")
    s = rep["summary"]
    out.append("-" * 72)
    verdict = "CLEAN - ready for the remaining pre-ship gates" if rep["clean"] else "FINDINGS - fix before git push"
    out.append(f"RESULT: {verdict}  |  {s['checks_passed']}/{s['checks_total']} checks passed, "
               f"{s['fail']} fail, {s['warn']} warn")
    return "\n".join(out)


def _git(root: Path, *args: str):
    p = subprocess.run(["git", "-C", str(root), *args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def _gate_location(root: Path):
    """Return the record path inside git metadata, or None for non-root/non-git targets."""
    rc, top = _git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not top.strip() or Path(top.strip()).resolve() != root.resolve():
        return None
    rc, p = _git(root, "rev-parse", "--git-path", "preship-audit-record.json")
    if rc != 0 or not p.strip():
        return None
    path = Path(p.rstrip("\n"))
    return path if path.is_absolute() else root / path


def _gate_state(root: Path) -> dict:
    reasons = []
    rc, head = _git(root, "rev-parse", "--verify", "HEAD^{commit}")
    head = head.strip() if rc == 0 else ""
    if not head:
        reasons.append("no commit at HEAD")
    rc, status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                      "--ignore-submodules=none")
    if rc != 0:
        reasons.append("could not read git status")
    elif status:
        reasons.append("working tree or index has uncommitted changes")
    rc, shallow = _git(root, "rev-parse", "--is-shallow-repository")
    if rc != 0 or shallow.strip() != "false":
        reasons.append("full git history is unavailable (shallow clone or git error)")
    rc, index = _git(root, "ls-files", "-v", "-z")
    if rc != 0:
        reasons.append("could not read the git index")
    else:
        for entry in index.split("\0"):
            if not entry:
                continue
            flag = entry[0]
            if flag.islower() or flag == "S":
                reasons.append("index has assume-unchanged or skip-worktree files that can hide changes")
                break
    rc, refs = _git(root, "for-each-ref", "--format=%(refname) %(objectname)")
    if rc != 0:
        reasons.append("could not read git refs")
    return {"commit": head,
            "refs_sha256": hashlib.sha256(refs.encode("utf-8", "surrogateescape")).hexdigest(),
            "reasons": reasons}


def _write_gate_record(path: Path, data: dict):
    fd, tmp = tempfile.mkstemp(prefix=".preship-audit-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def merge_check(argv) -> int:
    ap = argparse.ArgumentParser(
        prog="preship_audit.py merge-check",
        description="Fail unless a full PASS audit record exists for the current clean HEAD.")
    ap.add_argument("target", nargs="?", default=".", help="repository root (default: .)")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    args = ap.parse_args(argv)
    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"preship_audit: target is not a directory: {args.target}", file=sys.stderr)
        return 2

    reasons = []
    head = None
    audited = None
    path = _gate_location(root)
    if path is None:
        reasons.append("target is not the root of a git repository")
    else:
        state = _gate_state(root)
        head = state["commit"] or None
        reasons.extend(state["reasons"])
        try:
            if path.is_symlink():
                raise ValueError("record is a symbolic link")
            rec = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rec, dict):
                raise ValueError("record is not a JSON object")
        except FileNotFoundError:
            rec = None
            reasons.append("no audit record; run the full audit first")
        except (OSError, ValueError) as e:
            rec = None
            reasons.append(f"audit record is unreadable or invalid ({type(e).__name__}); run the full audit again")
        if rec is not None:
            audited = rec.get("commit")
            if (rec.get("tool") != "preship_audit" or rec.get("schema") != 1
                    or rec.get("version") != VERSION):
                reasons.append("audit record was not written by this version of preship_audit")
            if rec.get("status") != "PASS":
                reasons.append("latest audit did not record a full PASS")
                prior = rec.get("reasons")
                if isinstance(prior, list):
                    reasons.extend(str(x) for x in prior if str(x) not in reasons)
            if rec.get("history_scanned") is not True or rec.get("fail") != 0 or isinstance(rec.get("fail"), bool):
                reasons.append("audit record does not show a successful full-history scan")
            if not head or audited != head:
                reasons.append(f"stale audit: recorded commit {audited}, current HEAD {head}")
            elif rec.get("refs_sha256") != state["refs_sha256"]:
                reasons.append("git refs changed since the audit")

    reasons = list(dict.fromkeys(reasons))
    ok = not reasons
    clean = f"PASS - automated audit recorded for {head}" if ok else "FAIL - " + "; ".join(reasons)
    result = {
        "tool": "preship_audit",
        "commit": head,
        "audited_commit": audited,
        "ci": "NOT CHECKED - verify CI separately for this commit",
        "clean_room_automated_audit": clean,
        "owner_approval": "NOT CHECKED - confirm separately; approval never skips the audit",
        "status": "PASS" if ok else "FAIL",
        "reasons": reasons,
        "exit_code": 0 if ok else 1,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"CI: {result['ci']}")
        print(f"Clean room: {clean}")
        print(f"Owner approval: {result['owner_approval']}")
        print(f"MERGE CHECK: {result['status']}")
        if ok:
            print("This covers the automated preship_audit only; the full clean-room audit still applies.")
        else:
            print("Do not merge, push or publish. Run the full audit on the committed HEAD.")
    return result["exit_code"]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "merge-check":
        return merge_check(argv[1:])
    ap = argparse.ArgumentParser(description="Pre-ship audit: secrets, history, hygiene, artifacts. "
                                 "Use 'merge-check [TARGET]' to verify the audit record for HEAD.")
    ap.add_argument("target", nargs="?", default=".", help="repository directory (default: .)")
    ap.add_argument("--json", action="store_true", help="emit a JSON report instead of text")
    ap.add_argument("--no-history", action="store_true", help="skip the full git history scan")
    ap.add_argument("--allow", action="append", default=[], metavar="GLOB",
                    help="path glob to exempt (repeatable); also read from .preshipaudit-allow")
    ap.add_argument("--output", metavar="FILE", help="also write the report to FILE")
    ap.add_argument("--version", action="version", version=f"preship_audit {VERSION}")
    args = ap.parse_args(argv)
    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"preship_audit: target is not a directory: {args.target}", file=sys.stderr)
        return 2
    record_path = _gate_location(root)
    before = _gate_state(root) if record_path is not None else None
    if record_path is not None:
        # Invalidate any earlier PASS before starting, including if this run is interrupted.
        try:
            _write_gate_record(record_path, {
                "tool": "preship_audit", "schema": 1, "version": VERSION,
                "status": "FAIL", "commit": before["commit"],
                "reasons": ["audit did not finish"], "history_scanned": False,
                "fail": None,
            })
        except OSError as e:
            print(f"preship_audit: could not write audit record ({e.strerror}); "
                  "do not merge or publish using this audit", file=sys.stderr)
            return 2
    audit = Audit(root, args.allow, scan_history=not args.no_history)
    rep = audit.run()
    text = json.dumps(rep, indent=2) if args.json else render_text(rep)
    print(text)
    if args.output:
        out_path = Path(args.output)
        if out_path.parent and not out_path.parent.exists():
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    if record_path is not None:
        after = _gate_state(root)
        reasons = list(before["reasons"]) + list(after["reasons"])
        if (before["commit"], before["refs_sha256"]) != (after["commit"], after["refs_sha256"]):
            reasons.append("repository changed during the audit")
        if args.no_history:
            reasons.append("history scan was skipped (--no-history)")
        if rep["exit_code"] != 0:
            reasons.append(f"audit found {rep['summary']['fail']} FAIL finding(s)")
        if audit.unscanned:
            reasons.append(f"{len(set(audit.unscanned))} file path(s) were too large or unreadable "
                           "and were not fully scanned")
        reasons = list(dict.fromkeys(reasons))
        try:
            _write_gate_record(record_path, {
                "tool": "preship_audit", "schema": 1, "version": VERSION,
                "status": "FAIL" if reasons else "PASS",
                "commit": before["commit"],
                "refs_sha256": before["refs_sha256"],
                "history_scanned": not args.no_history,
                "fail": rep["summary"]["fail"],
                "reasons": reasons,
            })
        except OSError as e:
            print(f"preship_audit: could not write audit record ({e.strerror})", file=sys.stderr)
            return 2
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
