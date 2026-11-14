# luucycle roster format

Read this file before resolving, creating, reading, or updating the personal roster. Agent IDs are stable references shared by the roster and roles files.

Use `/luucycle roster add` for new entries and `/luucycle roster edit [agent|cli]` ([ROSTER-EDIT.md](ROSTER-EDIT.md)) to reassess existing ones. Both reuse the proposal/plan/apply contract below; approval belongs to the branch, not to the writer script.

## Storage scope

`<roster-dir>` is the current user's `~/.agents/luucycle/`, resolved by
`roster.py` from the user home independently of the working directory and skill
installation. Every roster CLI result includes its absolute `roster_dir`; use
that same target for previews and readback. `ROSTER.md`, `ROLES.md`, and
`WARNINGS.md` live together there. Roster commands work outside a Git repository.
An explicitly set `HOME` must be a non-empty absolute path; otherwise roster and
Doctor commands reject it before reading files or running diagnostics. Only an
absent `HOME` uses the platform's home-directory lookup.

`ROSTER.md` records this user's CLI/model facts; `ROLES.md` records their shared
role defaults. Project instructions, task constraints, budgets and approvals
still apply within each project/run; shared eligibility grants no permission.
Use the existing selection constraints for a project's explicit exclusions.
Keep project documents, tracker setup, worktrees and run receipts in their own
project scope. An execution host needs its own verified environment.

Existing repository-local `.agents/luucycle/` files are legacy data: leave them
unchanged and do not load, merge, copy, or fall back to them automatically. If the
personal roster is absent, recommend `/luucycle roster add`. When the user asks
to import old entries, inspect the named source only, reverify its facts, and
present the normal global add/edit previews for approval; retain the source.

## ROSTER.md

Create `<roster-dir>/ROSTER.md` with this header:

```md
# luucycle Roster

Current worker facts. Each Agent ID appears once.

## Agents
```

Add or update agents in this exact form:

```md
### <agent-id>

- CLI: `<product name>`
- Orca Agent: `<exact Orca launch alias>`
- Command: `<executable>`
- Invocation: `<non-model subcommand and argument template>`
- Model: `<exact model ID or auto-default>`
- Model Flag: `<flag template or none - reason>`
- Bypass Flag: `<flag template or none - reason>`
- Cost: `low|medium|high`
- Enabled: `true|false`
- Verified: `<YYYY-MM-DD; evidence source>`
```

The heading is the stable Agent ID used by role references, selection, task records,
and reports. Use `<cli>:<model>` when possible and update the existing entry when
its facts change. It is an identifier, not an Orca launch argument.

`Orca Agent` is optional for legacy readability. When present, put it immediately
after `CLI`. Record the exact alias documented by the selected executable's
version-matched guide/help. For example, Agent ID `agy:gemini-3.1-pro` may explicitly
record `Orca Agent: antigravity`. Pass `antigravity`, never the stable ID or its
`agy` prefix, as Orca's `--agent`. `CLI` is a human-facing product label and
`Command` is the worker executable; neither establishes the launch alias.
Missing, unknown, or malformed aliases remain readable but cannot pass launch
preflight. Add the field only through an approved roster update after discovery;
diagnostics never infer or repair it.

## ROLES.md

Create `<roster-dir>/ROLES.md` with this exact table. Write every plausible assignment as `<agent-id>@<fit>`, separated by `<br>`. Fit is a decimal greater than `0` and at most `1`, with at most two decimal places; it ranks aptitude for that role and says nothing about permissions. The selector tries the highest fit first and preserves table order for ties.

```md
# luucycle Roles

| Role | When | Context to inject | Output format | Eligible agents (`agent@fit`, highest first) |
| --- | --- | --- | --- | --- |
| `verifier` | double-checks, review passes, gate passes | diff + checklist + routed skill verdict rules | `path:line: severity: problem. fix.` | |
| `builder` | feature work, TDD, mid-complexity implementation | task + routed skill + target files + conventions | files touched, change, verification, risk | |
| `architect` | systemic refactors and deep debugging | full context + routed skill + constraints + stakes | approach, files, risks, effort | |
| `researcher` | full-codebase or primary-source research | sources + routed skill + question | synthesis with precise sources | |
| `scaffolder` | boilerplate, scripts, docs, easy tasks | raw task + routed skill | delivered files + verification | |
```

