# luucycle init

Branch of luucycle for **bootstrapping the personal environment** from any directory, including `~`, without a Git repository. Run it only for `/luucycle init`; otherwise [HELP.md](HELP.md) may recommend it.

Resolve `<skill-root>` as this file's directory and `<roster-dir>` through [the storage contract](ROSTER-FORMAT.md#storage-scope). Project setup is a separate explicit `/luucycle init project` invocation.

## Steps

1. **Resolve the Orca prerequisite.** When the `orchestration` skill is installed, read it before running Orca. Otherwise use its safe bootstrap order: `ORCA_CLI_COMMAND` value → `orca-dev` when `ORCA_DEV_REPO_ROOT` is set → `orca-ide` on Linux → `orca` elsewhere. Reuse the selected executable for every command.
   - `command -v <resolved executable>` must succeed.
   - `<resolved executable> status --json` must report a running runtime; start it only after user approval.
   - `<resolved executable> skills get orchestration` must return the version-matched guide. Treat only an explicit “unknown command” response as an old-CLI case and follow the installed orchestration skill's bounded fallback; report every other failure verbatim.

   If Orca is absent, stop and direct the user to https://www.onorca.dev. On Linux outside an Orca-managed terminal, bare `orca` is never the selected executable.

2. **Resolve the manifest.** The table below records the expected first-party source and candidate install command for every dependency. Before presenting a missing dependency, verify its current command with installed CLI help or current first-party documentation and record the evidence date. When the source cannot be verified, report `UNKNOWN` and ask the user for the authoritative source.

| Source | Candidate install command | Why |
| --- | --- | --- |
| `npx skills` (prereq) | `npx skills ...` | The skills installer itself (no setup needed - npx fetches it) |
| Orca (REQUIRED - step 1) | Orca IDE, or the resolved executable's `serve` command for headless use | The coordination runtime; luucycle cannot dispatch without it |
| `mattpocock/skills` | `npx skills@latest add mattpocock/skills --global` (interactive: take the engineering + productivity sets, make sure `setup-matt-pocock-skills` is one of them) | spec/tickets/implement/tdd/code-review/grilling/triage/research and the rest of the engineering flow |
| `pbakaus/impeccable` | `npx impeccable install` | The UI Gatekeeper (`IMPLEMENT.md` Gatekeeper step) |
| `stablyai/orca` | `npx skills add https://github.com/stablyai/orca --skill orchestration --global` | Mandatory worker orchestration (dispatches, `worker_done`) |
| `stablyai/orca` | `npx skills add https://github.com/stablyai/orca --skill orca-cli --global` | Worktrees, terminals, full handoffs |

   Headless hosts may use `<resolved executable> skills install --skill orchestration` instead of `npx skills add`; confirm the exact command from the version-matched guide first.

3. **Confirm and install.** Inspect user-level installations, then present only the missing entries, verified install commands, evidence, and scopes. Propose user-level installation; verify each installer's global option rather than assuming it. A project-only copy does not satisfy personal installation. Wait for approval, then run only the approved commands and preserve the user's scope choices.

4. **Verify personal dependencies.** Run `python3 -B "<skill-root>/scripts/doctor.py" --scope complete --json` without a repository argument. Verify every approved dependency's user-level installation and report any missing entry. Retry an approved failed install command at most once; if verification still fails, stop with the evidence. Roster failures are expected until step 5. No project setup command is run here.

5. **Reuse or bootstrap the personal roster.** Run `python3 -B "<skill-root>/scripts/roster.py" check --json`. Reuse a valid roster unchanged. When the personal directory is absent, run the bare `roster add` branch ([ROSTER-ADD.md](ROSTER-ADD.md)) once to inventory every installed worker CLI and propose the initial previews. With partial, malformed, or empty existing files, report their exact state and the scoped add/edit repair instead of overwriting or copying a project roster. An empty roster is blocking (RULES rule 10).

6. **Run the final personal audit.** Repeat Doctor Complete without a repository argument. Report personal dependencies, workers and unresolved gaps. Project readiness is unassessed here. Recommend `/luucycle init project` from a target repository when the user wants project setup; personal init does not wait for that separate invocation.

**Completion criterion:** the resolved Orca runtime and version-matched orchestration guide are available, every approved user-level install is verified, at least one personal worker is enabled, CLI-verified and role-mapped, and remaining personal gaps are explicit. Project artifacts are outside this branch's scope.
