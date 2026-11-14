# luucycle init project

Prepare the current project's product, design and tracker context. Run only for
`/luucycle init project`; [INIT.md](INIT.md) owns personal installation and roster
bootstrap.

## Steps

1. **Resolve the project.** Resolve `<repo-root>` with `git rev-parse --show-toplevel`.
   Outside a repository, ask for the target project and stop. Inspect the project's
   instructions and installed setup skills. If a required setup skill is missing,
   recommend `/luucycle init` and stop that setup. Reuse the personal roster through
   [the storage contract](ROSTER-FORMAT.md#storage-scope).

2. **Inspect, then hand off user-invoked setup.** Before recommending either setup command, read its installed skill and inspect the current project's existing artifacts read-only.
   - For Impeccable, inspect at minimum the resolved `PRODUCT.md`, `DESIGN.md`, and `.impeccable/`. Apply the installed Impeccable skill's own validity and conditionality rules; absence of an artifact that the skill makes optional is not by itself an incomplete setup.
   - For Matt Pocock, derive the complete expected artifact set, content checks, and conditional artifacts from the installed `setup-matt-pocock-skills` skill on every run. Do not substitute a Luucycle-invented checklist.

   Treat each setup independently. When its artifacts are already present and valid, report it briefly as already satisfied, do not recommend its init command, and continue. Only when its artifacts are absent or incomplete, present the exact next command (`/impeccable init` or `/setup-matt-pocock-skills`) and wait for its result instead of simulating the invocation. Handle at most one pending command at a time; on resume, repeat the read-only inspection before deciding whether that setup is satisfied. This gate never overwrites, regenerates, updates, or repairs an existing artifact. A setup the user defers leaves only its readiness scope degraded.

3. **Verify the project.** Run Doctor Task scope for the setup skills actually
   selected, with `<repo-root>`, then Complete scope for the project. Report the
   implementation, feature-alignment and UI readiness from [DOCTOR.md](DOCTOR.md).
   Missing personal workers go to `roster add`; this branch never creates a local
   roster or changes the shared one.

**Completion criterion:** every selected project setup is verified or explicitly
deferred, existing artifacts are preserved, and readiness names any remaining
personal or project gap.