Every enabled Agent ID appears in at least one role. Every role lists at least one enabled Agent ID before it can be selected. Omit an agent from a role only when it cannot plausibly perform that role; runtime inability is handled by the approved fallback rather than predicted through permission metadata.

## Script Contracts

`scripts/roster.py` owns mechanical validation, listing, selection, planning, and applying:

```bash
python3 "<skill-root>/scripts/roster.py" check --json
python3 "<skill-root>/scripts/roster.py" list --json
python3 "<skill-root>/scripts/roster.py" select --json [--max-cost low|medium|high] [--avoid <agent-id>]... [--avoid-cli <cli>]... <role>
python3 "<skill-root>/scripts/roster.py" plan --json <proposal.json>
python3 "<skill-root>/scripts/roster.py" apply --json <plan.json>
```

`check` returns `status`, `agents`, `enabled_agents`, `roles`, `errors`, and `warnings` when files exist; missing files return `status`, `errors`, and `warnings`.

`list` returns `status`, `agents`, `errors`, and `warnings`. Each agent has `agent_id`, `orca_agent`, `cli`, `model`, `cost`, `enabled`, `roles`, `role_fit`, and `verified`. `orca_agent` is JSON `null` when the optional field is absent.

`select` returns `status`, `role`, `max_cost`, `primary`, `fallback`, `contracts`, `skipped`, `errors`, and `warnings` on success. It filters for enabled role eligibility and the cost ceiling, then ranks by descending role fit, preserving table order for ties. Cost is a ceiling, not a penalty against higher fit. `--avoid` excludes an exact Agent ID and `--avoid-cli` an exact CLI product label from both primary and fallback; repeat either flag for multiple explicit user exclusions. The primary is the highest-ranked remaining agent. The fallback is the next-ranked distinct Agent ID, including on the same CLI. Each selection is independent of previous task assignments. The selector never relaxes explicit exclusions: no remaining candidate returns `FAIL` (exit 1), with errors and skipped reasons but no assignments or contracts. Permission metadata is neither recorded nor compared.

Each contract has `agent_id`, `orca_agent`, `cli`, `command`, `invocation`, `model`, `model_flag`, `resolved_model_flag`, `bypass_flag`, `resolved_bypass_flag`, `role_fit`, `cost`, `enabled`, `verified`, and `command_preview`. `skipped` records `avoided` and `cli_avoided` alongside `unknown`, `disabled`, and `cost>...`. Validation warnings are preserved; `warnings` additionally reports no distinct eligible fallback within the selection constraints. A missing fallback leaves `fallback` and its contract `null` and the selection `PASS` (exit 0). Repeated agents and shared CLIs add no selection warning; see RULES rules 3 and 15 for fallback risk and assignment policy.

`plan` accepts:

```json
{"version":1,"roster":[{"agent_id":"<id>","cli":"<product>","orca_agent":"<exact Orca alias>","command":"<executable>","invocation":"<args>","model":"<model>","model_flag":"<template or none - reason>","bypass_flag":"<template or none - reason>","cost":"low|medium|high","enabled":"true|false","verified":"<YYYY-MM-DD; evidence>"}],"roles":{"builder":["<agent-id>@<fit>"]}}
```

`plan` returns `status`, `plan_version` (2), `roster_dir`, `proposal`, `base_hashes`, `expected_hashes`, `previews`, `changes`, `validation`, `errors`, and `warnings`. `apply` accepts that full plan, verifies the exact target and base hashes under an exclusive writer lock, writes only `ROSTER.md` and `ROLES.md`, and returns `status`, `written`, `expected_hashes`, `validation`, `errors`, and `warnings`.

Old repo-targeted CLI arguments and version-1 plans are rejected; regenerate the
plan against the personal target. Proposal JSON stays at version 1.

Legacy roster formats remain readable: an unscored role assignment behaves as fit `1.0`, and `Permission Profile` is ignored. The next approved roster render omits that legacy field; selection never uses it.

`orca_agent` is optional in proposals too; omit it for a legacy entry instead of
inventing a value. Plan/render/apply preserve an explicit alias. Selection
contracts expose both `agent_id` and `orca_agent` (or `null`) without deriving one
from the other. `select` ranks roster facts only: its `PASS` and `command_preview`
are neither Orca launch proof nor permission to skip task preflight.

