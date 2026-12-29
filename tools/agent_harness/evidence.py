"""Deterministic evidence verifier. Standard library only; never modifies evidence."""
import hashlib
import json
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext

from . import __version__, jsonutil
from .jsonutil import InputError, dec_str, is_int, is_number, to_decimal
from .safepath import PathRejected, canonical_key, read_evidence, split_relative

BUNDLE_VERSION = "ah.evidence.v1"
POLICY_VERSION = "ah.policy.v1"
RESULT_VERSION = "ah.verification-result.v1"
TEST_RESULTS_VERSION = "ah.test-results.v1"
MEASUREMENTS_VERSION = "ah.measurements.v1"

ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
COMMIT_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KINDS = ("test-results", "measurements", "job-results", "residue", "log", "other")
CLAIM_TYPES = ("outcome", "tests", "measurement_summary", "change", "jobs", "residue", "percentile", "check")
JOB_RESULTS_VERSION = "ah.job-results.v1"
RESIDUE_VERSION = "ah.residue.v1"
CHECK_STATUSES = ("PASS", "FAIL", "NOT_RUN")
MAX_COUNT = 10 ** 12

EXIT_CODES = {"VERIFIED": 0, "FAILED": 1, "INPUT_INVALID": 2, "INSUFFICIENT_EVIDENCE": 3, "INTERRUPTED": 4}

DEFAULT_POLICY = {
    "schemaVersion": POLICY_VERSION,
    "requiredClaims": ["outcome"],
    "requiredEvidenceKinds": [],
    "passRequiresEvidenceKinds": ["test-results"],
    "passRequiresMinPassedTests": 1,
    "requiredChecks": [],
    "minPercentileTailSamples": 1,
    "minSamples": 3,
    "percentDecimals": 2,
    "percentTolerance": "0.01",
    "valueTolerance": "0",
    "maxEvidenceBytes": 16 * 1024 * 1024,
    "allowDuplicateContent": False,
    "requireExpectedIdentity": False,
}


# ---------------------------------------------------------------- validation
class _Errors:
    def __init__(self):
        self.items = []

    def add(self, where, message):
        self.items.append("%s: %s" % (where, message))


def _check_keys(obj, where, required, optional, errors):
    if not isinstance(obj, dict):
        errors.add(where, "must be an object")
        return False
    for key in required:
        if key not in obj:
            errors.add(where, "missing required field '%s'" % key)
    for key in obj:
        if key not in required and key not in optional:
            errors.add(where, "unknown field '%s'" % key)
    return True


def _check_id(value, where, errors):
    if not isinstance(value, str) or not ID_RE.match(value):
        errors.add(where, "must match %s" % ID_RE.pattern)


def _check_count(value, where, errors):
    if not is_int(value) or value < 0 or value > MAX_COUNT:
        errors.add(where, "must be a non-negative integer")


def _check_number(value, where, errors):
    if not is_number(value):
        errors.add(where, "must be a finite JSON number")


