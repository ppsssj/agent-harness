# AH-11 Cogic Adoption Plan (AH-10 preparation: read-only survey and design)

Nothing was modified in any Cogic checkout: only `git --no-optional-locks` reads, `ls`, `grep` and read-only `gh pr list`. No AI was run on Cogic, no code was written for it, no command of its profile was run.

## 1. What exists (facts read from the repositories)

| Item | Finding |
| --- | --- |
| Product repository | `github.com/ppsssj/Cogic`, VS Code extension (TypeScript host in `src/`, React webview in `webview-ui/`), version 0.3.0 |
| Frozen research version | tag `v0.3.0` (`b17213f`); local detached checkout `C:\dev\cogic-v030` at the 0.3.0 freeze merge; its VSIX and the study results are declared unchanged by the project's own docs |
| Development branch | `feat/post-study-preparation`, pushed, HEAD `d49af85` (2026-12-28); the active working tree (`C:\dev\Cogic`) is on it and clean. A second tree (`C:\dev\work\cogic`) is on the same branch at an older commit; `Cogic-P4-restored` is a restored research snapshot on a `perf/p12e5...` branch; `cogic-vscode-sandbox` holds VS Code profiles (launch scripts for fixed, density, adaptive and v0.3.0). **Same-name trees were not touched or compared beyond reading HEAD and cleanliness.** |
| Open PRs | 24 open (an earlier count of 25 was a miscount, corrected in AH-11; mostly draft research and experiment branches, e.g. #107 adaptive semantic zoom experiment, #101 architecture health, #93 guarded layout, #34 VS Code performance); none is the development branch |
| Agent files | **no `AGENTS.md`, no `skills/` in Cogic**; documentation lives in `docs/` (post-study, product-refinement, thesis-experiments, p18 to p25 records) |
| Build and test commands (package.json) | `lint` (eslint src), `lint:webview`, `compile` (`tsc -p ./`, writes `out/`), `test` (`scripts/run-vscode-tests.mjs`: downloads and starts a VS Code test instance), `build:all`, `benchmark:cache`, `package:vsix`, `publish:marketplace`, `test:vsix`; CI workflows are per research phase (p20 to p25, `review-vsix`) |
| Verification state (project's own docs) | host suite 663 passing, lint 0 errors and 7 warnings; branch status record `POST-STUDY-STATUS.md`; the P25 maintenance backlog lists 8 legacy CI jobs failing and unrepaired, CI Linux only |
| Boundary analysis engine / UI | `src/analyzer`, `src/architecture`, `src/runtime`, `src/shared` (graph payload and exports) against `webview-ui/src` and `src/webview`, `src/panel`; `GraphPayload` and the Analyzer are the research-relevant contract (COMP-S3 added the only optional `GraphEdge.sites[]` field) |
| Research and baselines | `docs/thesis-experiments/**`, `docs/post-study/**` evidence, `docs/product-refinement/**`, `experiments/`, `test-workspace/`: protected in the profile |
| Survey | **no survey data in the repository**; the project's status doc says the author will supply it. The user's note says collection is in progress. Nothing here uses survey content; survey input stays an interim signal and is not a conclusion |

## 2. Candidate improvements: resolved or open on the development branch

Status is taken from `docs/post-study/*` and the commit log; "UNVERIFIED" means the repository does not settle it.

| Candidate | Resolved on the branch | Open |
| --- | --- | --- |
| Reference badge and Inspector | Inspector exists with a `references` edge kind and a `ReferenceContext` component; COMP-S3 adds call-site lists and exact line/column jump in the Inspector and export | a distinct "Reference badge" feature: **UNVERIFIED** (not found by name; needs the owner's definition) |
| Relationship expression in the graph | edge labels (drawn size, repair, leaders), centred group labels that protect routes, call sites kept per relation without extra edges | React Flow parity (no leaders, no zoom-scaled centred label, no edge fade in the wipe) |
| Density-aware Semantic Zoom | `density` (B6) and `adaptive` (D1/D2) policies as hidden settings, Wipe Reveal, Focus Detail, Multi-Focus; React Flow D2 verified | default stays `fixed`; whether D2 becomes default is an owner decision (recommended: not yet); D2 layer-switch worst frame 117 to 150 ms against 67 to 117 ms |
| Caller direction and relationship navigation | focus neighbourhood and Multi-Focus exist (`focusNeighborhood.test.ts`) | a caller/callee direction control: **UNVERIFIED** |
| Large-graph rendering performance | formal run, 650-node and Hono projects, 3 repetitions: same frame class (p95 about 16.8 ms) | one transition-start hitch at 650 nodes; GPU memory and texture cost not measured |
| Navigation UX and legibility | AH-LABEL-01 9/9, camera 11/11, navigation 13/13, 15/15 on React Flow | D-FRAME-01 (portrait framing) not reproduced and open; Show state survives Generate and Root Select (owner policy); filter leaves a hidden card's Focus entry |
| Analysis accuracy | COMP-S3 evaluation 18 of 19 facts recovered | the remaining fact (T1) stays IDE-assisted; `sites[]` payload +15 to 18 percent |

## 3. Scoring (1 low to 5 high; user value and verifiability high is good, difficulty, research impact and cost high is bad)

Scores are my estimates from the records above, not measurements, and the survey could move the user-value column.

| Candidate task | User value | Difficulty | Research impact | Verifiability | Dev cost | Note |
| --- | --- | --- | --- | --- | --- | --- |
| A. Analysis engine: compress `GraphEdge.sites[]` (file path once per edge) with a lossless round trip | 2 | 2 | 2 (touches an optional payload field on the branch, not v0.3.0) | **5** (relation sets identical to v0.3.0, ACC-02 12/12 and payload bytes are existing deterministic checks) | 2 | owner decision 2 of the status doc |
| A2. Recover the fact T1 | 3 | 4 | 3 | 3 | 4 | needs analysis of why it is IDE-only |
| B. Performance: remove the D2 transition-start hitch | 3 | 4 | 1 | 2 (needs a real WebView profile on a machine with GPU; frame times are noisy) | 4 | profile first |
| C. Graph UI: React Flow zoom-scaled centred label | 2 | 3 | 1 | 3 (geometry probes exist) | 3 | parity only |
| C2. Graph UI: caller/callee direction control in Focus | 4 (hypothesis, survey needed) | 3 | 1 | 3 | 3 | not defined in the repo |

## 4. Recommendation for AH-11

**First task: A, `sites[]` compression**, as the one task in which a program can decide success: relation sets and exported facts must equal the pre-change output (existing checks), the payload must get smaller (a measured number, no promised percentage), no UI is touched, v0.3.0 and its baselines stay untouched (the profile protects them), and the survey build is not involved. **Precondition:** the owner decides item 2 of `POST-STUDY-STATUS.md` (compress or not) and whether the Graph Data export keeps its field names; if the owner prefers a UI task, C2 is the candidate once the survey defines the need, and B only after a profile. A product-visible change needs no release: the branch stays unreleased, nothing is published.

## 5. Safe operating rules for the Cogic runs (AH-11)

1. Work only in a **fresh clone of the pushed development branch at a pinned commit** (`d49af85` or later by the owner's choice) on a new branch; never in `C:\dev\Cogic`, `C:\dev\work\cogic`, `C:\dev\cogic-v030` or the sandbox profiles.
2. The profile `profiles/cogic/profile.json` is **DRAFT**: lint, webview lint, `tsc --noEmit` and the VS Code host suite (`npm test`, heavy, needs an approval and downloads VS Code). The runner cannot parse its Mocha output (the check is exit-code only), so test counts are not evidence until a parser exists: a prerequisite for a full evidence bundle.
3. Protected paths (profile): study and baseline docs, experiments, `test-workspace`, packaging scripts, manifests, the licence, workflows, evidence. Implementer write scope is `src/**` and `webview-ui/src/**` (a task narrows it further).
4. No release, VSIX, Marketplace, tag, history rewrite, merge or change to the version or environment participants use; a Draft PR is the end point.
5. A hidden acceptance test and success criteria are written, validated against a reference implementation and mutants, hashed and committed before any model run (the AH-09 and AH-10 method). The Windows machine runs the VS Code test instance; CI is Linux only, so a Windows-only difference is possible and must be stated.
6. Budget and approvals for real AI calls for AH-11 are a new decision: AH-10's budget stays as approved and is not used for Cogic.

## 6. Not verified here

The survey content; the meaning of "Reference badge" and the caller-direction request; whether `npm test` passes on this machine today (not run); the real build and VSIX state; macOS and long-running behaviour (listed unverified by the project itself).
