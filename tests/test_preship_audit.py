#!/usr/bin/env python3
"""Automated tests for scripts/preship_audit.py.

Every fake credential used here is assembled at runtime from fragments, so no
secret-shaped literal is ever stored in this repository.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AUDIT = REPO / "scripts" / "preship_audit.py"

MIT = """MIT License

Copyright (c) 2026 Benjamin Frohman

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

GITIGNORE = "__pycache__/\n*.pyc\n.venv/\nnode_modules/\ntarget/\n.env\n.env.*\n!.env.example\n"
CI = "name: CI\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"

FAKE = {
    "xai": "xai-" + "T3st" + "Q9w8E7r6T5y4U3i2",
    "sk": "sk-" + "proj-" + "Zx9" * 8,
    "ghp": "ghp" + "_" + "Ab1" * 12,
    "pat": "github" + "_pat_" + "Cd2" * 14,
    "aws": "AKI" + "A" + "ABCDEFGHIJKLMNOP",
    "pem": "-----BEGIN " + "RSA PRIVATE KEY" + "-----",
}


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid")
    subprocess.run(["git", "-C", str(cwd), *args], check=True, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_audit(target, *extra):
    p = subprocess.run([sys.executable, str(AUDIT), str(target), *extra],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout, p.stderr


def run_json(target, *extra):
    rc, out, err = run_audit(target, "--json", *extra)
    return rc, json.loads(out)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="preship-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def clean_repo(self, commit=True):
        r = self.tmp / "clean"
        (r / ".github" / "workflows").mkdir(parents=True)
        (r / "LICENSE").write_text(MIT)
        (r / "README.md").write_text("# Clean\n")
        (r / ".gitignore").write_text(GITIGNORE)
        (r / ".github" / "workflows" / "ci.yml").write_text(CI)
        (r / "main.py").write_text("print('hello')\n")
        (r / ".env.example").write_text("API_KEY=\n")
        git(r, "init", "-q", "-b", "main")
        if commit:
            git(r, "add", "-A")
            git(r, "commit", "-q", "-m", "clean")
        return r


class CleanRepoTests(Base):
    def test_clean_repo_passes_text(self):
        r = self.clean_repo()
        rc, out, _ = run_audit(r)
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT: CLEAN", out)
        self.assertNotIn("[FAIL]", out)

    def test_clean_repo_json_schema(self):
        r = self.clean_repo()
        rc, rep = run_json(r)
        self.assertEqual(rc, 0)
        self.assertTrue(rep["clean"])
        self.assertEqual(rep["exit_code"], 0)
        self.assertEqual(rep["summary"]["fail"], 0)
        self.assertEqual(rep["summary"]["checks_total"], 7)
        self.assertTrue(rep["git_repository"])

    def test_env_example_is_allowed(self):
        r = self.clean_repo()
        rc, rep = run_json(r)
        self.assertFalse([f for f in rep["findings"] if f["check"] == "env-file"])


class DirtyRepoTests(Base):
    def dirty_repo(self):
        r = self.clean_repo()
        (r / "LICENSE").unlink()
        git(r, "rm", "-q", "--cached", "LICENSE")
        (r / "config.py").write_text(
            "XAI = '" + FAKE["xai"] + "'\nOPENAI = '" + FAKE["sk"] + "'\nGH = '" + FAKE["ghp"] + "'\n")
        (r / "deploy.txt").write_text("pat=" + FAKE["pat"] + "\naws=" + FAKE["aws"] + "\n")
        (r / "key.pem").write_text(FAKE["pem"] + "\nZmFrZQ==\n")
        (r / ".env").write_text("TOKEN=placeholder\n")
        (r / ".venv" / "lib").mkdir(parents=True)
        (r / ".venv" / "lib" / "site.py").write_text("# vendored\n")
        (r / "node_modules").mkdir()
        (r / "node_modules" / "index.js").write_text("module.exports = 1\n")
        (r / "module.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
        git(r, "add", "-A", "-f")
        git(r, "commit", "-q", "-m", "dirty")
        return r

    def test_dirty_repo_fails(self):
        r = self.dirty_repo()
        rc, out, _ = run_audit(r)
        self.assertEqual(rc, 1, out)
        self.assertIn("RESULT: FINDINGS", out)

    def test_dirty_repo_detects_every_planted_secret(self):
        r = self.dirty_repo()
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        pats = {f.get("pattern") for f in rep["findings"] if f["check"] == "secret-pattern"}
        for expected in ("xai-api-key", "openai-style-sk-key", "github-token",
                         "github-fine-grained-pat", "aws-access-key-id", "private-key-pem"):
            self.assertIn(expected, pats)

    def test_dirty_repo_detects_missing_license_env_and_artifacts(self):
        r = self.dirty_repo()
        _, rep = run_json(r)
        msgs = [(f["check"], f["path"]) for f in rep["findings"] if f["severity"] == "fail"]
        self.assertIn(("required-files", "LICENSE"), msgs)
        self.assertIn(("env-file", ".env"), msgs)
        self.assertTrue(any(c == "heavy-artifact" and p.startswith(".venv/") for c, p in msgs))
        self.assertTrue(any(c == "heavy-artifact" and p.startswith("node_modules/") for c, p in msgs))
        self.assertIn(("binary-artifact", "module.wasm"), msgs)

    def test_secret_values_are_never_printed(self):
        r = self.dirty_repo()
        _, out, _ = run_audit(r)
        _, jout, _ = run_audit(r, "--json")
        for v in FAKE.values():
            if v.startswith("-----"):
                continue
            self.assertNotIn(v, out)
            self.assertNotIn(v, jout)

    def test_secret_removed_from_head_still_found_in_history(self):
        r = self.clean_repo()
        (r / "leak.py").write_text("KEY = '" + FAKE["xai"] + "'\n")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "oops")
        (r / "leak.py").unlink()
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "remove leak")
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        hist = [f for f in rep["findings"] if f.get("location") == "git history"]
        self.assertTrue(hist, rep["findings"])
        rc2, rep2 = run_json(r, "--no-history")
        self.assertEqual(rc2, 0, rep2)

    def test_env_removed_from_head_still_found_in_history(self):
        r = self.clean_repo()
        (r / ".env").write_text("A=1\n")
        git(r, "add", "-f", ".env")
        git(r, "commit", "-q", "-m", "add env")
        git(r, "rm", "-q", ".env")
        git(r, "commit", "-q", "-m", "rm env")
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        self.assertTrue(any(f["check"] == "env-file" and f.get("location") == "git history"
                            for f in rep["findings"]))

    def test_untracked_unignored_env_fails(self):
        r = self.clean_repo()
        (r / ".gitignore").write_text("__pycache__/\n")
        git(r, "commit", "-q", "-am", "loosen ignore")
        (r / ".env").write_text("A=1\n")
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        self.assertTrue(any(f["check"] == "env-file" and f["severity"] == "fail" for f in rep["findings"]))

    def test_ignored_local_env_only_warns(self):
        r = self.clean_repo()
        (r / ".env").write_text("A=1\n")
        rc, rep = run_json(r)
        self.assertEqual(rc, 0)
        self.assertTrue(any(f["check"] == "env-file" and f["severity"] == "warn" for f in rep["findings"]))

    def test_missing_ci_workflow_fails(self):
        r = self.clean_repo()
        shutil.rmtree(r / ".github")
        git(r, "commit", "-q", "-am", "drop ci")
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        self.assertTrue(any(f["path"] == ".github/workflows/" for f in rep["findings"]))

    def test_allowlist_exempts_intentional_fixture(self):
        r = self.clean_repo()
        (r / "fixtures").mkdir()
        (r / "fixtures" / "demo.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "fixture")
        rc, _ = run_json(r)
        self.assertEqual(rc, 1)
        rc, _ = run_json(r, "--allow", "fixtures/*")
        self.assertEqual(rc, 0)
        (r / ".preshipaudit-allow").write_text("# intentional test fixture\nfixtures/*\n")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "allow")
        rc, _ = run_json(r)
        self.assertEqual(rc, 0)


class MiscTests(Base):
    def test_non_git_folder_warns_but_scans(self):
        d = self.tmp / "plain"
        d.mkdir()
        (d / "a.txt").write_text("K=" + FAKE["ghp"] + "\n")
        rc, rep = run_json(d)
        self.assertEqual(rc, 1)
        self.assertFalse(rep["git_repository"])
        self.assertTrue(any(f.get("pattern") == "github-token" for f in rep["findings"]))

    def test_bad_target_exit_2(self):
        rc, _, err = run_audit(self.tmp / "does-not-exist")
        self.assertEqual(rc, 2)

    def test_output_file_written(self):
        r = self.clean_repo()
        out = self.tmp / "report.json"
        rc, _ = run_json(r, "--output", str(out))
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out.read_text())["clean"])

    def test_output_creates_missing_parent_directories(self):
        r = self.clean_repo()
        out = self.tmp / "new" / "nested" / "report.json"
        self.assertFalse(out.parent.exists())
        rc, _ = run_json(r, "--output", str(out))
        self.assertEqual(rc, 0)
        self.assertTrue(out.is_file())
        self.assertTrue(json.loads(out.read_text())["clean"])

    def test_shallow_clone_history_scan_warns(self):
        src = self.clean_repo()
        (src / "more.txt").write_text("more\n")
        git(src, "add", "-A")
        git(src, "commit", "-q", "-m", "second")
        shallow = self.tmp / "shallow"
        git(self.tmp, "clone", "-q", "--depth", "1", src.resolve().as_uri(), str(shallow))
        rc, flag, _ = (lambda p: (p.returncode, p.stdout.strip(), p.stderr))(
            subprocess.run(["git", "-C", str(shallow), "rev-parse", "--is-shallow-repository"],
                           stdout=subprocess.PIPE, text=True))
        self.assertEqual(flag, "true")
        rc, rep = run_json(shallow)
        hist = next(c for c in rep["checks"] if c["name"] == "secrets in full git history")
        self.assertEqual(hist["status"], "warn", rep)
        self.assertIn("SHALLOW", hist["note"])
        self.assertTrue(any(f["check"] == "shallow-history" and f["severity"] == "warn"
                            for f in rep["findings"]), rep["findings"])
        # warnings do not fail the audit, but the history check is no longer a silent PASS
        self.assertEqual(rc, 0)
        # the full clone stays a clean PASS
        rc, rep = run_json(src)
        hist = next(c for c in rep["checks"] if c["name"] == "secrets in full git history")
        self.assertEqual(hist["status"], "pass")

    def test_duplicate_history_findings_are_reported_once(self):
        r = self.clean_repo()
        (r / "leak.py").write_text("A = '" + FAKE["xai"] + "'\nB = '" + FAKE["xai"] + "'\n")
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "leak twice")
        (r / "leak.py").unlink()
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "remove leak")
        rc, rep = run_json(r)
        self.assertEqual(rc, 1)
        hist = [f for f in rep["findings"]
                if f.get("location") == "git history" and f.get("pattern") == "xai-api-key"]
        self.assertEqual(len(hist), 1, hist)

    def test_this_repository_is_clean(self):
        rc, out, _ = run_audit(REPO)
        self.assertEqual(rc, 0, out)