def _parse_time(value):
    if not isinstance(value, str) or not re.search(r"(Z|[+-]\d\d:\d\d)$", value):
        raise ValueError("timestamp needs an explicit offset or Z")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def validate_bundle(bundle):
    errors = _Errors()
    if not _check_keys(
        bundle, "bundle",
        ("schemaVersion", "runId", "taskId", "projectId", "commitSha", "run", "evidence", "claims"), (), errors,
    ):
        raise InputError("; ".join(errors.items))
    if bundle.get("schemaVersion") != BUNDLE_VERSION:
        errors.add("schemaVersion", "must be '%s'" % BUNDLE_VERSION)
    for key in ("runId", "taskId", "projectId"):
        if key in bundle:
            _check_id(bundle[key], key, errors)
    if "commitSha" in bundle and (not isinstance(bundle["commitSha"], str) or not COMMIT_RE.match(bundle["commitSha"])):
        errors.add("commitSha", "must be 40 or 64 lowercase hex characters")

    run = bundle.get("run")
    if _check_keys(run, "run", ("status", "exitCode", "startedAt", "finishedAt"), (), errors):
        if run.get("status") not in ("COMPLETED", "INTERRUPTED"):
            errors.add("run.status", "must be COMPLETED or INTERRUPTED")
        if "exitCode" in run and run["exitCode"] is not None and (
            not is_int(run["exitCode"]) or not -(2 ** 31) <= run["exitCode"] < 2 ** 32
        ):
            errors.add("run.exitCode", "must be an integer or null")
        for key in ("startedAt", "finishedAt"):
            if key in run:
                try:
                    _parse_time(run[key])
                except (ValueError, TypeError) as exc:
                    errors.add("run.%s" % key, str(exc))

    evidence = bundle.get("evidence")
    if not isinstance(evidence, list):
        errors.add("evidence", "must be an array")
    else:
        for i, entry in enumerate(evidence):
            where = "evidence[%d]" % i
            if not _check_keys(entry, where, ("id", "kind", "path", "sha256"), ("role", "origin"), errors):
                continue
            _check_id(entry.get("id"), where + ".id", errors)
            if entry.get("kind") not in KINDS:
                errors.add(where + ".kind", "must be one of %s" % ", ".join(KINDS))
            if not isinstance(entry.get("path"), str):
                errors.add(where + ".path", "must be a string")
            if not isinstance(entry.get("sha256"), str) or not SHA_RE.match(entry["sha256"]):
                errors.add(where + ".sha256", "must be 64 lowercase hex characters")
            role = entry.get("role", "current")
            if role not in ("current", "baseline"):
                errors.add(where + ".role", "must be current or baseline")
            if role == "baseline":
                if _check_keys(entry.get("origin"), where + ".origin", ("runId", "commitSha"), (), errors):
                    _check_id(entry["origin"].get("runId"), where + ".origin.runId", errors)
                    if not isinstance(entry["origin"].get("commitSha"), str) or not COMMIT_RE.match(entry["origin"]["commitSha"]):
                        errors.add(where + ".origin.commitSha", "must be 40 or 64 lowercase hex characters")
            elif "origin" in entry:
                errors.add(where + ".origin", "only allowed with role baseline")

    claims = bundle.get("claims")
    if not isinstance(claims, list):
        errors.add("claims", "must be an array")
    else:
        for i, claim in enumerate(claims):
            where = "claims[%d]" % i
            ctype = claim.get("type") if isinstance(claim, dict) else None
            if ctype not in CLAIM_TYPES:
                errors.add(where + ".type", "must be one of %s" % ", ".join(CLAIM_TYPES))
                continue
            if ctype == "outcome":
                if _check_keys(claim, where, ("type", "status"), (), errors) and claim.get("status") not in ("PASS", "FAIL"):
                    errors.add(where + ".status", "must be PASS or FAIL")
            elif ctype == "tests":
                if _check_keys(claim, where, ("type", "evidenceId", "passed", "failed", "skipped"), (), errors):
                    _check_id(claim.get("evidenceId"), where + ".evidenceId", errors)
                    for key in ("passed", "failed", "skipped"):
                        if key in claim:
                            _check_count(claim[key], "%s.%s" % (where, key), errors)
            elif ctype == "measurement_summary":
                if _check_keys(claim, where, ("type", "evidenceId", "min", "max", "median"), (), errors):
                    _check_id(claim.get("evidenceId"), where + ".evidenceId", errors)
                    for key in ("min", "max", "median"):
                        if key in claim:
                            _check_number(claim[key], "%s.%s" % (where, key), errors)
            elif ctype == "jobs":
                if _check_keys(claim, where, ("type", "evidenceId", "total", "succeeded", "failed"), (), errors):
                    _check_id(claim.get("evidenceId"), where + ".evidenceId", errors)
                    for key in ("total", "succeeded", "failed"):
                        if key in claim:
                            _check_count(claim[key], "%s.%s" % (where, key), errors)
            elif ctype == "residue":
                if _check_keys(claim, where, ("type", "evidenceId", "clean"), (), errors):
                    _check_id(claim.get("evidenceId"), where + ".evidenceId", errors)
                    if type(claim.get("clean")) is not bool:
                        errors.add(where + ".clean", "must be a boolean")
            elif ctype == "percentile":
                if _check_keys(claim, where, ("type", "evidenceId", "percentile", "value"), (), errors):
                    _check_id(claim.get("evidenceId"), where + ".evidenceId", errors)
                    _check_number(claim.get("percentile"), where + ".percentile", errors)
                    _check_number(claim.get("value"), where + ".value", errors)
                    if is_number(claim.get("percentile")) and not 0 < to_decimal(claim["percentile"]) < 100:
                        errors.add(where + ".percentile", "must be greater than 0 and less than 100")
            elif ctype == "check":
                if _check_keys(claim, where, ("type", "name", "status"), ("evidenceId",), errors):
                    if not isinstance(claim.get("name"), str) or not ID_RE.match(claim["name"]):
                        errors.add(where + ".name", "must match %s" % ID_RE.pattern)
                    if claim.get("status") not in CHECK_STATUSES:
                        errors.add(where + ".status", "must be one of %s" % ", ".join(CHECK_STATUSES))
                    if "evidenceId" in claim:
                        _check_id(claim["evidenceId"], where + ".evidenceId", errors)
            else:
                if _check_keys(claim, where, ("type", "baselineEvidenceId", "candidateEvidenceId", "claimedChangePercent"), (), errors):
                    _check_id(claim.get("baselineEvidenceId"), where + ".baselineEvidenceId", errors)
                    _check_id(claim.get("candidateEvidenceId"), where + ".candidateEvidenceId", errors)
                    if "claimedChangePercent" in claim:
                        _check_number(claim["claimedChangePercent"], where + ".claimedChangePercent", errors)
    if errors.items:
        raise InputError("; ".join(errors.items[:20]) + ("; ..." if len(errors.items) > 20 else ""))


