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
    ("duplicate content allowed", "evidence.py", 'if data and digest in seen_hashes and not policy["allowDuplicateContent"]:', "if False:"),
    ("empty test results accepted for PASS", "evidence.py", "if passed_total < policy[\"passRequiresMinPassedTests\"]:", "if False:"),
    ("PASS without evidence allowed", "evidence.py", 'if kind not in usable:', "if False:"),
    ("internal errors reuse a verdict exit", "cli.py", "return INTERNAL_ERROR_EXIT", "return 0"),
    ("approval requirement dropped", "hosts/base.py", "if self.real and not policy.approval_id:", "if False:"),
    ("api-key policy ignored", "hosts/base.py", "if policy.allow_api_key:", "if False:"),
    ("duplicate execution allowed", "hosts/base.py", "os.makedirs(run_dir, exist_ok=False)", "os.makedirs(run_dir, exist_ok=True)"),
    ("write scope never checked", "hosts/base.py", "bad = [p for p in changed if not path_allowed(p, policy.write_scope)]", "bad = []"),
    ("violating run may still succeed", "hosts/base.py", 'if result["policyViolations"] and result["executionStatus"] == c.SUCCEEDED:', "if False:"),
    ("truncated output may succeed", "hosts/base.py", 'if outcome.truncated and result["executionStatus"] == c.SUCCEEDED:', "if False:"),
    ("preflight failure ignored", "hosts/base.py", "if not pre[\"ok\"]:", "if False:"),
    ("forbidden env passed to child", "hosts/process.py", 'env = {name: upper[name] for name in ENV_ALLOW if name in upper}', 'env = dict(upper)'),
    ("nonzero exit treated as success (claude)", "hosts/claude.py", "if outcome.exit_code != 0:", "if False:"),
    ("missing is_error treated as ok", "hosts/claude.py", 'if last.get("is_error") is not False:', 'if last.get("is_error") is True:'),
    ("no-result output accepted", "hosts/claude.py", 'return {"status": c.INVALID_OUTPUT, "reasons": reasons + ["NO_RESULT_EVENT"]}', 'return {"status": c.SUCCEEDED, "reasons": []}'),
    ("codex tool restriction silently widened", "hosts/codex.py", "if not exact and not policy.host_limited_ok:", "if False:"),
    ("secrets not redacted in logs", "hosts/process.py", "cleaned, n = redact.redact_bytes(part)", "cleaned, n = part, 0"),
    ("process tree never killed", "hosts/process.py", '"""Terminate the child and its descendants. Returns True if a kill was attempted."""',
     '"""Terminate the child and its descendants. Returns True if a kill was attempted."""\n    return False'),
    ("verifier failure does not block completion", "roles.py", 'if vr.get("status") != "VERIFIED" or vr.get("exitCode") != 0:', "if False:"),
    ("reviewer approval alone completes", "roles.py", "if require_review:", "if False:"),
    ("reviewer sees implementer claims", "roles.py", "if forbidden:", "if False:"),
    ("COMPLETED without a fresh proof", "workflow/controller.py", "if new == st.COMPLETED and self._proof is None:", "if False:"),
    ("commit check always passes", "workflow/controller.py", "return head is not None and head == self.spec.commit_sha", "return True"),
    ("policy digest not compared at verification", "workflow/controller.py", 'if digest != s["created"]["policyDigest"]:', "if False:"),
    ("artifact change not detected", "workflow/controller.py", "if not os.path.isfile(full) or sha256_file(full) != expected:", "if False:"),
    ("changed evidence not detected", "workflow/controller.py", "if previous and fingerprint", "if False and fingerprint"),
    ("interrupted write step rerun without approval", "workflow/controller.py", 'if not self.gate("rerun_interrupted_step", "implement:" + str(role), {"reason": "PROCESS_DIED_MID_STEP", "maxUses": 1}):', "if False:"),
    ("real host run without approval", "workflow/controller.py", 'if not self.gate("host_run", adapter.name,', 'if False and not self.gate("host_run", adapter.name,'),
    ("completion proof not required", "workflow/controller.py", 'if decision["state"] == "COMPLETE" and proof_ok:', "if True:"),
    ("reviewer spent on an already failing change", "workflow/controller.py", 'if precheck["status"] != "VERIFIED":', "if False:"),
    ("spec change after creation allowed", "workflow/controller.py", 'if state["created"]["specDigest"] != spec.digest:', "if False:"),
    ("non-retriable failures retried", "workflow/controller.py", "if not bud.host_failure_retriable(result):", "if False:"),
    ("same attempt id reused", "workflow/controller.py", '"%s-a%d" % (self.spec.task_id, call_index)', "self.spec.task_id"),
    ("retry budget unlimited", "workflow/budget.py", "return retries_so_far < budget.max_retries", "return True"),
    ("call budget ignored", "workflow/budget.py", "if calls >= budget.max_agent_calls:", "if False:"),
    ("unknown token usage treated as zero", "workflow/budget.py", 'if usage["tokensUnknownCalls"] and budget.on_unknown_usage == "block":'+chr(10)+" "*12+'reasons.append("TOKEN_BUDGET_UNVERIFIABLE")', "if False:"+chr(10)+" "*12+'reasons.append("TOKEN_BUDGET_UNVERIFIABLE")'),
    ("wall budget ignored", "workflow/budget.py", "if remaining <= 0:", "if False:"),
    ("hash chain not verified", "workflow/ledger.py", 'if event.get("prev") != prev or event.get("hash") != event_hash(event):', "if False:"),
    ("ledger rollback not detected", "workflow/ledger.py", "if not isinstance(seq, int) or seq > len(events):", "if False:"),
    ("run creation not exclusive", "workflow/ledger.py", "os.makedirs(self.dir, exist_ok=False)", "os.makedirs(self.dir, exist_ok=True)"),
    ("live lock owner taken over", "workflow/ledger.py", 'return not pid_alive(int(info.get("pid", 0)))', "return True"),
    ("lock ignored when held", "workflow/ledger.py", "if not self._stale():", "if False:"),
    ("COMPLETED has an exit", "workflow/states.py", "    COMPLETED: set(),", "    COMPLETED: {IMPLEMENTING},"),
    ("policy in write scope allowed", "workflow/spec.py", "if any(fnmatch.fnmatchcase(rel, p) for p in scope):", "if False:"),
    ("percentile sample size not enforced", "evidence.py", "if len(values) < needed:", "if False:"),
    ("job counts not compared", "evidence.py", 'res.add(cid, "FAIL", "JOB_COUNT_MISMATCH", "claimed job counts differ from the job records", claimed, actual)', 'res.passed(cid, "ignored")'),
    ("residue state not compared", "evidence.py", 'if claim["clean"] != (not leftovers):', "if False:"),
    ("check PASS without evidence accepted", "evidence.py", 'res.add(cid, "INSUFFICIENT", "CHECK_PASS_WITHOUT_EVIDENCE", "check \'%s\' is reported PASS without any evidence" % claim["name"])', 'res.passed(cid, "ignored")'),
    ("required checks not enforced", "evidence.py", 'if not claimed or all(c["status"] == "NOT_RUN" for c in claimed):', "if False:"),
    ("failed jobs ignored by PASS", "evidence.py", 'any(j["status"] != "succeeded" for j in content["jobs"])', "False"),
    ("profile overlap never detected", "profile.py", "if not _segment_match(x, y):", "if True:"),
    ("DRAFT profile accepted by check-spec", "profile.py", 'if profile.get("status") != "APPROVED":', "if False:"),
    ("policy digest pin not required", "profile.py", 'if verify.get("requiredPolicyDigest") != digest:', "if False:"),
    ("write scope outside the profile accepted", "profile.py", "if pattern not in allowed:", "if False:"),
    ("zero tests counted as a pass", "runner.py", 'if parsed["total"] == 0:', "if False:"),
    ("all-skipped counted as a pass", "runner.py", 'if parsed["passed"] < 1:', "if False:"),
    ("exit 0 with reported failures accepted", "runner.py", 'if parsed["failed"] > 0:', "if False:"),
    ("timeout counted as a pass", "runner.py", 'return "FAIL", ["TIMEOUT"]', 'return "PASS", []'),
    ("executable allowlist ignored", "runner.py", "if argv[0] not in allowed:", "if False:"),
    ("working directory may leave the project", "runner.py", "if not inside(cwd, root) or not os.path.isdir(cwd):"+chr(10)+" "*12+"raise RunnerError(\"CWD_OUTSIDE_PROJECT\", \"command", "if False:"+chr(10)+" "*12+"raise RunnerError(\"CWD_OUTSIDE_PROJECT\", \"command"),
    ("evidence may be written inside the project", "runner.py", "if inside(out, root) or inside(root, out):", "if False:"),
    ("fixer writes outside the scope allowed", "workflow/controller.py", "        if outside:  # detected after the fact, like any other write; the run stops", "        if False:"),
    ("fixers never run", "workflow/controller.py", "if fixers and not self.run_fixers(fixers):", "if False:"),
    ("retry gets no check feedback", "workflow/controller.py", "prompt += self.retry_feedback_text(failures)", "pass"),
    ("token parts not counted", "workflow/budget.py", 'parts_known[key] += field["value"]', "pass"),
    ("unsafe fixer file names accepted", "runner.py", "or not SAFE_FILE.match(rel)", "or False"),
    ("fixer without the file token accepted", "runner.py", "or argv.count(FILES_TOKEN) != 1", "or False"),
    ("context pack includes sensitive names", "contextpack.py", "if SENSITIVE.search(rel):", "if False:"),
    ("context pack skips redaction", "contextpack.py", "text, hidden = redact.redact_text(text)", "hidden = 0"),
    ("context pack ignores its size limit", "contextpack.py", 'if used + len(block.encode("utf-8")) > max_bytes:'+chr(10)+" "*12+'entry["skipped"] = "PACK_SIZE_LIMIT"', "if False:"+chr(10)+" "*12+'entry["skipped"] = "PACK_SIZE_LIMIT"'),
    ("review pack drops new files", "contextpack.py", "new = [p for p in changed if p not in tracked]", "new = []"),
    ("trace counts one message once per block", "trace.py", "if mid is not None and mid in seen:", "if False:"),
    ("step token cap ignored", "workflow/budget.py", 'elif entry["tokensKnown"] >= caps[step]:', "elif False:"),
    ("prompt size cap ignored", "workflow/budget.py", "if budget.max_prompt_bytes is not None and prompt_bytes is not None and prompt_bytes > budget.max_prompt_bytes:", "if False:"),
    ("uncached input ignores cache writes", "workflow/budget.py", 'parts["inputTokens"] + parts["cacheWriteTokens"]', 'parts["inputTokens"]'),
    ("fine caps ignore unknown usage", "workflow/budget.py", 'reasons.append(name + "_UNVERIFIABLE")', "pass"),
    ("risk review always skipped", "workflow/controller.py", 'elif spec.review_mode == "risk" and not self.review_triggers(changed, s):', 'elif spec.review_mode == "risk":'),
    ("unknown change size treated as small", "workflow/controller.py", "if lines is None or lines >= spec.review_min_changed_lines:", "if lines is not None and lines >= spec.review_min_changed_lines:"),
    ("retry does not force the review", "workflow/controller.py", 'if s["retries"] > 0:', "if False:"),
    ("context pack recorded again after an approval pause", "workflow/controller.py", "if not repeated:", "if True:"),
    ("redaction count lost", "contextpack.py", 'entry["redactions"] = hidden', 'entry["redactions"] = 0'),
    ("reviewer not told about redaction", "roles.py", "if redactions:  # the reviewer must know", "if False:  # the reviewer must know"),
    ("diff not redacted", "contextpack.py", "diff, hidden = redact.redact_text(diff)", "hidden = 0"),
    ("tree change during checks ignored", "workflow/controller.py", '(after is None or after["treeSha256"] != before["treeSha256"])', "False"),
    ("tree change after checks ignored", "workflow/controller.py", 'if now is None or now["treeSha256"] != s["checks"]["treeSha256"]:', "if False:"),
    ("snapshot not written into the bundle", "runner.py", "if snapshot is not None:  # ties the evidence", "if False:  # ties the evidence"),
    ("earlier attempt files dropped after a retry", "workflow/controller.py", "for rel in list(prior) + [p for p in", "for rel in [] + [p for p in"),
    ("excerpt claimed complete despite unmapped spots", "contextpack.py", "complete = bool(files) and not unmapped and all(f[\"included\"] for f in files)", "complete = True"),
    ("retry excerpts used without a printed location", "workflow/controller.py", "                if unlocated:", "                if False:"),
    ("incomplete review input accepted", "workflow/controller.py", "            if incomplete:", "            if False:"),
    ("diff truncation not reported", "contextpack.py", "diff_truncated = bool(diff) and diff.rstrip().endswith(DIFF_TRUNCATION_MARK)", "diff_truncated = False"),
    ("sensitive file silently left out of the review", "contextpack.py", "missing = [{\"path\": p, \"reason\": \"UNSAFE_OR_SENSITIVE_PATH\"} for p in requested if p not in changed]", "missing = []"),
    ("fail fast never skips", "runner.py", "if fail_fast and any(r[\"status\"] == \"FAIL\" for r in results):", "if False:"),
    ("stream cap fires only above the cap", "hosts/stream_usage.py", "if total >= cap else None", "if total > cap else None"),
    ("repeated stream events counted again", "hosts/stream_usage.py", "or mid in seen:", "or False:"),
    ("predicted stop waits for the crossing response", "hosts/stream_usage.py", "if total + sizes[-1] > cap else None", "if total > cap else None"),
    ("reserve not kept for the review", "workflow/budget.py", "usage[\"unknownCallLowerBound\"] - reserve)", "usage[\"unknownCallLowerBound\"])"),
    ("observed lower bound ignored", "workflow/budget.py", "usage[\"tokensKnown\"] + usage[\"unknownCallLowerBound\"] >= budget.max_tokens and", "False and"),
    ("overlapping ranges not merged", "contextpack.py", "if merged and a <= merged[-1][1] + 1:", "if False:"),
    ("process monitor never polled", "hosts/process.py", "if monitor is not None and time.monotonic() >= next_poll:", "if False:"),
    ("monitor stop not reported as a failure", "hosts/base.py", "elif outcome.monitor_stop:", "elif False:"),
    ("a capped call may be retried", "workflow/budget.py", "NON_RETRIABLE = (\"STREAM_INPUT_TOKEN_CAP\", ", "NON_RETRIABLE = ("),
    ("stream cap below the minimum", "workflow/budget.py", "return max(1000, budget.max_tokens - usage[\"tokensKnown\"])", "return budget.max_tokens - usage[\"tokensKnown\"]"),
    ("retry estimate presented as enforceable", "workflow/budget.py", "\"enforceable\": False", "\"enforceable\": True"),
    ("high assurance without an always review", "workflow/routing.py", "if review_mode != \"always\":", "if False:"),
    ("sensitive change not high assurance", "workflow/routing.py", "    if sensitive:", "    if False:"),
    ("changed files not ordered last", "contextpack.py", "return [f for f in files if not is_volatile(f)] + [f for f in files if is_volatile(f)]", "return list(files)"),
    ("invalid line range accepted", "contextpack.py", "return (m.group(\"path\"), a, b) if 1 <= a <= b else (spec, 0, 0)", "return (m.group(\"path\"), a, b)"),
    ("type errors with five digits not recognised", "runner.py", r'if re.search(r"\bTS\d{4,5}\b", text):', "if False:"),
    ("indentation lost before locating errors", "runner.py", "\"class\": classify_failure(raw_lines), \"locations\": failure_locations(raw_lines)[:40]}", "\"class\": classify_failure(lines), \"locations\": failure_locations(lines)[:40]}"),
    ("checks-only accepts any profile digest", "workflow/cli_workflow.py", "or prof.profile_digest(profile) != args.profile_digest:", "or False:"),
    ("unknown token class priced as zero", "workflow/usage_report.py", "if any(v is None for v in parts.values()):", "if False:"),
    ("resumed-session usage not flagged", "telemetry.py", "if model_total > run_total:", "if False:"),
    ("mocha failing count ignored", "runner.py", 'passed, failed, skipped = counts.get("passing", 0), counts.get("failing", 0), counts.get("pending", 0)', 'passed, failed, skipped = counts.get("passing", 0), 0, counts.get("pending", 0)'),
    ("mocha summary without counts treated as zero tests", "runner.py", 'if "passing" not in counts and "failing" not in counts:' + chr(10) + "        return None", "if False:" + chr(10) + "        return None"),
    ("pointer replace window collapsed", "workflow/ledger.py", "REPLACE_RETRY_SECONDS = 10.0", "REPLACE_RETRY_SECONDS = 0.0"),
    ("pointer replace retry cadence made constant", "workflow/ledger.py", "time.sleep(wait * (0.5 + random.random()))", "time.sleep(0.05)"),
    ("excerpt ignores the readable context files", "contextpack.py", "changed = set(changed) | set(also_readable)", "changed = set(changed)"),
    ("usage sources always reported as agreeing", "telemetry.py", '"agree": model_total == run_total}', '"agree": True}'),
    ("model usage below run usage not flagged", "telemetry.py", "elif model_total < run_total:", "elif False:"),
    ("interrupted call loses its partial usage", "hosts/base.py", "                if responses:  # the final usage", "                if False:  # the final usage"),
    ("disagreeing calls not counted", "workflow/usage_report.py", 'if row["usageSourcesAgree"] is False:', "if False:"),
    ("partial observation counted as known", "workflow/usage_report.py", 'totals["partialObservedInputSideTokens"] += row["partialUsage"].get("observedInputSideTokens") or 0', 'totals["knownTokens"] += row["partialUsage"].get("observedInputSideTokens") or 0'),
    ("empty logs counted as duplicates", "evidence.py", "if data and digest in seen_hashes", "if digest in seen_hashes"),
    ("codex prompts for approval again", "hosts/codex.py", '"-c", "approval_policy=never", ', ""),
    ("heavy commands run without approval", "runner.py", 'elif cmd["heavy"] and cid not in approved_heavy:', "elif False:"),
    ("earlier evidence directory reused", "runner.py", "os.makedirs(out, exist_ok=False)", "os.makedirs(out, exist_ok=True)"),
    ("cancellation ignored by the runner", "runner.py", "if outcome.cancelled:"+chr(10)+" "*20+"raise Cancelled()", "if outcome.cancelled:"+chr(10)+" "*20+"pass"),
    ("profile digest not compared", "workflow/controller.py", "if prof.profile_digest(profile) != spec.checks_digest:", "if False:"),
    ("DRAFT profile accepted by the controller", "workflow/controller.py", 'if profile.get("status") != "APPROVED":', "if False:"),
    ("checks not run before review", "workflow/controller.py", 'if spec.checks_profile and s["lastChecksSeq"] < s["lastImplementFinishSeq"]:', "if False:"),
    ("bundle hash not compared with the checks record", "workflow/controller.py", 'if spec.checks_profile and hashlib.sha256(raw).hexdigest() != s["checks"]["bundleSha256"]:', "if False:"),
    ("heavy commands without a recorded approval", "workflow/controller.py", 'if not self.gate("heavy_host_test", cmd["id"], {"maxUses": 1}):', "if False:"),
    ("profile and evidence may sit inside the project", "workflow/spec.py", "if within(c[key], root_abs) or within(root_abs, os.path.abspath(c[key])):", "if False:"),
    ("test count compare removed", "evidence.py", 'res.add(cid, "FAIL", "TEST_COUNT_MISMATCH", "claimed counts differ from evidence", claimed, actual)', 'res.passed(cid, "ignored")'),
    ("path traversal segments allowed", "safepath.py", 'if seg in ("", ".", ".."):', "if False:"),
    ("symlink check removed", "safepath.py", "if _is_link_like(st):", "if False:"),
    ("absolute path allowed", "safepath.py", 'if path[0] in "/\\\\" or ":" in path:', "if False:"),
    ("expected run id never compared", "evidence.py", "if expect_run_id == bundle[\"runId\"]:", "if True:"),
    ("cache counted twice (codex)", "telemetry.py", 'raw["inputTokens"]["value"] - raw["cachedInputTokens"]["value"]', 'raw["inputTokens"]["value"]'),
    ("running total summed (claude)", "telemetry.py", "cost = max(costs)", "cost = sum(costs)"),
    ("billed cost fabricated as zero", "telemetry.py", '"billedCost": unknown("NOT_OBSERVABLE_FROM_CLI_OUTPUT")', '"billedCost": known("0", "MEASURED")'),
    ("unknown tokens coerced to zero", "telemetry.py", 'tokens[field] = unknown("NOT_REPORTED_BY_SOURCE")\n            if "thinkingTokens"', 'tokens[field] = known(0)\n            if "thinkingTokens"'),
    ("codex cache write ignored", "telemetry.py", '"cacheWriteTokens": raw["cacheWriteTokens"]}', '"cacheWriteTokens": unknown("NOT_REPORTED_BY_SOURCE")}'),
    ("claude thinking tokens ignored", "telemetry.py", 'tokens["reasoningTokens"] = known(0)  # modelUsage', 'tokens["reasoningTokens"] = unknown("NOT_REPORTED_SEPARATELY")  # modelUsage'),
    ("duplicate recordId allowed", "telemetry.py", "if record[\"recordId\"] in seen:", "if False:"),
    ("incomplete log treated as complete", "telemetry.py", "complete = bool(completed) and not failed and not truncated and started <= len(completed)", "complete = bool(completed)"),
    ("price date ignored", "telemetry.py", "if observed_at is not None and (observed_at < table[\"from\"]", "if False and (observed_at < table[\"from\"]"),
    ("control character in argv accepted", "runner.py", "found = control_characters(arg)", "found = []"),
    ("control character in cwd accepted", "runner.py", "if isinstance(cwd, str) and control_characters(cwd):", "if False:"),
    ("missing working directory not found before the run", "runner.py", "elif not os.path.isdir(cwd):", "elif False:"),
    ("working directory outside the project not found", "runner.py", "if os.path.commonpath([root, cwd]) != root:", "if False:"),
    ("spawn failure leaves no evidence logs", "runner.py", "if outcome.spawn_error:  # the program never started", "if False:  # the program never started"),
    ("preflight not run before the ledger exists", "workflow/controller.py", "problems = self.preflight(spec)", "problems = []"),
    ("cut context file not found before the run", "workflow/controller.py", 'elif entry["truncated"]:', "elif False:"),
    ("file the step creates reported missing", "workflow/controller.py", 'if entry["skipped"] == "NOT_A_REGULAR_FILE_INSIDE_THE_PROJECT" and hb.path_allowed(path, spec.write_scope):', "if False:"),
    ("unstartable check retried as a code failure", "workflow/controller.py", "if unrunnable:", "if False:"),
    ("spawn failure not classified as configuration", "workflow/controller.py", 'why == "EXECUTABLE_NOT_FOUND" or why.startswith("SPAWN_FAILED:")', 'why == "EXECUTABLE_NOT_FOUND"'),
    ("input device approval action unknown", "profile.py", '"input_device_control")', '"input_device_ctl")'),
    ("denial of an optional heavy check fails the run", "workflow/controller.py", 'if entry["request"].get("optional"):', "if False:"),
    ("required heavy check treated as optional", "workflow/controller.py", 'if cmd["id"] in required:', "if False:"),
    ("denied optional check not recorded", "workflow/controller.py", 'self.append("optional_check_not_run", {"id": cmd["id"], "reason": "APPROVAL_DENIED"})', "pass"),
    ("optional request not marked optional", "workflow/controller.py", 'body["optional"] = True', "pass"),
    ("denied check reported as merely unapproved", "runner.py", '"APPROVAL_DENIED" if cid in denied_heavy else "APPROVAL_REQUIRED"', '"APPROVAL_REQUIRED"'),
]


