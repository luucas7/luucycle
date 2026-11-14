# luucycle doctor report

Read this file only for explicit `/luucycle doctor`, after completing the checks in `DOCTOR.md`.

Present one compact table:

| Component | Status | Evidence | Next action |
| --- | --- | --- | --- |

Use `PASS`, `WARN`, `FAIL`, or `UNKNOWN`. Evidence names the observed file, binary, skill, role, or error; an unexecuted check is `UNKNOWN`.

Show the resolved personal `roster_dir` and project path (or no project). Without a project, mark Feature alignment and UI work `UNKNOWN` with `project not selected`; their checks were not run. Do not request project setup to complete a personal audit. With a project, report these readiness scopes:

- **Implementation:** runtime, orchestration, skills, and roles required by the stated task; without a task, use the core path.
- **Feature alignment:** `grill-with-docs`, `to-spec`, `to-tickets`, and a configured tracker.
- **UI work:** UI implementation readiness, impeccable, and its initialized design context.

Use the readiness states defined in `DOCTOR.md` and state which tasks remain runnable. For every gap, give the smallest applicable repair command:

- runtime or skills → `/luucycle init`, or start Orca when installed but stopped;
- missing roster or new CLI/model coverage → `/luucycle roster add`;
- stale or incorrect existing entry → `/luucycle roster edit [agent|cli]` ([ROSTER-EDIT.md](ROSTER-EDIT.md)); malformed files still require a reported diagnosis rather than an automatic repair;
- project tracker or design context → `/luucycle init project`, whose branch chooses the necessary setup command.

When every scope is ready, state that directly without proposing setup work.

**Completion criterion:** all three scopes have a readiness state, every gap has a concrete next action, and every reported status is backed by check evidence.
