"""`ah profile ...` commands."""
import json
import sys

from . import jsonutil, profile as prof
from .jsonutil import InputError

MAX_FILE = 4 * 1024 * 1024


def load(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE + 1)
    except OSError as exc:
        raise InputError("cannot read profile '%s': %s" % (path, exc.__class__.__name__))
    if len(data) > MAX_FILE:
        raise InputError("profile is larger than %d bytes" % MAX_FILE)
    return prof.validate_profile(jsonutil.loads(data))


def _dump(obj):
    return json.dumps(obj, indent=2, sort_keys=True)


def cmd_validate(args):
    try:
        profile = load(args.profile)
    except InputError as exc:
        sys.stderr.write("profile validate: input error: %s\n" % exc)
        return 2
    _, digest = prof.effective_policy(profile)
    sys.stdout.write("Profile %s %s [%s]: valid\n  profile digest: %s\n  policy digest:  %s\n" % (
        profile["profileId"], profile["version"], profile["status"], prof.profile_digest(profile), digest))
    if profile["status"] != "APPROVED":
        sys.stdout.write("  note: DRAFT profiles are refused by `profile check-spec`; the project owner must set APPROVED.\n")
    return 0


def cmd_digest(args):
    try:
        profile = load(args.profile)
    except InputError as exc:
        sys.stderr.write("profile digest: input error: %s\n" % exc)
        return 2
    policy, digest = prof.effective_policy(profile)
    sys.stdout.write(_dump({"profileDigest": prof.profile_digest(profile), "policyDigest": digest}) + "\n")
    return 0


def cmd_policy(args):
    """Write the profile's verification policy as a standalone ah.policy.v1 file (for `evidence verify --policy`)."""
    try:
        profile = load(args.profile)
    except InputError as exc:
        sys.stderr.write("profile policy: input error: %s\n" % exc)
        return 2
    policy, digest = prof.effective_policy(profile)
    text = _dump(prof._plain_policy(profile["evidence"]["policy"])) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        sys.stdout.write("wrote %s (policy digest %s)\n" % (args.output, digest))
    else:
        sys.stdout.write(text)
    return 0


def cmd_check_spec(args):
    try:
        profile = load(args.profile)
        spec = jsonutil.loads(open(args.spec, "rb").read())
    except (InputError, OSError) as exc:
        sys.stderr.write("profile check-spec: input error: %s\n" % exc)
        return 2
    problems = prof.check_workflow_spec(profile, spec, args.expect_profile_digest)
    sys.stdout.write(_dump({"ok": not problems, "problems": problems}) + "\n")
    return 0 if not problems else 5


def register(top):
    group = top.add_parser("profile", help="project profiles").add_subparsers(dest="command", required=True)
    v = group.add_parser("validate")
    v.add_argument("profile")
    v.set_defaults(func=cmd_validate)
    d = group.add_parser("digest")
    d.add_argument("profile")
    d.set_defaults(func=cmd_digest)
    pol = group.add_parser("policy", help="export the profile's verification policy")
    pol.add_argument("profile")
    pol.add_argument("--output")
    pol.set_defaults(func=cmd_policy)
    c = group.add_parser("check-spec", help="refuse workflow specs that would let the agent weaken verification")
    c.add_argument("profile")
    c.add_argument("spec")
    c.add_argument("--expect-profile-digest", help="digest supplied by the project owner, independent of the profile file")
    c.set_defaults(func=cmd_check_spec)