def load_policy(obj):
    """Merge a user policy over defaults; return an effective policy with Decimals."""
    policy = dict(DEFAULT_POLICY)
    if obj is not None:
        errors = _Errors()
        if not isinstance(obj, dict):
            raise InputError("policy must be an object")
        for key in obj:
            if key not in DEFAULT_POLICY:
                errors.add("policy", "unknown field '%s'" % key)
        policy.update(obj)
        if policy.get("schemaVersion") != POLICY_VERSION:
            errors.add("policy.schemaVersion", "must be '%s'" % POLICY_VERSION)
        for key in ("requiredClaims",):
            val = policy[key]
            if not isinstance(val, list) or any(v not in CLAIM_TYPES for v in val):
                errors.add("policy." + key, "must be a list of claim types")
        val = policy["requiredChecks"]
        if not isinstance(val, list) or any(not isinstance(v, str) or not ID_RE.match(v) for v in val):
            errors.add("policy.requiredChecks", "must be a list of check names")
        if not is_int(policy["minPercentileTailSamples"]) or policy["minPercentileTailSamples"] < 1:
            errors.add("policy.minPercentileTailSamples", "must be an integer >= 1")
        for key in ("requiredEvidenceKinds", "passRequiresEvidenceKinds"):
            val = policy[key]
            if not isinstance(val, list) or any(v not in KINDS for v in val):
                errors.add("policy." + key, "must be a list of evidence kinds")
        if not is_int(policy["passRequiresMinPassedTests"]) or policy["passRequiresMinPassedTests"] < 0:
            errors.add("policy.passRequiresMinPassedTests", "must be an integer >= 0")
        if not is_int(policy["minSamples"]) or policy["minSamples"] < 1:
            errors.add("policy.minSamples", "must be an integer >= 1")
        if not is_int(policy["percentDecimals"]) or not 0 <= policy["percentDecimals"] <= 10:
            errors.add("policy.percentDecimals", "must be an integer 0..10")
        if not is_int(policy["maxEvidenceBytes"]) or policy["maxEvidenceBytes"] < 1:
            errors.add("policy.maxEvidenceBytes", "must be a positive integer")
        for key in ("allowDuplicateContent", "requireExpectedIdentity"):
            if type(policy[key]) is not bool:
                errors.add("policy." + key, "must be a boolean")
        for key in ("percentTolerance", "valueTolerance"):
            try:
                tol = policy[key] if isinstance(policy[key], Decimal) else Decimal(str(policy[key]))
                if not tol.is_finite() or tol < 0:
                    raise ValueError
            except Exception:
                errors.add("policy." + key, "must be a non-negative decimal")
        if errors.items:
            raise InputError("; ".join(errors.items))
    for key in ("percentTolerance", "valueTolerance"):
        policy[key] = policy[key] if isinstance(policy[key], Decimal) else Decimal(str(policy[key]))
    return policy


def policy_view(policy):
    view = dict(policy)
    for key in ("percentTolerance", "valueTolerance"):
        view[key] = dec_str(policy[key])
    return view


# ------------------------------------------------------------------ results
class _Result:
    def __init__(self):
        self.checks = []
        self.warnings = []
        self.recomputed = {"measurements": {}, "changes": []}

    def add(self, check_id, status, code, message, expected=None, actual=None):
        entry = {"id": check_id, "status": status, "code": code, "message": message}
        if expected is not None:
            entry["expected"] = expected
        if actual is not None:
            entry["actual"] = actual
        self.checks.append(entry)

    def passed(self, check_id, message):
        self.add(check_id, "PASS", "OK", message)


def _percent(baseline, candidate, direction, decimals):
    with localcontext() as ctx:
        ctx.prec = 60
        if direction == "lower_is_better":
            raw = (baseline - candidate) / baseline * 100
        else:
            raw = (candidate - baseline) / baseline * 100
        return raw.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def _median(sorted_values):
    n = len(sorted_values)
    mid = n // 2
    if n % 2:
        return sorted_values[mid]
    with localcontext() as ctx:
        ctx.prec = 60
        return (sorted_values[mid - 1] + sorted_values[mid]) / 2


def _parse_test_results(content):
    errors = _Errors()
    if _check_keys(content, "test-results", ("schemaVersion", "runId", "commitSha", "passed", "failed", "skipped"), ("total",), errors):
        if content.get("schemaVersion") != TEST_RESULTS_VERSION:
            errors.add("schemaVersion", "must be '%s'" % TEST_RESULTS_VERSION)
        for key in ("passed", "failed", "skipped") + (("total",) if "total" in content else ()):
            if key in content:
                _check_count(content[key], key, errors)
        if not errors.items and "total" in content and content["total"] != content["passed"] + content["failed"] + content["skipped"]:
            errors.add("total", "does not equal passed + failed + skipped")
    return errors.items


