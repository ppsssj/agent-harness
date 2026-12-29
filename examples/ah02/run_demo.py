"""Small AH-02 demo over synthetic fixtures. Run: python examples/ah02/run_demo.py

Shows verifier verdicts and telemetry normalization. It measures nothing about AI
productivity or token savings; fixtures are synthetic, not captured from real runs.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AH = os.path.join(HERE, "..", "..", "tools", "ah.py")
RUN, COMMIT = "run-0002", "0123456789abcdef0123456789abcdef01234567"


def ah(*args):
    done = subprocess.run([sys.executable, "-I", AH, *args], capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout


def verify(name):
    code, out = ah("evidence", "verify", os.path.join(HERE, name, "bundle.json"), "--report", "json", "--expect-run-id", RUN, "--expect-commit", COMMIT)
    result = json.loads(out)
    print("%-22s exit=%d status=%-9s reasons=%s" % (name, code, result["status"], ",".join(result["failureReasons"]) or "-"))
    return result


def main():
    print("== 1-4 evidence verification (identity anchored by --expect-run-id/--expect-commit)")
    verify("verified")
    verify("false-success")
    inflated = verify("inflated-improvement")
    change = inflated["recomputed"]["changes"][0]
    print("    claimed 35%%, recomputed %s%% from medians %s -> %s" % (change["changePercent"], change["baselineMedian"], change["candidateMedian"]))
    verify("tampered-evidence")

    print("== 5 telemetry normalization (Claude and Codex shaped fixtures, synthetic price table)")
    tdir = os.path.join(HERE, "telemetry")
    table = os.path.join(tdir, "price-table.synthetic.json")
    out_dir = os.environ.get("AH_DEMO_OUT")
    records = []
    for name, extra in (("claude-result.json", ["--price-table", table]), ("claude-no-modelusage.json", ["--price-table", table]),
                        ("codex-turn.jsonl", []), ("codex-incomplete.jsonl", [])):
        code, out = ah("telemetry", "normalize", "--input", os.path.join(tdir, name), "--report", "json", "--execution-mode", "subscription-cli", *extra)
        record = json.loads(out)
        records.append(record)
        print("%-26s completeness=%-10s input=%-8s listPriceEstimate=%-30s billedCost=%s" % (
            name, record["completeness"], record["inputTokens"]["value"], record["listPriceEstimate"]["value"] or "UNKNOWN(%s)" % record["listPriceEstimate"]["reason"],
            "UNKNOWN" if record["billedCost"]["status"] == "UNKNOWN" else record["billedCost"]["value"]))

    print("== 6-7 cost summary from normalized records (missing values stay UNKNOWN)")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, record in enumerate(records):
            path = os.path.join(tmp, "r%d.json" % i)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(record, handle)
            paths.append(path)
        code, out = ah("telemetry", "summarize", *paths)
        print(out.rstrip())


if __name__ == "__main__":
    main()
