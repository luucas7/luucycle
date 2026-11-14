"""Personal storage across projects; synthetic homes, no real runtime or roster."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/luucycle/scripts"
sys.path.insert(0, str(SCRIPTS))
import doctor
import roster


class GlobalRosterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.directory = roster.write_sample_repo(self.home)
        self.projects = [self.root / name for name in ("project-a", "project-b")]
        for project in self.projects:
            local = roster.write_sample_repo(project)
            (local / "ROSTER.md").write_text("legacy project data: preserve me\n")
        self.env = dict(os.environ, HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")

    def run_cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "roster.py"), *args],
                              env=self.env, cwd=cwd or self.home, text=True, capture_output=True)

    def test_listing_and_selection_are_identical_from_home_and_two_projects(self):
        for command in (("list",), ("select", "builder"), ("check",)):
            results = [self.run_cli(*command, "--json", cwd=cwd)
                       for cwd in [self.home, *self.projects]]
            self.assertEqual([result.returncode for result in results], [0, 0, 0])
            self.assertEqual(len({result.stdout for result in results}), 1)
            self.assertEqual(json.loads(results[0].stdout)["roster_dir"], str(self.directory))

    def test_missing_global_roster_never_falls_back_to_project(self):
        (self.directory / "ROSTER.md").unlink()
        result = self.run_cli("list", "--json", cwd=self.projects[0])
        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.directory / "ROSTER.md"), result.stdout)
        self.assertNotIn("legacy project data", result.stdout)

    def test_empty_or_relative_home_is_rejected_before_reading_a_project_roster(self):
        commands = (
            ("roster.py", "list", "--json"),
            ("check_roster.py", "--json"),
            ("doctor.py", "--scope", "core", "--json"),
        )
        for home in ("", ".", "relative-home"):
            for project in self.projects:
                for script, *args in commands:
                    with self.subTest(home=home, cwd=project, script=script):
                        result = subprocess.run(
                            [sys.executable, "-B", str(SCRIPTS / script), *args],
                            env=dict(self.env, HOME=home, CODEX_HOME=str(self.home / ".codex"),
                                     ORCA_CLI_COMMAND=str(self.root / "absent-orca")), cwd=project,
                            text=True, capture_output=True,
                        )
                        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                        self.assertIn("HOME must be a non-empty absolute path", result.stderr)
                        self.assertEqual(result.stdout, "")

    def test_doctor_rejects_invalid_home_before_diagnostics_and_missing_home_uses_system_default(self):
        with patch.object(doctor, "check_orca", side_effect=AssertionError("diagnostics ran before HOME validation")) as orca_check:
            with self.assertRaisesRegex(ValueError, "HOME must be a non-empty absolute path"):
                doctor.run_diagnostic(self.projects[0], "core", [], dict(self.env, HOME=""))
        orca_check.assert_not_called()
        with patch.object(roster.Path, "home", return_value=self.home):
            self.assertEqual(roster.roster_home({}), self.home)

    def test_old_repository_argument_is_rejected_without_mutation(self):
        before = {path: path.read_bytes() for path in self.directory.iterdir()}
        result = self.run_cli("check", "--json", str(self.projects[0]))
        self.assertEqual(result.returncode, 2)
        self.assertEqual({path: path.read_bytes() for path in self.directory.iterdir()}, before)

    def make_plan(self):
        entry = roster.parse_roster_document((self.directory / "ROSTER.md").read_text()).entries[0]
        proposed = roster.agent_to_proposal(entry)
        proposed["cost"] = "low"
        proposal = self.root / "proposal.json"
        proposal.write_text(json.dumps({"version": 1, "roster": [proposed]}))
        result = self.run_cli("plan", "--json", str(proposal), cwd=self.projects[0])
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        plan = self.root / "plan.json"
        plan.write_text(result.stdout)
        return plan

    def test_plan_from_one_project_applies_from_another_preserving_both_projects(self):
        before = {path: path.read_bytes() for project in self.projects for path in project.rglob("*") if path.is_file()}
        plan = self.make_plan()
        result = self.run_cli("apply", "--json", str(plan), cwd=self.projects[1])
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["written"], [str(self.directory / "ROSTER.md")])
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_plan_cannot_be_applied_to_another_home_with_identical_contents(self):
        plan = self.make_plan()
        other_home = self.root / "other-home"
        other = roster.write_sample_repo(other_home)
        before = {path: path.read_bytes() for path in other.iterdir()}
        self.env["HOME"] = str(other_home)
        result = self.run_cli("apply", "--json", str(plan))
        self.assertEqual(result.returncode, 1)
        self.assertIn("target", result.stdout)
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_active_writer_blocks_apply_without_removing_its_lock(self):
        plan = self.make_plan()
        lock = self.directory / ".roster-write.lock"
        lock.write_text("another writer")
        before = {path: path.read_bytes() for path in self.directory.iterdir()}
        result = self.run_cli("apply", "--json", str(plan))
        self.assertEqual(result.returncode, 1)
        self.assertIn("lock", result.stdout)
        self.assertEqual({path: path.read_bytes() for path in self.directory.iterdir()}, before)

    def test_reentrant_writer_is_rejected_before_the_first_writer_releases(self):
        plan = self.make_plan()
        original_write = roster.atomic_write_text
        concurrent = []

        def competing_write(path, text):
            concurrent.append(roster.apply_plan(self.home, str(plan)))
            original_write(path, text)

        with patch.object(roster, "atomic_write_text", side_effect=competing_write):
            result = roster.apply_plan(self.home, str(plan))
        self.assertEqual(result["status"], "PASS", result)
        self.assertEqual(len(concurrent), 1)
        self.assertEqual(concurrent[0]["status"], "FAIL")
        self.assertIn("lock", concurrent[0]["errors"][0])
        self.assertFalse((self.directory / ".roster-write.lock").exists())

    def test_failed_write_releases_owned_lock_and_preserves_roster(self):
        plan = self.make_plan()
        before = {path: path.read_bytes() for path in self.directory.iterdir()}
        with patch.object(roster, "atomic_write_text", side_effect=OSError("synthetic disk failure")), \
             self.assertRaisesRegex(OSError, "synthetic disk failure"):
            roster.apply_plan(self.home, str(plan))
        self.assertEqual({path: path.read_bytes() for path in self.directory.iterdir()}, before)

    def test_legacy_plan_version_is_rejected_without_changing_files(self):
        plan = self.make_plan()
        data = json.loads(plan.read_text())
        data["plan_version"] = 1
        plan.write_text(json.dumps(data))
        before = {path: path.read_bytes() for path in self.directory.iterdir()}
        result = self.run_cli("apply", "--json", str(plan))
        self.assertEqual(result.returncode, 1)
        self.assertIn("plan_version", result.stdout)
        self.assertEqual({path: path.read_bytes() for path in self.directory.iterdir()}, before)

    def test_symlinked_personal_storage_keeps_approved_target_consistent(self):
        actual = self.root / "personal-store"
        self.directory.rename(actual)
        self.directory.symlink_to(actual, target_is_directory=True)
        plan = self.make_plan()
        self.assertEqual(json.loads(plan.read_text())["roster_dir"], str(actual))
        result = self.run_cli("apply", "--json", str(plan))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_doctor_personal_scopes_accept_no_project_but_task_requires_one(self):
        for scope in ("core", "complete"):
            args = doctor.parse_args(["--scope", scope, "--json"])
            self.assertIsNone(args.repo_root)
        for scope in ("task",):
            with self.subTest(scope=scope), patch("sys.stderr"), self.assertRaises(SystemExit):
                doctor.parse_args(["--scope", scope, "--json"])

    def test_doctor_uses_same_global_roster_and_skips_project_checks_without_project(self):
        skill_root = SCRIPTS.parent
        payload, check = doctor.check_roster(skill_root, self.env)
        self.assertEqual(check["status"], "PASS", check)
        self.assertEqual(payload["roster_dir"], str(self.directory))
        with patch.object(doctor, "check_orca", return_value=([], None)), \
             patch.object(doctor, "check_enabled_clis", return_value=[]), \
             patch.object(doctor, "check_enabled_launches", return_value=[]), \
             patch.object(doctor, "check_project_setup") as project_check:
            result = doctor.run_diagnostic(None, "core", [], self.env)
        project_check.assert_not_called()
        self.assertIsNone(result["repo_root"])
        self.assertEqual(result["roster_dir"], str(self.directory))

    def test_doctor_reports_legacy_roster_but_reads_personal_agents_in_both_projects(self):
        with patch.object(doctor, "check_orca", return_value=([], None)), \
             patch.object(doctor, "check_enabled_clis", return_value=[]), \
             patch.object(doctor, "check_enabled_launches", return_value=[]):
            results = [doctor.run_diagnostic(project, "core", [], self.env) for project in self.projects]
        for result in results:
            checks = {item["check"]: item for item in result["check"]}
            self.assertEqual(result["roster_dir"], str(self.directory))
            self.assertEqual(checks["roster.validation"]["status"], "PASS")
            self.assertEqual(checks["roster.legacy_project"]["status"], "WARN")
        entries, errors = doctor.parse_roster_entries(self.env)
        self.assertEqual(errors, [])
        self.assertEqual({entry["agent_id"] for entry in entries},
                         {entry.agent_id for entry in roster.parse_roster_document((self.directory / "ROSTER.md").read_text()).entries})

    def test_personal_skill_discovery_cannot_be_satisfied_by_project_only_copy(self):
        doctor.write_skill(self.projects[0] / ".agents/skills/project-only", "project-only")
        doctor.write_skill(self.home / ".agents/skills/personal", "personal")
        env = dict(self.env, CODEX_HOME=str(self.home / ".codex"))
        personal, _ = doctor.discover_skills(None, env)
        project, _ = doctor.discover_skills(self.projects[0], env)
        self.assertIn("personal", personal)
        self.assertNotIn("project-only", personal)
        self.assertIn("project-only", project)


class GlobalScopeDocumentTests(unittest.TestCase):
    def test_init_routes_personal_and_project_setup_separately(self):
        skill = SCRIPTS.parent
        router = (skill / "SKILL.md").read_text()
        self.assertIn("| `/luucycle init project` |", router)
        self.assertIn("[INIT-PROJECT.md](INIT-PROJECT.md)", router)
        personal = (skill / "INIT.md").read_text()
        project = " ".join((skill / "INIT-PROJECT.md").read_text().split())
        self.assertIn("without a Git repository", personal)
        self.assertIn("Reuse a valid roster unchanged", personal)
        self.assertIn("without a repository argument", personal)
        self.assertNotIn("`PRODUCT.md`", personal)
        for requirement in ("git rev-parse --show-toplevel", "`PRODUCT.md`", "already present and valid",
                            "never overwrites", "never creates a local roster"):
            self.assertIn(requirement, project)

    def test_storage_is_canonical_and_retrospective_limits_global_promotion(self):
        skill = SCRIPTS.parent
        storage = (skill / "ROSTER-FORMAT.md").read_text()
        self.assertIn("~/.agents/luucycle/", storage)
        self.assertIn("do not load, merge, copy, or fall back", storage)
        for branch in ("INIT.md", "INIT-PROJECT.md", "ROSTER-ADD.md", "ROSTER-EDIT.md",
                       "ROSTER-LIST.md", "DOCTOR.md", "IMPLEMENT.md", "RULES.md"):
            self.assertIn("ROSTER-FORMAT.md#storage-scope", (skill / branch).read_text())
        retrospective = (skill / "IMPLEMENT.md").read_text().split("## Retrospective", 1)[1]
        for requirement in ("project-specific lessons in the run receipt", "reusable across projects",
                            "<roster-dir>/WARNINGS.md", "explicitly ask for approval",
                            "one operation holding the", "ROSTER-FORMAT.md#shared-writer-lock"):
            self.assertIn(requirement, retrospective)


if __name__ == "__main__":
    unittest.main()