def _parse_jobs(content):
    errors = _Errors()
    if _check_keys(content, "job-results", ("schemaVersion", "runId", "commitSha", "jobs"), (), errors):
        if content.get("schemaVersion") != JOB_RESULTS_VERSION:
            errors.add("schemaVersion", "must be '%s'" % JOB_RESULTS_VERSION)
        jobs = content.get("jobs")
        if not isinstance(jobs, list) or len(jobs) > 1_000_000:
            errors.add("jobs", "must be an array")
        else:
            for i, job in enumerate(jobs):
                if not isinstance(job, dict) or set(job) != {"id", "status"} or not isinstance(job["id"], str) or job["status"] not in ("succeeded", "failed"):
                    errors.add("jobs[%d]" % i, "must be {id, status: succeeded|failed}")
                    break
    return errors.items


def _parse_residue(content):
    errors = _Errors()
    if _check_keys(content, "residue", ("schemaVersion", "runId", "commitSha", "checks"), (), errors):
        if content.get("schemaVersion") != RESIDUE_VERSION:
            errors.add("schemaVersion", "must be '%s'" % RESIDUE_VERSION)
        checks = content.get("checks")
        if not isinstance(checks, list) or not checks:
            errors.add("checks", "must be a non-empty array (an empty residue scan proves nothing)")
        else:
            for i, check in enumerate(checks):
                if (not isinstance(check, dict) or not {"name", "count"} <= set(check) or set(check) - {"name", "count", "structural"}
                        or not isinstance(check["name"], str) or not is_int(check["count"]) or check["count"] < 0
                        or ("structural" in check and type(check["structural"]) is not bool)):
                    errors.add("checks[%d]" % i, "must be {name, count >= 0[, structural: bool]}")
                    break
    return errors.items


def _percentile_nearest_rank(sorted_values, percent):
    """Nearest-rank percentile: the value at rank ceil(p/100 * n)."""
    with localcontext() as ctx:
        ctx.prec = 60
        rank = (percent / 100 * len(sorted_values)).to_integral_value(rounding="ROUND_CEILING")
    return sorted_values[max(int(rank), 1) - 1]


def _min_samples_for_percentile(percent, tail):
    with localcontext() as ctx:
        ctx.prec = 60
        return int((Decimal(100) / (Decimal(100) - percent) * tail).to_integral_value(rounding="ROUND_CEILING"))


def _parse_measurements(content, min_samples):
    errors = _Errors()
    if _check_keys(content, "measurements", ("schemaVersion", "runId", "commitSha", "metric", "unit", "direction", "samples"), (), errors):
        if content.get("schemaVersion") != MEASUREMENTS_VERSION:
            errors.add("schemaVersion", "must be '%s'" % MEASUREMENTS_VERSION)
        for key in ("metric", "unit"):
            if not isinstance(content.get(key), str) or not content[key]:
                errors.add(key, "must be a non-empty string")
        if content.get("direction") not in ("lower_is_better", "higher_is_better"):
            errors.add("direction", "must be lower_is_better or higher_is_better")
        samples = content.get("samples")
        if not isinstance(samples, list) or any(not is_number(s) for s in samples):
            errors.add("samples", "must be an array of finite numbers")
        elif len(samples) > 1_000_000:
            errors.add("samples", "too many samples")
    return errors.items


