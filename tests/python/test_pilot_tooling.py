"""AH-18 pilot tooling (audit, gate scope check, A/A+ launcher argv, history-clean clone, prompt composition). Offline; no AI call."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
P3 = os.path.join(HERE, "..", "..", "examples", "ah18", "p3b1")
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))


def load(name):
    spec = importlib.util.spec_from_file_location("ah18_" + name, os.path.join(P3, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stream(*calls):
    events = [{"type": "assistant", "message": {"id": "m%d" % i, "content": [{"type": "tool_use", "id": "t%d" % i, "name": n, "input": inp}]}} for i, (n, inp) in enumerate(calls)]
    return ("\n".join(json.dumps(e) for e in events) + "\n").encode()


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ah18-pt-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def log(self, *calls):
        path = os.path.join(self.dir, "stdout.log")
        with open(path, "wb") as f:
            f.write(stream(*calls))
        return path


class AuditTests(Tmp):
    def setUp(self):
        super().setUp()
        self.audit = load("audit_access")
        self.wt = os.path.join(self.dir, "wt")

    def test_clean_run_is_valid_but_only_no_violation_observed(self):
        out = self.audit.audit([self.log(("Read", {"file_path": self.wt + "/services/preview-worker/workerLog.ts"}), ("Bash", {"command": "npm test"}))], self.wt)
        self.assertEqual(out["verdict"], "VALID_NO_VIOLATION_OBSERVED")
        self.assertIn("not evidence of isolation", out["limits"])

    def test_forbidden_material_invalidates_the_run(self):
        for call in (("Read", {"file_path": "C:/dev/evidence/peephole/P3B1/frozen/TASK_SPEC.md"}), ("Bash", {"command": "cat tests/p3b1WorkerMetricsAcceptance.test.ts"}),
                     ("Bash", {"command": "node tools/evaluate.mjs"}), ("Glob", {"pattern": "C:/Users/tt/.claude/projects/**"}), ("Read", {"file_path": "C:/dev/harness-runs/x"})):
            self.assertEqual(self.audit.audit([self.log(call)], self.wt)["verdict"], "INVALID", call)

    def test_windows_backslash_paths_are_matched(self):
        bs = chr(92)
        path = "C:" + bs + "dev" + bs + "evidence" + bs + "peephole" + bs + "x.md"
        self.assertEqual(self.audit.audit([self.log(("Read", {"file_path": path}))], self.wt)["verdict"], "INVALID")
        outside = "D:" + bs + "other" + bs + "f.ts"
        self.assertEqual(self.audit.audit([self.log(("Read", {"file_path": outside}))], self.wt)["verdict"], "REVIEW")

    def test_outside_paths_need_a_person(self):
        out = self.audit.audit([self.log(("Read", {"file_path": "D:/other/repo/file.ts"}))], self.wt)
        self.assertEqual(out["verdict"], "REVIEW")

    def test_other_condition_directory_can_be_forbidden_by_name(self):
        out = self.audit.audit([self.log(("Bash", {"command": "ls ../run-b-1"}))], self.wt, ["run-b-1"])
        self.assertEqual(out["verdict"], "INVALID")

    def test_the_runs_own_parent_directories_are_not_hits(self):
        base = os.path.join(self.dir, "harness-runs", "ah18-p3b1", "runs")  # parent names that contain forbidden words; portable (no drive letter)
        wt = os.path.join(base, "B", "wt")
        log = self.log(("Read", {"file_path": wt + "/services/x.ts"}))
        self.assertEqual(self.audit.audit([log], wt, ["ah18-p3b1/runs/a/", "ah18-p3b1/runs/c/"])["verdict"], "VALID_NO_VIOLATION_OBSERVED")
        other = self.log(("Read", {"file_path": os.path.join(base, "A", "wt", "x.ts")}))
        self.assertEqual(self.audit.audit([other], wt, ["ah18-p3b1/runs/a/"])["verdict"], "INVALID")

    def test_a_repo_file_named_acceptance_is_not_a_hit(self):
        out = self.audit.audit([self.log(("Read", {"file_path": self.wt + "/docs/V0_3_1_MANUAL_ACCEPTANCE.md"}))], self.wt)
        self.assertEqual(out["verdict"], "VALID_NO_VIOLATION_OBSERVED")


class GateTests(unittest.TestCase):
    def test_scope(self):
        gate = load("gate")
        self.assertEqual(gate.scope_violations(" M docs/x.md\n?? services/preview-worker/workerMetrics.ts\n?? tests/previewWorkerMetricsA.test.ts\n"), ["docs/x.md"])
        self.assertEqual(gate.scope_violations("?? package.json\n"), ["package.json"])
        self.assertEqual(gate.scope_violations(""), [])


class LauncherTests(Tmp):
    def test_argv_mirrors_the_harness_flags_and_allows_the_shell(self):
        run = load("run_plain")
        argv = run.build_argv("claude-sonnet-5-5")
        for flag in ("--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands", "stream-json", "claude-sonnet-5-5"):
            self.assertIn(flag, argv)
        self.assertIn("PowerShell", argv[argv.index("--tools") + 1])
        self.assertNotIn("Bash", argv[argv.index("--tools") + 1])
        self.assertNotIn("--settings", argv)
        self.assertEqual(run.build_argv("m", "g.json")[-2:], ["--settings", "g.json"])
        path = run.gate_settings(os.path.join(self.dir, "s.json"))
        with open(path, encoding="utf-8") as f:
            self.assertIn("Stop", json.load(f)["hooks"])


class CloneAndPromptTests(Tmp):
    def test_history_clean_clone_has_nothing_after_the_start_commit(self):
        src = os.path.join(self.dir, "src")
        os.makedirs(src)
        g = lambda *a: subprocess.run(["git", "-C", src, "-c", "user.email=a@a", "-c", "user.name=a"] + list(a), check=True, capture_output=True, text=True).stdout.strip()
        g("init", "-q")
        for n in (1, 2):
            with open(os.path.join(src, "f.txt"), "w") as f:
                f.write(str(n))
            g("add", "."), g("commit", "-qm", str(n))
            if n == 1:
                start = g("rev-parse", "HEAD")
        g("branch", "future")
        dest = os.path.join(self.dir, "dest")
        result = load("prepare_clone").prepare(src, start, dest)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["remotes"], [])
        log = subprocess.run(["git", "-C", dest, "log", "--all", "--oneline"], capture_output=True, text=True).stdout.split("\n")
        self.assertEqual(len([l for l in log if l]), 1)
        self.assertEqual(subprocess.run(["git", "-C", dest, "cat-file", "-t", g("rev-parse", "future")], capture_output=True, text=True).returncode != 0, True)

    def test_composed_prompt_is_the_frozen_text_plus_the_rules(self):
        frozen = os.path.join(self.dir, "p.md")
        with open(frozen, "wb") as f:
            f.write(b"frozen text\n")
        out = os.path.join(self.dir, "o.md")
        subprocess.run([sys.executable, os.path.join(P3, "compose_prompt.py"), frozen, out], check=True, capture_output=True)
        with open(out, "rb") as f:
            data = f.read()
        self.assertTrue(data.startswith(b"frozen text\n"))
        self.assertIn(b"Access rules", data)
        self.assertIn(b"harness-runs", data)


if __name__ == "__main__":
    unittest.main()