def modules_for(filename):
    """Only the tests that exercise the mutated file (fail-fast), so the check stays quick."""
    if filename == "runner.py":
        return ["test_runner", "test_fixers", "test_adaptive", "test_preflight", "test_approval_policy"]
    if filename == "workflow/usage_report.py":
        return ["test_usage_accounting", "test_context", "test_adaptive"]
    if filename in ("contextpack.py", "trace.py", "workflow/routing.py", "workflow/cli_workflow.py", "hosts/stream_usage.py"):
        return ["test_context", "test_adaptive"]
    if filename in ("hosts/process.py", "hosts/base.py"):
        return ["test_hosts", "test_adaptive"]
    if filename in ("workflow/controller.py", "workflow/spec.py", "workflow/budget.py"):
        return ["test_workflow", "test_runner", "test_fixers", "test_context", "test_adaptive", "test_preflight", "test_approval_policy"]
    if filename in ("profile.py", "profile_cli.py"):
        return ["test_peephole"]
    if filename == "workflow/ledger.py":
        return ["test_atomic_write", "test_workflow"]
    if filename.startswith("workflow/"):
        return ["test_workflow"]
    if filename == "roles.py":
        return ["test_hosts", "test_context"]
    if filename.startswith("hosts/"):
        return ["test_hosts"]
    if filename == "telemetry.py":
        return ["test_telemetry", "test_hosts", "test_session_experiment", "test_usage_accounting"]
    return ["test_evidence", "test_cli"]


def main():
    survivors = []
    only = os.environ.get("MUTANT_FILTER")  # run just the mutants whose label contains this text (for re-aimed patterns)
    for label, filename, old, new in MUTANTS:
        if only and only not in label:
            continue
        workdir = tempfile.mkdtemp(prefix="ah02mut-")
        try:
            copy = os.path.join(workdir, "tools")
            shutil.copytree(TOOLS, copy, ignore=shutil.ignore_patterns("__pycache__"))
            target = os.path.join(copy, "agent_harness", *filename.split("/"))
            with open(target, encoding="utf-8") as handle:
                source = handle.read()
            if source.count(old) != 1:
                print("MUTANT PATTERN NOT UNIQUE/FOUND: %s (%d)" % (label, source.count(old)))
                survivors.append(label + " (pattern)")
                continue
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(source.replace(old, new))
            env = dict(os.environ, AH_TOOLS_DIR=copy, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-m", "unittest", "-f", *modules_for(filename)],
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