### Shared writer lock

Writers of existing personal files share `<roster-dir>/.roster-write.lock`.
Acquire it with `os.open` using `O_CREAT | O_EXCL | O_WRONLY` and mode `0o600`
before rereading the approved baseline. Keep the lock through comparison and
writes, then release only the lock acquired by this operation in `finally`.
`apply` implements this protocol for roster/role plans; an approved WARNINGS
promotion must use it too, including its readback within the same operation.
If that guarded operation cannot be provided, keep the promotion as a proposal.

A busy lock rejects the write without changing files. Release an owned lock
before requesting a revised approval. After a crashed writer, inspect the files
and confirm no writer is active before an explicitly authorized lock removal and
a newly reviewed plan. The lock coordinates these writers only; it does not make
two file replacements crash-atomic or fence manual editors.

### Free per-agent launch preflight

Before dispatch, validate every selected primary/fallback by **roster Agent ID**:

```bash
python3 -B "<skill-root>/scripts/doctor.py" "<repo-root>" --scope task --json --selected-agent '<primary-agent-id>' --selected-agent '<fallback-agent-id>'
```

Omit a nonexistent fallback. `--selected-agent` is repeatable and is not Orca's
`--agent`: it names exact stable roster IDs. Every selected ID must be enabled,
role-mapped, and have passing `cli.<agent-id>` and `launch.<agent-id>` checks.
Doctor rejects `enabled_available` and `selected` as Agent IDs because those
literal names belong to diagnostic aggregates; unknown IDs cannot borrow their
passing aggregate results. Preserve the source ID in the error instead of
rewriting or inferring a replacement.
An unproven selected alias/model/CLI makes `launch.selected` fail and the task
`BLOCKED`. A broken unselected entry remains an optional per-agent diagnostic;
another healthy agent can still be used. Core uses the CLI aggregate for minimum
readiness and reports free launch coverage as advisory, so legacy rosters without
aliases remain usable for diagnosis. No aggregate combines one agent's CLI with
another agent's launch preflight to claim a ready worker.

Doctor reuses its single selected Orca executable, reads `skills get orca-cli
--json`, then `orchestration worker-start --help`. Alias and model-forwarding
evidence comes from that build's help, not ID prefixes or a hardcoded alias
catalog. Unrecognized help stays fail-closed. Worker help probes use only help
arguments; diagnostics never launch a worker, open/restart Orca, or change config.

The observed help documents opaque model forwarding for Claude, Codex, Cursor,
Antigravity, and Muse, and model-only forwarding for OMP. Doctor accepts these
only while the selected help supplies that evidence. A config-only launcher such
as ZCode cannot satisfy an exact model request. OpenCode/OpenCode2 exact-model
selection stays `UNKNOWN` here: it additionally requires an existing worktree,
verified execution-host CLI, and available model; generic `--model` help proves
none of those conditions. Explicit `Model: auto-default` means use the agent's
own default and omit the native `--model` argument; never forward the literal
`auto-default` string or silently replace an exact model with a default.

These are **free preflight checks, not successful launch proofs**. A passing
record leaves execution-host enablement, credentials, credits, actual model
availability, host-version compatibility, and the resulting launch unverified.
Read the eventual authoritative Orca launch receipt before claiming a worker
started with the requested alias/model; compare `launch.requested` with
`launch.effective`, not requested arguments alone. Remote-host readiness is not established
by this local help/CLI diagnostic.

## WARNINGS.md

Create `<roster-dir>/WARNINGS.md` with:

```md
# luucycle WARNINGS

Reusable CLI/agent lessons across projects, scoped to their evidence and context.

_None yet._
```

Keep project-specific lessons in the run receipt or an explicitly approved project document. Promote only lessons reusable across projects, with no project secrets or unnecessary project details.

Give each targeted entry a descriptive heading and separate these fields:

- **Observation**: the observed symptom or behavior, distinct from interpretation.
- **Context**: CLI/agent, version, and relevant environment; mark unavailable facts
  as `unknown`.
- **Evidence**: a reference to existing evidence supporting the observation;
  omit secrets and raw logs.
- **Cause**: an established cause with its evidential basis, or an explicitly
  labeled hypothesis or `unknown`.
- **Workaround and limits**: the observed workaround or `none`, its applicability
  and unverified limits. A successful outcome does not establish causality.