def verify(bundle, evidence_root, policy, expect_run_id=None, expect_commit=None):
    """Verify a validated bundle. Returns the verification-result dict."""
    res = _Result()
    run = bundle["run"]

    # --- identity anchors supplied out of band
    if expect_run_id is None and expect_commit is None:
        msg = "no expected runId/commit supplied; identity is not anchored out of band"
        if policy["requireExpectedIdentity"]:
            res.add("identity.expected", "INSUFFICIENT", "EXPECTED_IDENTITY_NOT_SUPPLIED", msg)
        else:
            res.add("identity.expected", "SKIPPED", "EXPECTED_IDENTITY_NOT_SUPPLIED", msg)
            res.warnings.append(msg)
    else:
        if expect_run_id is not None:
            if expect_run_id == bundle["runId"]:
                res.passed("identity.expected_run_id", "bundle runId equals expected runId")
            else:
                res.add("identity.expected_run_id", "FAIL", "EXPECTED_RUN_ID_MISMATCH", "bundle runId differs from expected", expect_run_id, bundle["runId"])
        if expect_commit is not None:
            if expect_commit == bundle["commitSha"]:
                res.passed("identity.expected_commit", "bundle commitSha equals expected commit")
            else:
                res.add("identity.expected_commit", "FAIL", "EXPECTED_COMMIT_MISMATCH", "bundle commitSha differs from expected", expect_commit, bundle["commitSha"])

    # --- run facts
    if _parse_time(run["finishedAt"]) < _parse_time(run["startedAt"]):
        res.add("run.time_order", "FAIL", "TIME_ORDER_INVALID", "finishedAt is earlier than startedAt")
    else:
        res.passed("run.time_order", "finishedAt is not earlier than startedAt")
    if run["status"] == "INTERRUPTED":
        res.add("run.status", "INTERRUPTED", "RUN_INTERRUPTED", "run was interrupted; results are incomplete")
    else:
        res.passed("run.status", "run completed")
        if run["exitCode"] is None:
            res.add("run.exit_code", "INSUFFICIENT", "EXIT_CODE_MISSING", "completed run has no exit code")
        else:
            res.passed("run.exit_code", "exit code recorded: %d" % run["exitCode"])

    # --- evidence files
    loaded = {}
    seen_ids, seen_paths, seen_hashes = {}, {}, {}
    for entry in bundle["evidence"]:
        eid = entry["id"]
        cid = "evidence.%s" % eid
        if eid in seen_ids:
            res.add(cid + ".duplicate", "FAIL", "DUPLICATE_EVIDENCE_ID", "evidence id registered more than once")
            continue
        seen_ids[eid] = True
        state = {"entry": entry, "status": "BAD", "content": None, "sha256": None}
        loaded[eid] = state
        try:
            key = canonical_key(split_relative(entry["path"]))
        except PathRejected as exc:
            res.add(cid + ".path", "FAIL", exc.code, "%s: %r" % (exc, entry["path"]))
            continue
        if key in seen_paths:
            res.add(cid + ".duplicate", "FAIL", "DUPLICATE_EVIDENCE_PATH", "same file registered as '%s' and '%s'" % (seen_paths[key], eid))
            continue
        seen_paths[key] = eid
        try:
            data = read_evidence(evidence_root, entry["path"], policy["maxEvidenceBytes"])
        except FileNotFoundError:
            state["status"] = "MISSING"
            res.add(cid + ".file", "INSUFFICIENT", "EVIDENCE_FILE_MISSING", "evidence file not found: %s" % entry["path"])
            continue
        except PathRejected as exc:
            res.add(cid + ".path", "FAIL", exc.code, "%s: %r" % (exc, entry["path"]))
            continue
        except OSError as exc:
            res.add(cid + ".file", "FAIL", "EVIDENCE_CONTENT_INVALID", "cannot read evidence: %s" % exc.__class__.__name__)
            continue
        digest = hashlib.sha256(data).hexdigest()
        state["sha256"] = digest
        if digest != entry["sha256"]:
            res.add(cid + ".integrity", "FAIL", "HASH_MISMATCH", "SHA-256 differs from the bundle", entry["sha256"], digest)
            continue
        res.passed(cid + ".integrity", "SHA-256 matches")
        if data and digest in seen_hashes and not policy["allowDuplicateContent"]:  # empty logs (e.g. two silent commands) are not copies
            res.add(cid + ".duplicate", "FAIL", "DUPLICATE_EVIDENCE_CONTENT", "identical content registered as '%s' and '%s'" % (seen_hashes[digest], eid))
            continue
        seen_hashes.setdefault(digest, eid)

        kind = entry["kind"]
        if kind in ("log", "other"):
            state["status"] = "OK"
            continue
        try:
            content = jsonutil.loads(data)
        except InputError as exc:
            res.add(cid + ".content", "FAIL", "EVIDENCE_CONTENT_INVALID", str(exc))
            continue
        problems = (_parse_test_results(content) if kind == "test-results" else _parse_jobs(content) if kind == "job-results"
                    else _parse_residue(content) if kind == "residue" else _parse_measurements(content, policy["minSamples"]))
        if problems:
            res.add(cid + ".content", "FAIL", "EVIDENCE_CONTENT_INVALID", "; ".join(problems[:5]))
            continue
        if kind == "measurements" and len(content["samples"]) < policy["minSamples"]:
            res.add(cid + ".content", "FAIL", "TOO_FEW_SAMPLES", "%d samples, policy requires %d" % (len(content["samples"]), policy["minSamples"]))
            continue
        want_run = entry["origin"]["runId"] if entry.get("role") == "baseline" else bundle["runId"]
        want_commit = entry["origin"]["commitSha"] if entry.get("role") == "baseline" else bundle["commitSha"]
        if content["runId"] != want_run:
            res.add(cid + ".identity", "FAIL", "RUN_ID_MISMATCH", "evidence belongs to a different run", want_run, content["runId"])
            continue
        if content["commitSha"] != want_commit:
            res.add(cid + ".identity", "FAIL", "COMMIT_MISMATCH", "evidence belongs to a different commit", want_commit, content["commitSha"])
            continue
        res.passed(cid + ".identity", "runId and commitSha match")
        state["content"] = content
        state["status"] = "OK"

    present_kinds = {s["entry"]["kind"] for s in loaded.values() if s["status"] == "OK"}
    for kind in policy["requiredEvidenceKinds"]:
        if kind not in present_kinds:
            res.add("policy.evidence_kind.%s" % kind, "INSUFFICIENT", "REQUIRED_EVIDENCE_KIND_MISSING", "no usable evidence of required kind '%s'" % kind)
        else:
            res.passed("policy.evidence_kind.%s" % kind, "usable evidence of kind present")

    # --- claims
    def lookup(claim_id, evidence_id, kind):
        """Return usable content, or None after recording why not."""
        state = loaded.get(evidence_id)
        if state is None:
            res.add(claim_id, "INSUFFICIENT", "DANGLING_EVIDENCE_REF", "claim references unregistered evidence '%s'" % evidence_id)
            return None
        if state["entry"]["kind"] != kind:
            res.add(claim_id, "FAIL", "EVIDENCE_KIND_MISMATCH", "evidence '%s' has kind '%s', claim needs '%s'" % (evidence_id, state["entry"]["kind"], kind))
            return None
        if state["status"] == "MISSING":
            res.add(claim_id, "INSUFFICIENT", "EVIDENCE_FILE_MISSING", "evidence '%s' file is missing" % evidence_id)
            return None
        if state["status"] != "OK":
            res.add(claim_id, "FAIL", "EVIDENCE_UNUSABLE", "evidence '%s' failed integrity or content checks" % evidence_id)
            return None
        return state["content"]

    def measurement_stats(evidence_id, content):
        values = sorted(to_decimal(s) for s in content["samples"])
        stats = {"count": len(values), "min": values[0], "max": values[-1], "median": _median(values)}
        res.recomputed["measurements"][evidence_id] = {
            "metric": content["metric"], "unit": content["unit"], "direction": content["direction"],
            "count": stats["count"], "min": dec_str(stats["min"]), "median": dec_str(stats["median"]), "max": dec_str(stats["max"]),
        }
        return stats

    claim_types_present = set()
    for index, claim in enumerate(bundle["claims"]):
        ctype = claim["type"]
        claim_types_present.add(ctype)
        cid = "claim.%d.%s" % (index, ctype)
        if ctype == "outcome":
            if claim["status"] != "PASS":
                res.passed(cid, "FAIL outcome claimed; conservative, not contradiction-checked")
                continue
            problem = None
            if run["status"] != "COMPLETED":
                problem = ("FAIL", "OUTCOME_CONTRADICTED", "PASS claimed but the run was interrupted")
            elif run["exitCode"] is None:
                problem = ("INSUFFICIENT", "EXIT_CODE_MISSING", "PASS claimed but no exit code was recorded")
            elif run["exitCode"] != 0:
                problem = ("FAIL", "OUTCOME_CONTRADICTED", "PASS claimed but exit code is %d" % run["exitCode"])
            else:
                for eid, state in loaded.items():
                    content = state["content"]
                    if state["status"] == "OK" and state["entry"].get("role", "current") == "current":
                        if state["entry"]["kind"] == "job-results" and any(j["status"] != "succeeded" for j in content["jobs"]):
                            problem = ("FAIL", "OUTCOME_CONTRADICTED", "PASS claimed but job evidence '%s' records failed jobs" % eid)
                            break
                        if state["entry"]["kind"] == "residue" and any(c["count"] > 0 and not c.get("structural", False) for c in content["checks"]):
                            problem = ("FAIL", "OUTCOME_CONTRADICTED", "PASS claimed but residue evidence '%s' records leftovers" % eid)
                            break
                    if state["entry"]["kind"] == "test-results" and state["status"] == "OK" and state["entry"].get("role", "current") == "current" and content["failed"] > 0:
                        problem = ("FAIL", "OUTCOME_CONTRADICTED", "PASS claimed but evidence '%s' records %d failed test(s)" % (eid, content["failed"]))
                        break
            if problem is None:
                usable = {s["entry"]["kind"] for s in loaded.values() if s["status"] == "OK" and s["entry"].get("role", "current") == "current"}
                for kind in policy["passRequiresEvidenceKinds"]:
                    if kind not in usable:
                        problem = ("INSUFFICIENT", "REQUIRED_EVIDENCE_KIND_MISSING", "PASS claimed without usable current evidence of kind '%s'" % kind)
                        break
            if problem is None and "test-results" in policy["passRequiresEvidenceKinds"]:
                passed_total = sum(s["content"]["passed"] for s in loaded.values()
                                   if s["entry"]["kind"] == "test-results" and s["status"] == "OK" and s["entry"].get("role", "current") == "current")
                if passed_total < policy["passRequiresMinPassedTests"]:
                    problem = ("INSUFFICIENT", "NO_PASSING_TESTS", "PASS claimed but the test evidence records %d passed test(s); policy requires at least %d" % (passed_total, policy["passRequiresMinPassedTests"]))
            if problem:
                res.add(cid, *problem)
            else:
                res.passed(cid, "PASS claim is consistent with exit code and test evidence")
        elif ctype == "tests":
            content = lookup(cid, claim["evidenceId"], "test-results")
            if content is None:
                continue
            claimed = {k: claim[k] for k in ("passed", "failed", "skipped")}
            actual = {k: content[k] for k in ("passed", "failed", "skipped")}
            if claimed != actual:
                res.add(cid, "FAIL", "TEST_COUNT_MISMATCH", "claimed counts differ from evidence", claimed, actual)
            else:
                res.passed(cid, "test counts match evidence")
        elif ctype == "measurement_summary":
            content = lookup(cid, claim["evidenceId"], "measurements")
            if content is None:
                continue
            stats = measurement_stats(claim["evidenceId"], content)
            diffs = {}
            for key in ("min", "max", "median"):
                if abs(to_decimal(claim[key]) - stats[key]) > policy["valueTolerance"]:
                    diffs[key] = {"claimed": dec_str(to_decimal(claim[key])), "recomputed": dec_str(stats[key])}
            if diffs:
                res.add(cid, "FAIL", "STAT_MISMATCH", "claimed statistics differ from raw samples", None, diffs)
            else:
                res.passed(cid, "min, max, median match raw samples")
        elif ctype == "jobs":
            content = lookup(cid, claim["evidenceId"], "job-results")
            if content is None:
                continue
            actual = {"total": len(content["jobs"]), "succeeded": sum(1 for j in content["jobs"] if j["status"] == "succeeded")}
            actual["failed"] = actual["total"] - actual["succeeded"]
            claimed = {k: claim[k] for k in ("total", "succeeded", "failed")}
            if claimed != actual:
                res.add(cid, "FAIL", "JOB_COUNT_MISMATCH", "claimed job counts differ from the job records", claimed, actual)
            else:
                res.passed(cid, "job counts match the job records (%d failed)" % actual["failed"])
        elif ctype == "residue":
            content = lookup(cid, claim["evidenceId"], "residue")
            if content is None:
                continue
            leftovers = {c["name"]: c["count"] for c in content["checks"] if c["count"] > 0 and not c.get("structural", False)}
            if claim["clean"] != (not leftovers):
                res.add(cid, "FAIL", "RESIDUE_MISMATCH", "claimed residue state differs from the scan", "clean" if claim["clean"] else "not clean", leftovers or "clean")
            else:
                res.passed(cid, "residue state matches the scan")
        elif ctype == "percentile":
            content = lookup(cid, claim["evidenceId"], "measurements")
            if content is None:
                continue
            values = sorted(to_decimal(s) for s in content["samples"])
            percent = to_decimal(claim["percentile"])
            needed = _min_samples_for_percentile(percent, policy["minPercentileTailSamples"])
            if len(values) < needed:
                res.add(cid, "FAIL", "PERCENTILE_SAMPLE_TOO_SMALL",
                        "p%s needs at least %d samples to be more than the maximum; %d recorded" % (dec_str(percent), needed, len(values)))
                continue
            value = _percentile_nearest_rank(values, percent)
            if abs(to_decimal(claim["value"]) - value) > policy["valueTolerance"]:
                res.add(cid, "FAIL", "STAT_MISMATCH", "claimed percentile differs from raw samples (nearest-rank)", dec_str(to_decimal(claim["value"])), dec_str(value))
            else:
                res.passed(cid, "p%s matches raw samples (nearest-rank, n=%d)" % (dec_str(percent), len(values)))
        elif ctype == "check":
            if claim["status"] != "PASS":
                res.passed(cid, "check '%s' reported as %s (not counted as a pass)" % (claim["name"], claim["status"]))
                continue
            if "evidenceId" not in claim:
                res.add(cid, "INSUFFICIENT", "CHECK_PASS_WITHOUT_EVIDENCE", "check '%s' is reported PASS without any evidence" % claim["name"])
                continue
            state = loaded.get(claim["evidenceId"])
            if state is None:
                res.add(cid, "INSUFFICIENT", "DANGLING_EVIDENCE_REF", "check references unregistered evidence '%s'" % claim["evidenceId"])
            elif state["status"] == "MISSING":
                res.add(cid, "INSUFFICIENT", "EVIDENCE_FILE_MISSING", "evidence for check '%s' is missing" % claim["name"])
            elif state["status"] != "OK":
                res.add(cid, "FAIL", "EVIDENCE_UNUSABLE", "evidence for check '%s' failed integrity or content checks" % claim["name"])
            elif state["entry"]["kind"] == "test-results" and (state["content"]["failed"] > 0 or state["content"]["passed"] < 1):
                res.add(cid, "FAIL", "CHECK_CONTRADICTED", "check '%s' reported PASS but its test evidence has %d failed and %d passed" % (
                    claim["name"], state["content"]["failed"], state["content"]["passed"]))
            else:
                res.passed(cid, "check '%s' PASS is backed by usable evidence" % claim["name"])
        else:
            base = lookup(cid, claim["baselineEvidenceId"], "measurements")
            cand = lookup(cid, claim["candidateEvidenceId"], "measurements")
            if base is None or cand is None:
                continue
            if (base["metric"], base["unit"], base["direction"]) != (cand["metric"], cand["unit"], cand["direction"]):
                res.add(cid, "FAIL", "METRIC_MISMATCH", "baseline and candidate differ in metric, unit, or direction")
                continue
            b_stats = measurement_stats(claim["baselineEvidenceId"], base)
            c_stats = measurement_stats(claim["candidateEvidenceId"], cand)
            if b_stats["median"] <= 0:
                res.add(cid, "FAIL", "BASELINE_ZERO_OR_NEGATIVE", "baseline median %s makes a percent change undefined" % dec_str(b_stats["median"]))
                continue
            percent = _percent(b_stats["median"], c_stats["median"], base["direction"], policy["percentDecimals"])
            res.recomputed["changes"].append({
                "claimIndex": index, "metric": base["metric"], "direction": base["direction"],
                "baselineMedian": dec_str(b_stats["median"]), "candidateMedian": dec_str(c_stats["median"]),
                "changePercent": dec_str(percent), "decimals": policy["percentDecimals"], "rounding": "ROUND_HALF_UP",
            })
            claimed = to_decimal(claim["claimedChangePercent"])
            if abs(claimed - percent) > policy["percentTolerance"]:
                res.add(cid, "FAIL", "CHANGE_MISMATCH", "claimed change differs from recomputed change (positive = improvement)", dec_str(claimed), dec_str(percent))
            else:
                res.passed(cid, "change percent matches recomputation (%s%%)" % dec_str(percent))

    for name in policy["requiredChecks"]:
        claimed = [c for c in bundle["claims"] if c["type"] == "check" and c["name"] == name]
        cid = "policy.check.%s" % name
        if not claimed or all(c["status"] == "NOT_RUN" for c in claimed):
            res.add(cid, "INSUFFICIENT", "REQUIRED_CHECK_NOT_RUN", "required check '%s' was not run or not reported" % name)
        elif any(c["status"] == "FAIL" for c in claimed):
            res.add(cid, "FAIL", "REQUIRED_CHECK_FAILED", "required check '%s' failed" % name)
        elif not any(c["status"] == "PASS" and "evidenceId" in c for c in claimed):
            res.add(cid, "INSUFFICIENT", "CHECK_PASS_WITHOUT_EVIDENCE", "required check '%s' has no evidence-backed PASS" % name)
        else:
            res.passed(cid, "required check '%s' present" % name)

    for ctype in policy["requiredClaims"]:
        if ctype not in claim_types_present:
            res.add("policy.claim.%s" % ctype, "INSUFFICIENT", "REQUIRED_CLAIM_MISSING", "required claim type '%s' was not submitted" % ctype)
        else:
            res.passed("policy.claim.%s" % ctype, "required claim type present")

    return _finish(bundle, policy, res)