class MergeGateTests(Base):
    def check(self, r):
        p = subprocess.run([sys.executable, str(AUDIT), "merge-check", str(r), "--json"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return p.returncode, json.loads(p.stdout)

    def record_path(self, r):
        p = subprocess.run(["git", "-C", str(r), "rev-parse", "--git-path", "preship-audit-record.json"],
                           check=True, stdout=subprocess.PIPE, text=True)
        path = Path(p.stdout.strip())
        return path if path.is_absolute() else r / path

    def head(self, r):
        return subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], check=True,
                              stdout=subprocess.PIPE, text=True).stdout.strip()

    def commit(self, r, message="change"):
        git(r, "add", "-A")
        git(r, "commit", "-q", "--allow-empty", "-m", message)

    def test_merge_check_requires_record(self):
        r = self.clean_repo()
        rc, res = self.check(r)
        self.assertEqual(rc, 1)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("no audit record", " ".join(res["reasons"]))

    def test_merge_check_passes_for_audited_head(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        rec = json.loads(self.record_path(r).read_text())
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["commit"], self.head(r))
        rc, res = self.check(r)
        self.assertEqual(rc, 0, res)
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["ci"].startswith("NOT CHECKED"))
        self.assertTrue(res["owner_approval"].startswith("NOT CHECKED"))

    def test_merge_check_fails_on_stale_sha(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        old = self.head(r)
        self.commit(r)
        rc, res = self.check(r)
        self.assertEqual(rc, 1)
        self.assertEqual(res["audited_commit"], old)
        self.assertIn("stale audit", " ".join(res["reasons"]))
        self.assertEqual(run_audit(r)[0], 0)
        self.assertEqual(self.check(r)[0], 0)

    def test_merge_check_fails_on_uncommitted_changes(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        (r / "main.py").write_text("print('changed')\n")
        self.assertEqual(self.check(r)[0], 1)
        git(r, "add", "main.py")
        self.assertEqual(self.check(r)[0], 1)
        git(r, "reset", "-q", "--hard", "HEAD")
        self.assertEqual(self.check(r)[0], 0)
        (r / "new.txt").write_text("untracked\n")
        self.assertEqual(self.check(r)[0], 1)
        # Auditing a dirty tree does not create a PASS record.
        self.assertEqual(run_audit(r)[0], 0)
        (r / "new.txt").unlink()
        self.assertEqual(self.check(r)[0], 1)

    def test_failed_audit_replaces_previous_pass(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        (r / "leak.py").write_text("KEY = '" + FAKE["xai"] + "'\n")
        self.assertEqual(run_audit(r)[0], 1)
        (r / "leak.py").unlink()
        rc, res = self.check(r)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(self.record_path(r).read_text())["status"], "FAIL")

    def test_committed_secret_blocks_merge_check(self):
        r = self.clean_repo()
        (r / "leak.py").write_text("KEY = '" + FAKE["xai"] + "'\n")
        self.commit(r)
        self.assertEqual(run_audit(r)[0], 1)
        self.assertEqual(self.check(r)[0], 1)

    def test_partial_history_audit_cannot_pass_merge_check(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        self.assertEqual(run_audit(r, "--no-history")[0], 0)
        self.assertEqual(self.check(r)[0], 1)
        self.commit(r)
        shallow = self.tmp / "shallow"
        git(self.tmp, "clone", "-q", "--depth", "1", r.resolve().as_uri(), str(shallow))
        self.assertEqual(run_audit(shallow)[0], 0)
        rc, res = self.check(shallow)
        self.assertEqual(rc, 1)
        self.assertIn("full git history", " ".join(res["reasons"]))

    def test_merge_check_rejects_corrupt_record(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        for bad in ("not json", "[]", "{}"):
            self.record_path(r).write_text(bad)
            self.assertEqual(self.check(r)[0], 1)

    def test_merge_check_fails_when_other_refs_change(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        git(r, "branch", "other")
        self.assertEqual(self.check(r)[0], 1)

    def test_merge_check_rejects_hidden_index_changes(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        git(r, "update-index", "--assume-unchanged", "main.py")
        (r / "main.py").write_text("print('hidden')\n")
        self.assertEqual(run_audit(r)[0], 0)
        self.assertEqual(self.check(r)[0], 1)

    def test_merge_check_in_linked_worktree(self):
        r = self.clean_repo()
        wt = self.tmp / "worktree"
        git(r, "worktree", "add", "-q", "-b", "linked", str(wt))
        self.assertEqual(run_audit(r)[0], 0)
        self.assertEqual(self.check(wt)[0], 1)
        self.assertEqual(run_audit(wt)[0], 0)
        self.assertEqual(self.check(wt)[0], 0)

    def test_merge_check_needs_repository_root(self):
        r = self.clean_repo()
        self.assertEqual(run_audit(r)[0], 0)
        self.assertEqual(self.check(r / ".github")[0], 1)
        self.assertEqual(self.check(self.tmp)[0], 1)
        p = subprocess.run([sys.executable, str(AUDIT), "merge-check", str(self.tmp / "missing")],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 2)

    def test_merge_check_has_no_approval_bypass(self):
        r = self.clean_repo()
        for flag in ("--force", "--owner-approved", "--ci-green"):
            p = subprocess.run([sys.executable, str(AUDIT), "merge-check", str(r), flag],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
