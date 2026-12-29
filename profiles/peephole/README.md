# Peephole profile and importer (DRAFT)

Project-specific material kept apart from agent-harness core (`tools/`). The profile is a **draft** written from observed evidence; the project owner must review it and set `status` to `APPROVED` before any workflow may rely on it.

| File | Purpose |
| --- | --- |
| `profile.json` | `ah.profile.v1` draft: verification commands, required evidence and policy, performance rule, resource limits, approvals, role scopes, protected paths |
| `importer.py` | reads a Peephole evidence group **read only** and writes a new directory with an `ah.evidence.v1` bundle, derived evidence, and `import-report.json` |
| `audit.py` | import and verify in one step with the profile's policy |
| `negative_controls.py` | inserts known defects into temporary copies and checks that the audit notices |

```text
python profiles/peephole/audit.py --evidence-root <peephole evidence dir> --group P2B --out <new dir outside the evidence> \
    --git-repo <path or wsl:<distro>:<path> of the Peephole checkout>      # read-only git, only to expand short commit ids
python profiles/peephole/negative_controls.py --evidence-root <dir> --group P2B --work <scratch dir> --git-repo ...
python tools/ah.py profile validate profiles/peephole/profile.json
```

The importer refuses an output directory inside the evidence root, never edits the verification policy, and expands commit ids only through `git rev-parse` and `git diff --name-only`. Results and limits: `docs/AH_05_PEEPHOLE_AUDIT.md`.