def _finish(bundle, policy, res):
    statuses = {c["status"] for c in res.checks}
    if "FAIL" in statuses:
        status = "FAILED"
    elif "INTERRUPTED" in statuses:
        status = "INTERRUPTED"
    elif "INSUFFICIENT" in statuses:
        status = "INSUFFICIENT_EVIDENCE"
    else:
        status = "VERIFIED"
    return {
        "schemaVersion": RESULT_VERSION,
        "verifierVersion": __version__,
        "status": status,
        "exitCode": EXIT_CODES[status],
        "runId": bundle["runId"], "taskId": bundle["taskId"], "projectId": bundle["projectId"], "commitSha": bundle["commitSha"],
        "policy": policy_view(policy),
        "policyDigest": policy_digest(policy),
        "checks": res.checks,
        "failureReasons": sorted({c["code"] for c in res.checks if c["status"] not in ("PASS", "SKIPPED")}),
        "recomputed": res.recomputed,
        "warnings": res.warnings,
    }


def policy_digest(policy):
    """SHA-256 of the canonical effective policy, so a controller can pin the policy it required."""
    canonical = json.dumps(policy_view(policy), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def input_invalid_result(message, warnings=None):
    return {
        "schemaVersion": RESULT_VERSION, "verifierVersion": __version__, "status": "INPUT_INVALID",
        "exitCode": EXIT_CODES["INPUT_INVALID"], "error": message, "checks": [], "failureReasons": ["INPUT_INVALID"],
        "recomputed": {"measurements": {}, "changes": []}, "warnings": warnings or [],
    }
