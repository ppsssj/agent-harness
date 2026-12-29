"""Offline AH-04 demo: nine workflow scenarios with scripted fake hosts. No real host, network, or cost.

Run: python examples/ah04/run_demo.py
It shows control behaviour only. It measures nothing about AI productivity, token savings, or cost.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sandbox as sb  # noqa: E402

GOOD = {"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}


def show(n, title, outcome, extra=""):
    reasons = ",".join(outcome.get("reasons") or []) or "-"
    print("%d. %-52s -> %-17s calls=%s retries=%s reasons=%s %s" % (n, title, outcome["state"], outcome.get("agentCalls", "-"), outcome.get("retries", "-"), reasons, extra))


def scenario(n, title, fn):
    box = sb.Sandbox("ah04demo-")
    try:
        fn(n, title, box)
    finally:
        box.close()


def s1(n, title, box):
    show(n, title, box.controller(GOOD).run(box.spec()), "(states: %s)" % ">".join(box.states_seen()))


def s2(n, title, box):
    script = {"roles": {"implementer": [sb.impl(passed=9, failed=1, outcome="PASS"), sb.impl()], "reviewer": [sb.review()]}}
    out = box.controller(script).run(box.spec())
    retry = [e["data"]["reasons"] for e in box.events() if e["type"] == "retry"]
    show(n, title, out, "(retry feedback codes: %s)" % retry)


def s3(n, title, box):
    script = {"roles": {"implementer": [sb.impl(failed=1, passed=9)], "reviewer": [sb.review()]}}
    show(n, title, box.controller(script).run(box.spec()))


def s4(n, title, box):
    controller = box.controller(dict(GOOD, real=True))
    first = controller.run(box.spec())
    show(n, title + " [wait]", first, "(pending: %s)" % first["pendingApproval"]["action"])
    controller.approve("run-1", first["pendingApproval"]["digest"], "demo-approver")
    show(n, title + " [after approval]", controller.resume(box.spec()))


def s5(n, title, box):
    crash = dict(sb.impl(), crash=True)
    box.write_files(box.spec(), {"roles": {"implementer": [crash, sb.impl()], "reviewer": [sb.review()]}})
    args = ["--state-root", box.state, "--fake-script", box.script_path, "--report", "json"]
    code, out, _ = box.cli("workflow", "run", box.spec_path, *args)
    print("5. process killed mid-step: exit code %s, lock left behind: %s" % (code, os.path.exists(os.path.join(box.state, "run-1.lock"))))
    code, out, _ = box.cli("workflow", "resume", box.spec_path, *args)
    waiting = json.loads(out)
    show(n, title + " [resume 1]", waiting, "(the interrupted write step is NOT re-run; needs approval)")
    box.cli("workflow", "approve", "--state-root", box.state, "run-1", "--digest", waiting["pendingApproval"]["digest"], "--approver", "demo-approver")
    code, out, _ = box.cli("workflow", "resume", box.spec_path, *args)
    show(n, title + " [resume 2]", json.loads(out))


def s6(n, title, box):
    spec = box.spec(gates=[{"action": "merge_main", "target": "demo", "before": "complete"}])
    from agent_harness.workflow import fakehost, spec as specmod
    fakehost.write_evidence(box.project, specmod.load_spec(spec), {"tests": {"passed": 10, "failed": 0, "skipped": 0}})
    script = {"roles": {"implementer": [{"result": "ok", "writes": {"src/a.py": "print(1)\n"}}], "reviewer": [sb.review()]}}
    controller = box.controller(script)
    out = controller.run(spec)
    controller.approve("run-1", out["pendingApproval"]["digest"], "demo-approver")
    path = os.path.join(box.project, "bundle.json")
    with open(path) as handle:
        bundle = json.load(handle)
    bundle["claims"].append({"type": "outcome", "status": "PASS"})
    with open(path, "w") as handle:
        json.dump(bundle, handle)
    show(n, title + " [evidence rewritten while paused]", controller.resume(spec))


def s7(n, title, box):
    box.write_files(box.spec(), {"roles": {"implementer": [dict(sb.impl(), delay=3)], "reviewer": [sb.review()]}})
    args = ["--state-root", box.state, "--fake-script", box.script_path, "--report", "json"]
    first = box.popen("workflow", "run", box.spec_path, *args)
    lock = os.path.join(box.state, "run-1.lock")
    deadline = time.time() + 15
    while not os.path.exists(lock) and time.time() < deadline:
        time.sleep(0.05)
    code, out, _ = box.cli("workflow", "run", box.spec_path, *args)
    show(n, title + " [second process]", json.loads(out), "(exit %s)" % code)
    first.communicate(timeout=60)
    starts = sum(1 for e in box.events() if e["type"] == "step_started" and e["data"]["role"] == "implementer")
    print("   implementer calls actually started across both processes: %d" % starts)


def s8(n, title, box):
    script = {"roles": {"implementer": [sb.impl(usage={"input": 150, "output": 50})], "reviewer": [sb.review()]}}
    show(n, title + " [token cap 100, usage known]", box.controller(script).run(box.spec(budget={"maxTokens": 100})))
    other = sb.Sandbox("ah04demo-")
    try:
        show(n, title + " [token cap, usage UNKNOWN]", other.controller(GOOD).run(other.spec(budget={"maxTokens": 100})))
    finally:
        other.close()


def s9(n, title, box):
    controller = box.controller(GOOD)
    controller.run(box.spec())
    stale = {"roles": {"implementer": [{"result": "did nothing", "writes": {"src/b.py": "x\n"}}], "reviewer": [sb.review()]}}
    show(n, title, box.controller(stale).run(box.spec("run-2")), "(bundle.json still belongs to run-1)")


def main():
    for n, title, fn in [(1, "normal implement/review/verify/complete", s1), (2, "verification failure then one retry", s2),
                         (3, "retry budget exceeded", s3), (4, "approval wait then proceed", s4), (5, "process dies mid-run, then resume", s5),
                         (6, "changed evidence detected on resume", s6), (7, "same run started twice", s7),
                         (8, "token budget (known and UNKNOWN usage)", s8), (9, "previous run's PASS cannot be reused", s9)]:
        scenario(n, title, fn)


if __name__ == "__main__":
    main()
