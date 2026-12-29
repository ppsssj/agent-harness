"""Small mutation check: disable one safeguard at a time in a COPY of the tools and
confirm the unit tests fail. Standard library only. Exit 0 only if every mutant is killed."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, "..", "..", "tools"))

MUTANTS = [
    ("hash check disabled", "evidence.py", 'if digest != entry["sha256"]:', "if False:"),
    ("failed tests ignored for PASS", "evidence.py", 'and content["failed"] > 0:', "and content[\"failed\"] > 10 ** 9:"),
    ("nonzero exit ignored for PASS", "evidence.py", 'elif run["exitCode"] != 0:', "elif False:"),
    ("run id mismatch ignored", "evidence.py", 'if content["runId"] != want_run:', "if False:"),
    ("commit mismatch ignored", "evidence.py", 'if content["commitSha"] != want_commit:', "if False:"),
    ("change claim never compared", "evidence.py", 'if abs(claimed - percent) > policy["percentTolerance"]:', "if False:"),
    ("stat claim never compared", "evidence.py", 'if abs(to_decimal(claim[key]) - stats[key]) > policy["valueTolerance"]:', "if False:"),
    ("baseline zero guard removed", "evidence.py", 'if b_stats["median"] <= 0:', "if False:"),
    ("duplicate content allowed", "evidence.py", 'if digest in seen_hashes and not policy["allowDuplicateContent"]:', "if False:"),
    ("PASS without evidence allowed", "evidence.py", 'if kind not in usable:', "if False:"),
    ("internal errors reuse a verdict exit", "cli.py", "return INTERNAL_ERROR_EXIT", "return 0"),
    ("empty test results accepted for PASS", "evidence.py", "if passed_total < policy[\"passRequiresMinPassedTests\"]:", "if False:"),
    ("test count compare removed", "evidence.py", "if claimed != actual:", "if False:"),
    ("path traversal segments allowed", "safepath.py", 'if seg in ("", ".", ".."):', "if False:"),
    ("symlink check removed", "safepath.py", "if _is_link_like(st):", "if False:"),
    ("absolute path allowed", "safepath.py", 'if path[0] in "/\\\\" or ":" in path:', "if False:"),
    ("expected run id never compared", "evidence.py", "if expect_run_id == bundle[\"runId\"]:", "if True:"),
    ("cache counted twice (codex)", "telemetry.py", 'raw["inputTokens"]["value"] - raw["cachedInputTokens"]["value"]', 'raw["inputTokens"]["value"]'),
    ("running total summed (claude)", "telemetry.py", "cost = max(costs)", "cost = sum(costs)"),
    ("billed cost fabricated as zero", "telemetry.py", '"billedCost": unknown("NOT_OBSERVABLE_FROM_CLI_OUTPUT")', '"billedCost": known("0", "MEASURED")'),
    ("unknown tokens coerced to zero", "telemetry.py", 'tokens[field] = unknown("NOT_REPORTED_BY_SOURCE")\n            per_model', 'tokens[field] = known(0)\n            per_model'),
    ("duplicate recordId allowed", "telemetry.py", "if record[\"recordId\"] in seen:", "if False:"),
    ("incomplete log treated as complete", "telemetry.py", "complete = bool(completed) and not failed and not truncated and started <= len(completed)", "complete = bool(completed)"),
    ("price date ignored", "telemetry.py", "if observed_at is not None and (observed_at < table[\"from\"]", "if False and (observed_at < table[\"from\"]"),
]


def main():
    survivors = []
    for label, filename, old, new in MUTANTS:
        workdir = tempfile.mkdtemp(prefix="ah02mut-")
        try:
            copy = os.path.join(workdir, "tools")
            shutil.copytree(TOOLS, copy, ignore=shutil.ignore_patterns("__pycache__"))
            target = os.path.join(copy, "agent_harness", filename)
            with open(target, encoding="utf-8") as handle:
                source = handle.read()
            if source.count(old) != 1:
                print("MUTANT PATTERN NOT UNIQUE/FOUND: %s (%d)" % (label, source.count(old)))
                survivors.append(label + " (pattern)")
                continue
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(source.replace(old, new))
            env = dict(os.environ, AH_TOOLS_DIR=copy, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", HERE, "-p", "test_*.py"],
                                  capture_output=True, text=True, env=env, cwd=HERE)
            killed = done.returncode != 0
            print("%-8s %s" % ("killed" if killed else "SURVIVED", label))
            if not killed:
                survivors.append(label)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    print("mutants: %d, killed: %d, survived: %d" % (len(MUTANTS), len(MUTANTS) - len(survivors), len(survivors)))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
