# Docs

Guide to this folder and to how work on Living Genie is planned, branched, and released.

## Layout

| Path | What it holds |
| --- | --- |
| [architecture.md](architecture.md) | Current-state technical architecture. Kept up to date as designs land. |
| [roadmap.md](roadmap.md) | What's planned, grouped by version. Entries link the PRDs targeted at that version. |
| [prd/](prd/) | One PRD per requirement (feature or fix): `prd/<slug>.md`. |
| [design/](design/) | Optional architecture design & decisions per requirement: `design/<slug>.md`. |
| [execution/](execution/) | One execution plan per requirement: `execution/<slug>.md`. |
| [release-notes/](release-notes/) | User-facing summary per release: `release-notes/vX.Y.Z.md`. |
| [archive/](archive/) | Per-version requirements and execution plans from v0.1.0–v0.5.0, before this workflow. Read-only history. |
| [ollama-model-evaluation.md](ollama-model-evaluation.md) | How to evaluate a candidate Ollama model on your hardware. |

`<slug>` is a short kebab-case name for the requirement (e.g. `langchain-multi-provider`). The
same slug is used for the PRD, design doc, execution plan, and branch name, so everything for one
requirement is easy to find.

## Branching model

```
master   ← default branch; only receives develop at release time
  ↑
develop  ← integration branch; every feature/fix PR targets it
  ↑
feature/<slug>, fix/<slug>  ← one branch per requirement, cut from develop
```

## Requirement lifecycle

1. **PRD** — write `prd/<slug>.md` and get it reviewed before anything else.
2. **Design** (optional) — if the requirement adds components, changes the data model or APIs,
   or involves choosing between approaches, write `design/<slug>.md` and get it reviewed. Skip
   for small features and fixes.
3. **Execution plan** — write `execution/<slug>.md` and get it reviewed.
4. **Branch** — update `develop` and cut `feature/<slug>` or `fix/<slug>` from it:
   ```sh
   git checkout develop && git pull
   git checkout -b feature/<slug>
   ```
   Commit the PRD, design doc, and plan first on that branch.
5. **Implement** — use conventional commits (`feat(scope): …`, `fix(scope): …`, `docs: …`),
   tick off the plan's checklists as you go, and update `architecture.md` in the same branch
   if the design changes it.
6. **Merge** — push and open a PR with base `develop` (`gh pr create --base develop`). Once it's
   reviewed and merged, delete the branch.

## Releasing

When `develop` is stable:

1. Write `release-notes/vX.Y.Z.md`, update `roadmap.md` and `CHANGELOG.md` on `develop`.
2. Open a PR from `develop` into `master`, merge it, and tag the merge commit `vX.Y.Z`.

## Doc outlines

### PRD — `prd/<slug>.md`

- **Background / problem** — why this is needed.
- **Target version** — which roadmap version it belongs to.
- **Goals** and **Non-goals**.
- **Functional requirements** / user stories — numbered so plans and tests can reference them.
- **Acceptance criteria** — the checklist that decides "done".
- **Open questions**.

### Design — `design/<slug>.md`

- **Context** — link to the PRD and the parts of `architecture.md` affected.
- **Proposed design** — components, data model, APIs, flows (diagrams welcome).
- **Alternatives considered**.
- **Decisions** — each with its rationale.
- **Consequences** — trade-offs, migrations, follow-ups.

### Execution plan — `execution/<slug>.md`

- Links to the PRD (and design doc, if any).
- Ordered sections, each with a `- [ ]` checklist and the requirements it maps to.
- **Test plan** — unit, integration, and e2e coverage.
- **Verification walkthrough** — the manual end-to-end check against the acceptance criteria,
  run on the scratch stack (see the root `CLAUDE.md`), never against real dev data.
