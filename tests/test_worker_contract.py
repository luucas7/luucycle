import copy
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/luucycle/scripts/worker_contract.py"
spec = importlib.util.spec_from_file_location("worker_contract", SCRIPT)
worker_contract = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = worker_contract
spec.loader.exec_module(worker_contract)


class WorkerContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.skill_path = Path(self.tmp.name) / "SKILL.md"
        self.skill_path.write_text("# Routed review skill\n", encoding="utf-8")
        self.skill = {"identity": "code-review", "path": str(self.skill_path),
                      "sha256": hashlib.sha256(self.skill_path.read_bytes()).hexdigest()}
        self.plan = {
            "approval": True,
            "target": {"run_id": "run_123456789abc", "task_id": "task_123456789abc",
                       "dispatch_id": "ctx_123456789abc", "terminal_id": "term_exact_handle"},
            "task": "Review the target diff and return evidence.", "skill": self.skill,
            "permissions": {"artifact_write": False, "report_write": False},
            "targets": ["skills/luucycle/scripts/worker_contract.py"],
            "model": {"agent_id": "codex", "cli": "Codex", "alias": "codex", "model": "gpt-6.1-sol"},
            "evidence": {"required": ["exact skill attestation", "review findings"],
                         "completion_criterion": "Report all findings with evidence.",
                         "storage": "existing_record", "report_path": None},
        }
        self.expectation = {"routed_skill": copy.deepcopy(self.skill),
                            "permissions": {"artifact_write": False, "report_write": False},
                            "storage": "existing_record"}

    def authority(self, **updates):
        now = datetime(2026, 10, 25, 12, 0, tzinfo=timezone.utc)
        authority = {"complete": True, "source_verified": True,
                     "observed_at": now.isoformat().replace("+00:00", "Z"),
                     **self.plan["target"], "task_status": "dispatched",
                     "dispatch_status": "dispatched", "terminal_state": "active", "sealed": False}
        authority.update(updates)
        return authority, now

    def evidence(self, **updates):
        report = {"schema": "luucycle.task-evidence.v1", "task_id": self.plan["target"]["task_id"],
                  "dispatch_id": self.plan["target"]["dispatch_id"],
                  "routed_skill": copy.deepcopy(self.skill), "loaded_skill": copy.deepcopy(self.skill),
                  "writes": {"artifact": False, "report": False},
                  "storage": {"kind": "existing_record",
                              "ref": f"orca:task:{self.plan['target']['task_id']}:result"}}
        report.update(updates)
        return report

    def receipt(self, **updates):
        receipt = {"schema": "luucycle.worker-receipt.v1",
                   "task_id": self.plan["target"]["task_id"],
                   "dispatch_id": self.plan["target"]["dispatch_id"],
                   "worker_status": "DONE", "worker_done": True,
                   "task_evidence": self.evidence()}
        receipt.update(updates)
        return receipt

    def test_prompt_is_deterministic_and_contains_all_bound_fields(self):
        first = worker_contract.build_dispatch_prompt(self.plan)
        self.assertEqual(first, worker_contract.build_dispatch_prompt(self.plan))
        for value in ("run_123456789abc", "task_123456789abc", "ctx_123456789abc",
                      "term_exact_handle", self.skill["sha256"], "code-review",
                      "artifact_write", "gpt-6.1-sol", "Report all findings with evidence.",
                      "luucycle.task-evidence.v1", "task_evidence", "orca:task:task_123456789abc:result",
                      "worker_done", "subprocess.run([ORCA"):
            self.assertIn(value, first)
        with self.assertRaises(worker_contract.ContractError):
            worker_contract.build_dispatch_prompt({**self.plan, "approval": False})

    def test_native_launch_ids_can_be_bound_after_worker_start(self):
        unassigned = copy.deepcopy(self.plan)
        unassigned["target"].update(task_id=None, dispatch_id=None, terminal_id=None)
        prompt = worker_contract.build_dispatch_prompt(unassigned)
        self.assertIn("assigned by Orca", prompt)
        launch = {"complete": True, "source_verified": True, **self.plan["target"]}
        bound = worker_contract.bind_launch_ids(unassigned, launch)
        self.assertEqual(bound["target"], self.plan["target"])
        with self.assertRaisesRegex(worker_contract.ContractError, "different Run"):
            worker_contract.bind_launch_ids(unassigned, {**launch, "run_id": "run_ffffffffffff"})
        with self.assertRaisesRegex(worker_contract.ContractError, "native launch identity"):
            worker_contract.bind_launch_ids(unassigned, {**launch, "source_verified": False})

    def test_builder_fails_closed_on_skill_digest_change_and_insufficient_rights(self):
        self.skill_path.write_text("# Skill changed\n", encoding="utf-8")
        with self.assertRaisesRegex(worker_contract.ContractError, "digest changed"):
            worker_contract.build_dispatch_prompt(self.plan)
        self.skill_path.write_text("# Routed review skill\n", encoding="utf-8")
        bad = copy.deepcopy(self.plan)
        bad["evidence"].update(storage="artifact", report_path=str(Path(self.tmp.name) / "report.json"))
        with self.assertRaisesRegex(worker_contract.ContractError, "requires artifact and report write rights"):
            worker_contract.build_dispatch_prompt(bad)

    def test_current_task_evidence_schema_is_accepted_without_granting_acceptance(self):
        result = worker_contract.validate_return(self.expectation, self.receipt(),
                                                 task_id=self.plan["target"]["task_id"],
                                                 dispatch_id=self.plan["target"]["dispatch_id"],
                                                 source_complete=True)
        self.assertTrue(result["worker_done"])
        self.assertEqual(result["status"], "RECEIVED_TERMINAL")
        self.assertEqual(result["acceptance"], "EVIDENCE_REVIEW_NOT_ACCEPTED")
        self.assertEqual(result["task_evidence"]["status"], "EVIDENCE_REVIEW")

    def test_native_worker_done_payload_is_parsed_and_bound_without_manual_receipt(self):
        payload = {"taskId": self.plan["target"]["task_id"],
                   "dispatchId": self.plan["target"]["dispatch_id"],
                   "outcome": "succeeded", "task_evidence": self.evidence()}
        message = {"native_message": {"id": "msg_123", "type": "worker_done",
                                      "payload": json.dumps(payload)},
                   "parsed_payload": payload,
                   "ids": {"task": payload["taskId"], "dispatch": payload["dispatchId"]}}
        result = worker_contract.validate_native_worker_done(
            self.expectation, message, expected_task_id=payload["taskId"],
            expected_dispatch_id=payload["dispatchId"], source_complete=True)
        self.assertTrue(result["worker_done"])
        self.assertEqual(result["acceptance"], "EVIDENCE_REVIEW_NOT_ACCEPTED")
        foreign = copy.deepcopy(payload)
        foreign["dispatchId"] = "ctx_ffffffffffff"
        message["parsed_payload"] = foreign
        message["native_message"]["payload"] = json.dumps(foreign)
        result = worker_contract.validate_native_worker_done(
            self.expectation, message, expected_task_id=payload["taskId"],
            expected_dispatch_id=payload["dispatchId"], source_complete=True)
        self.assertEqual(result["status"], "STOP")
        self.assertEqual(result["acceptance"], "INCOMPLETE")

    def test_receipt_malformed_foreign_or_incomplete_evidence_does_not_accept(self):
        result = worker_contract.validate_return(self.expectation, self.receipt(worker_status="RUNNING"),
                                                 task_id=self.plan["target"]["task_id"],
                                                 dispatch_id=self.plan["target"]["dispatch_id"],
                                                 source_complete=True)
        self.assertFalse(result["worker_done"])
        self.assertEqual(result["acceptance"], "INCOMPLETE")
        foreign = self.receipt(task_evidence=self.evidence(task_id="task_ffffffffffff"))
        result = worker_contract.validate_return(self.expectation, foreign,
                                                 task_id=self.plan["target"]["task_id"],
                                                 dispatch_id=self.plan["target"]["dispatch_id"],
                                                 source_complete=True)
        self.assertTrue(result["worker_done"])
        self.assertEqual(result["status"], "RECEIVED_TERMINAL_EVIDENCE_INCOMPLETE")
        self.assertEqual(result["acceptance"], "INCOMPLETE")
        result = worker_contract.validate_return(self.expectation, self.receipt(),
                                                 task_id=self.plan["target"]["task_id"],
                                                 dispatch_id=self.plan["target"]["dispatch_id"],
                                                 source_complete=False)
        self.assertTrue(result["worker_done"])
        self.assertEqual(result["acceptance"], "INCOMPLETE")

    def test_fresh_exact_authority_routes_only_to_dispatch_address(self):
        authority, now = self.authority(task_status="dispatched", dispatch_status="dispatched", terminal_state="active")
        preflight = worker_contract.preflight_dispatch_message(self.plan, authority, "Status update",
                                                               now=now, max_age_seconds=5)
        self.assertEqual(preflight["recipient"], "dispatch:ctx_123456789abc")
        self.assertEqual(preflight["identity"], self.plan["target"])
        self.assertFalse(preflight["atomic"])

    def test_controlled_send_reads_fresh_authority_and_passes_exact_dispatch_target(self):
        authority, now = self.authority()
        calls = []
        result = worker_contract.controlled_dispatch_send(
            self.plan, "Follow-up", read_fresh_authority=lambda: calls.append("read") or authority,
            send=lambda envelope: calls.append(envelope["recipient"]) or {"accepted": True}, now=now)
        self.assertEqual(calls, ["read", "dispatch:ctx_123456789abc"])
        self.assertEqual(result["status"], "SEND_ATTEMPTED")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")
        self.assertFalse(result["atomic"])

    def test_stale_or_mismatched_identity_and_settled_authority_refuse_send(self):
        authority, now = self.authority()
        stale = dict(authority, observed_at="2026-10-25T11:59:00Z")
        mismatches = [stale, dict(authority, dispatch_id="ctx_ffffffffffff"),
                      dict(authority, task_id="task_ffffffffffff"), dict(authority, run_id="run_ffffffffffff"),
                      dict(authority, terminal_id="term_other")]
        for changed in mismatches:
            with self.subTest(changed=changed):
                with self.assertRaises(worker_contract.ContractError):
                    worker_contract.preflight_dispatch_message(self.plan, changed, "hello", now=now)
        for changed in (dict(authority, sealed=True), dict(authority, task_status="completed"),
                        dict(authority, task_status="running"), dict(authority, task_status="queued"),
                        dict(authority, dispatch_status="failed"), dict(authority, dispatch_status="running"),
                        dict(authority, terminal_state="released"), dict(authority, terminal_state="live"),
                        dict(authority, source_verified=False), dict(authority, complete=False)):
            with self.subTest(changed=changed):
                with self.assertRaises(worker_contract.ContractError):
                    worker_contract.preflight_dispatch_message(self.plan, changed, "hello", now=now)

    def test_send_callback_is_never_called_after_failed_fresh_check(self):
        authority, now = self.authority(sealed=True)
        sent = []
        with self.assertRaises(worker_contract.ContractError):
            worker_contract.controlled_dispatch_send(self.plan, "late follow-up",
                read_fresh_authority=lambda: authority, send=lambda envelope: sent.append(envelope), now=now)
        self.assertEqual(sent, [])

    def test_owned_live_send_refuses_settlement_before_mutation(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import orca_inbox
        authority, _ = self.authority(sealed=True, task_status="completed", dispatch_status="completed",
                                      terminal_state="released")
        native = {"status": "REVIEW", "source_verified": True, "complete": True, "sealed": True,
                  "observed_at": datetime.now(timezone.utc).isoformat(),
                  "ids": {"run": authority["run_id"], "task": authority["task_id"],
                          "dispatch": authority["dispatch_id"], "assignee": authority["terminal_id"]},
                  **{k: authority[k] for k in ("task_status", "dispatch_status", "terminal_state")}}
        with patch.object(orca_inbox, "read_dispatch_authority", return_value=native), \
             patch.object(orca_inbox.adapter, "_capture") as send:
            result = worker_contract.send_orca_message(self.plan, "late message", executable=sys.executable,
                capture_root=self.tmp.name, capture_authorized=True, send_authorized=True)
        self.assertEqual(result["status"], "STOP")
        self.assertIs(result["sent"], False)
        send.assert_not_called()

    def test_owned_live_send_requires_authorization_before_any_read(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import orca_inbox
        with patch.object(orca_inbox, "read_dispatch_authority") as read:
            result = worker_contract.send_orca_message(self.plan, "message", executable=sys.executable,
                                                       capture_root=self.tmp.name)
        self.assertEqual(result["status"], "STOP")
        read.assert_not_called()

    def test_owned_live_send_matches_native_receipt_and_keeps_ambiguity(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import orca_inbox
        t = self.plan["target"]
        observation = {"status": "REVIEW", "source_verified": True, "complete": True, "sealed": False,
                       "runtime_id": "trusted-runtime", "observed_at": datetime.now(timezone.utc).isoformat(),
                       "ids": {"run": t["run_id"], "task": t["task_id"], "dispatch": t["dispatch_id"],
                               "assignee": t["terminal_id"]},
                       "task_status": "dispatched", "dispatch_status": "dispatched", "terminal_state": "active"}
        native = {"ok": True, "_meta": {"runtimeId": "trusted-runtime"},
                  "result": {"message": {"id": "msg_0123456789ab", "run_id": t["run_id"],
                    "to_handle": "dispatch:" + t["dispatch_id"], "type": "status", "body": "guidance",
                    "payload": __import__("json").dumps({"taskId": t["task_id"], "dispatchId": t["dispatch_id"]})}}}
        with patch.object(orca_inbox, "read_dispatch_authority", return_value=observation), \
             patch.object(orca_inbox.adapter, "_capture", return_value=(__import__("json").dumps(native).encode(), {})) as send:
            result = worker_contract.send_orca_message(self.plan, "guidance", executable=sys.executable,
                capture_root=self.tmp.name, capture_authorized=True, send_authorized=True)
            self.assertEqual(result["status"], "ENQUEUED", result)
            self.assertTrue(result["sent"])
            self.assertIn("dispatch:" + t["dispatch_id"], send.call_args.args[0])
            native["result"]["message"]["body"] = "different guidance"
            send.return_value = (__import__("json").dumps(native).encode(), {})
            result = worker_contract.send_orca_message(self.plan, "guidance", executable=sys.executable,
                capture_root=self.tmp.name, capture_authorized=True, send_authorized=True)
            self.assertEqual(result["status"], "STOP")
            self.assertIsNone(result["sent"], "mismatched reply cannot prove the mutation did not happen")

    def test_cli_preflight_is_read_only_and_reports_stop_for_sealed_authority(self):
        authority, _ = self.authority(observed_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        plan_file = Path(self.tmp.name) / "plan.json"
        authority_file = Path(self.tmp.name) / "authority.json"
        plan_file.write_text(json.dumps(self.plan), encoding="utf-8")
        authority_file.write_text(json.dumps(authority), encoding="utf-8")
        output = io.StringIO()
        args = ["preflight", "--plan", str(plan_file), "--authority", str(authority_file), "--message", "Check"]
        with contextlib.redirect_stdout(output):
            result = worker_contract.main(args)
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue())["recipient"], "dispatch:ctx_123456789abc")
        authority_file.write_text(json.dumps({**authority, "sealed": True}), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = worker_contract.main(args)
        self.assertEqual(result, 2)
        self.assertFalse(json.loads(output.getvalue())["sent"])

    def test_expectation_from_plan_and_cli_build_bind_validate(self):
        unassigned = copy.deepcopy(self.plan)
        unassigned["target"].update(task_id=None, dispatch_id=None, terminal_id=None)
        plan_file = Path(self.tmp.name) / "plan.json"
        bound_file = Path(self.tmp.name) / "bound.json"
        launch_file = Path(self.tmp.name) / "launch.json"
        prompt_file = Path(self.tmp.name) / "prompt.md"
        check_file = Path(self.tmp.name) / "check.json"

        plan_file.write_text(json.dumps(unassigned), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = worker_contract.main(["build-prompt", "--plan", str(plan_file), "--out", str(prompt_file)])
        self.assertEqual(code, 0)
        self.assertIn("luucycle.task-evidence.v1", prompt_file.read_text(encoding="utf-8"))

        launch_file.write_text(
            json.dumps({"complete": True, "source_verified": True, **self.plan["target"]}),
            encoding="utf-8",
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = worker_contract.main([
                "bind-launch", "--plan", str(plan_file), "--launch", str(launch_file), "--out", str(bound_file),
            ])
        self.assertEqual(code, 0)
        bound = json.loads(bound_file.read_text(encoding="utf-8"))
        self.assertEqual(bound["target"], self.plan["target"])

        exp = worker_contract.expectation_from_plan(bound)
        self.assertEqual(exp["routed_skill"], self.skill)
        self.assertEqual(exp["permissions"], self.plan["permissions"])
        self.assertEqual(exp["storage"], "existing_record")

        native_msg = {
            "id": "msg_0123456789ab",
            "run_id": self.plan["target"]["run_id"],
            "type": "worker_done",
            "payload": json.dumps({
                "taskId": self.plan["target"]["task_id"],
                "dispatchId": self.plan["target"]["dispatch_id"],
                "outcome": "succeeded",
                "filesModified": [],
                "task_evidence": self.evidence(),
            }),
        }
        native_check = {
            "ok": True,
            "result": {"runId": self.plan["target"]["run_id"], "messages": [native_msg]},
        }
        check_file.write_text(json.dumps(native_check), encoding="utf-8")

        # Raw check JSON (bypassing orca_inbox.py) cannot pass as source-complete (exit 2).
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = worker_contract.main(["validate-return", "--plan", str(bound_file), "--message", str(check_file)])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.getvalue())["status"], "RECEIVED_TERMINAL_EVIDENCE_INCOMPLETE")

        # A healthy, source-verified luucycle.orca-inbox.v1 envelope passes evidence review (exit 0).
        inbox_delivery = {
            "schema": "luucycle.orca-inbox.v1",
            "status": "REVIEW",
            "source_verified": True,
            "projection": {
                "schema": "luucycle.return.v1",
                "status": "REVIEW",
                "complete": True,
                "errors": [],
                "items": [{
                    "ids": {
                        "run": self.plan["target"]["run_id"],
                        "task": self.plan["target"]["task_id"],
                        "dispatch": self.plan["target"]["dispatch_id"],
                    },
                    "controls": {"message": native_msg},
                }],
            },
        }
        check_file.write_text(json.dumps(inbox_delivery), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = worker_contract.main(["validate-return", "--plan", str(bound_file), "--message", str(check_file)])
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["status"], "RECEIVED_TERMINAL")
        self.assertEqual(parsed["acceptance"], "EVIDENCE_REVIEW_NOT_ACCEPTED")

        # Manual --source-complete override flag is removed (rejected by argparse).
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            worker_contract.main([
                "validate-return", "--plan", str(bound_file), "--message", str(check_file), "--source-complete",
            ])
        self.assertEqual(ctx.exception.code, 2)

        # Unapproved plan fails closed on build-prompt (exit 2) without spurious "sent" key.
        plan_file.write_text(json.dumps({**unassigned, "approval": False}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = worker_contract.main(["build-prompt", "--plan", str(plan_file)])
        self.assertEqual(code, 2)
        err_payload = json.loads(out.getvalue())
        self.assertEqual(err_payload["status"], "STOP")
        self.assertNotIn("sent", err_payload)

    def test_cli_validate_return_enforces_envelope_health_ids_and_error_handling(self):
        bound_file = Path(self.tmp.name) / "bound.json"
        msg_file = Path(self.tmp.name) / "msg.json"
        bound_file.write_text(json.dumps(self.plan), encoding="utf-8")

        # Artifact storage propagates report_path in expectation_from_plan.
        report_path = str(Path(self.tmp.name) / "report.json")
        art_plan = copy.deepcopy(self.plan)
        art_plan["permissions"] = {"artifact_write": True, "report_write": True}
        art_plan["targets"].append(report_path)
        art_plan["evidence"].update(storage="artifact", report_path=report_path)
        self.assertEqual(worker_contract.expectation_from_plan(art_plan)["report_path"], report_path)

        valid_payload = json.dumps({
            "taskId": self.plan["target"]["task_id"],
            "dispatchId": self.plan["target"]["dispatch_id"],
            "outcome": "succeeded",
            "filesModified": [],
            "task_evidence": self.evidence(),
        })
        native_msg = {
            "id": "msg_0123456789ab",
            "run_id": self.plan["target"]["run_id"],
            "type": "worker_done",
            "payload": valid_payload,
        }

        def run_validate(doc, *, plan_path=bound_file):
            msg_file.write_text(json.dumps(doc), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = worker_contract.main(["validate-return", "--plan", str(plan_path), "--message", str(msg_file)])
            return rc, json.loads(buf.getvalue())

        # Common luucycle.worker-receipt.v1 and bare native messages stay EVIDENCE_INCOMPLETE (unproven source).
        for unverified in (self.receipt(), native_msg):
            rc, res = run_validate(unverified)
            self.assertEqual(rc, 2)
            self.assertEqual(res["status"], "RECEIVED_TERMINAL_EVIDENCE_INCOMPLETE")
            self.assertEqual(res["acceptance"], "INCOMPLETE")

        # Compact luucycle.orca-inbox.v1 projection.items[] passes only when source_verified=True and IDs agree.
        compact_proj = {
            "schema": "luucycle.orca-inbox.v1",
            "status": "REVIEW",
            "source_verified": True,
            "projection": {
                "schema": "luucycle.return.v1",
                "status": "REVIEW",
                "complete": True,
                "errors": [],
                "items": [{
                    "ids": {
                        "run": self.plan["target"]["run_id"],
                        "task": self.plan["target"]["task_id"],
                        "dispatch": self.plan["target"]["dispatch_id"],
                    },
                    "controls": {"message": native_msg},
                }],
            },
        }
        rc, res = run_validate(compact_proj)
        self.assertEqual(rc, 0)
        self.assertEqual(res["status"], "RECEIVED_TERMINAL")

        # Offline fixture inbox envelope (source_verified=False) cannot pass as source-complete.
        offline_proj = copy.deepcopy(compact_proj)
        offline_proj["source_verified"] = False
        rc, res = run_validate(offline_proj)
        self.assertEqual(rc, 2)
        self.assertEqual(res["status"], "RECEIVED_TERMINAL_EVIDENCE_INCOMPLETE")

        foreign_ids_proj = copy.deepcopy(compact_proj)
        foreign_ids_proj["projection"]["items"][0]["ids"]["task"] = "task_ffffffffffff"
        rc, res = run_validate(foreign_ids_proj)
        self.assertEqual(rc, 2)
        self.assertEqual(res["status"], "STOP")

        unhealthy_proj = copy.deepcopy(compact_proj)
        unhealthy_proj["status"] = "STOP"
        rc, res = run_validate(unhealthy_proj)
        self.assertEqual(rc, 2)
        self.assertEqual(res["status"], "STOP")
        self.assertFalse(res["worker_done"])
        self.assertEqual(res["acceptance"], "INCOMPLETE")
        self.assertNotIn("sent", res)

        # Raw check JSON rejects ok=False, foreign runId, timedOut=True, ambiguous duplicates, and malformed sibling.
        for bad_check in (
            {"ok": False, "error": "boom", "result": {"runId": self.plan["target"]["run_id"], "messages": [native_msg]}},
            {"ok": True, "result": {"runId": "run_ffffffffffff", "messages": [native_msg]}},
            {"ok": True, "result": {"runId": self.plan["target"]["run_id"], "timedOut": True, "messages": [native_msg]}},
            {"ok": True, "result": {"runId": self.plan["target"]["run_id"], "messages": [native_msg, native_msg]}},
            {"ok": True, "result": {"runId": self.plan["target"]["run_id"], "messages": [
                native_msg, {"id": "msg_bad", "run_id": self.plan["target"]["run_id"], "type": "worker_done", "payload": "{bad"},
            ]}},
            {"ok": True, "result": {"runId": self.plan["target"]["run_id"], "messages": []}},
        ):
            rc, res = run_validate(bad_check)
            self.assertEqual(rc, 2)
            self.assertEqual(res["status"], "STOP")
            self.assertEqual(res["acceptance"], "INCOMPLETE")

        # Unbound plan fails closed on validate-return; invalid --out returns structured STOP (not OSError).
        unbound_file = Path(self.tmp.name) / "unbound.json"
        unbound = copy.deepcopy(self.plan)
        unbound["target"]["task_id"] = None
        unbound_file.write_text(json.dumps(unbound), encoding="utf-8")
        rc, res = run_validate(native_msg, plan_path=unbound_file)
        self.assertEqual(rc, 2)
        self.assertEqual(res["status"], "STOP")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = worker_contract.main([
                "build-prompt", "--plan", str(bound_file), "--out", str(Path(self.tmp.name) / "missing_dir" / "p.md"),
            ])
        self.assertEqual(rc, 2)
        stop_out = json.loads(buf.getvalue())
        self.assertEqual(stop_out["status"], "STOP")
        self.assertNotIn("sent", stop_out)

    def test_cli_bind_launch_accepts_native_worker_start_and_checks_effective_model(self):
        unassigned = copy.deepcopy(self.plan)
        unassigned["target"].update(task_id=None, dispatch_id=None, terminal_id=None)
        plan_file = Path(self.tmp.name) / "plan.json"
        start_file = Path(self.tmp.name) / "worker-start.json"
        bound_file = Path(self.tmp.name) / "bound.json"
        plan_file.write_text(json.dumps(unassigned), encoding="utf-8")

        native_start = {
            "id": "28b35630-a619-444a-9405-9d90f595e703",
            "ok": True,
            "result": {
                "state": "ready",
                "runId": self.plan["target"]["run_id"],
                "taskId": self.plan["target"]["task_id"],
                "dispatchId": self.plan["target"]["dispatch_id"],
                "launch": {
                    "requested": {"agent": self.plan["model"]["alias"], "model": self.plan["model"]["model"], "effort": None},
                    "effective": {"agent": self.plan["model"]["alias"], "model": self.plan["model"]["model"], "effort": None},
                },
                "effects": [
                    {"kind": "worktree", "action": "reused", "id": "wt_1"},
                    {"kind": "terminal", "role": "agent", "action": "created", "id": self.plan["target"]["terminal_id"]},
                    {"kind": "dispatch_input", "role": "agent", "id": self.plan["target"]["terminal_id"], "state": "accepted"},
                ],
            },
            "_meta": {"runtimeId": "runtime-1"},
        }
        start_file.write_text(json.dumps(native_start), encoding="utf-8")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = worker_contract.main([
                "bind-launch", "--plan", str(plan_file), "--native-launch", str(start_file), "--out", str(bound_file),
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(bound_file.read_text(encoding="utf-8"))["target"], self.plan["target"])

        # Negative cases: ok=False, missing runtimeId, state!=ready, missing/null launch, requested/effective mismatch,
        # missing/corrupt effects, dispatch_input without terminal, lastError/failedStage/turnStart/residualResources,
        # nested run/dispatch/worker mismatch, foreign runId.
        bad_cases = []
        for mut in (
            lambda d: d.update(ok=False),
            lambda d: d.update(_meta={}),
            lambda d: d["result"].update(state="failed"),
            lambda d: d["result"].pop("launch"),
            lambda d: d["result"].update(launch=None),
            lambda d: d["result"]["launch"]["requested"].update(model="wrong-requested"),
            lambda d: d["result"]["launch"]["effective"].update(model="wrong-default-model"),
            lambda d: d["result"]["launch"]["effective"].update(agent="wrong-alias"),
            lambda d: d["result"].update(effects=[]),
            lambda d: d["result"].update(effects="corrupt", agentTerminalHandle=self.plan["target"]["terminal_id"]),
            lambda d: d["result"].update(effects=[{"kind": "dispatch_input", "role": "agent", "id": self.plan["target"]["terminal_id"], "state": "accepted"}]),
            lambda d: d["result"]["effects"][2].update(state="failed"),
            lambda d: d["result"]["effects"][2].update(id="term_other"),
            lambda d: d["result"].update(lastError="launch error"),
            lambda d: d["result"].update(failedStage="dispatch_input"),
            lambda d: d["result"].update(turnStart={"ok": False, "state": "failed"}),
            lambda d: d["result"].update(residualResources=[{"kind": "terminal", "id": "term_leak"}]),
            lambda d: d["result"].update(run={"id": "run_ffffffffffff"}),
            lambda d: d["result"].update(dispatch={"id": "ctx_ffffffffffff"}),
            lambda d: d["result"].update(worker={"state": "failed"}),
            lambda d: d["result"].update(runId="run_ffffffffffff"),
        ):
            copy_doc = copy.deepcopy(native_start)
            mut(copy_doc)
            bad_cases.append(copy_doc)

        for idx, bad in enumerate(bad_cases):
            with self.subTest(case=idx):
                start_file.write_text(json.dumps(bad), encoding="utf-8")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = worker_contract.main(["bind-launch", "--plan", str(plan_file), "--native-launch", str(start_file)])
                self.assertEqual(rc, 2)
                res = json.loads(buf.getvalue())
                self.assertEqual(res["status"], "STOP")
                self.assertNotIn("sent", res)

        # Direct Python call enforces plan.target.run_id; empty --native-launch returns STOP (not TypeError);
        # passing both --launch and --native-launch exits 2 via argparse.
        foreign = copy.deepcopy(native_start)
        foreign["result"]["runId"] = "run_ffffffffffff"
        with self.assertRaisesRegex(worker_contract.ContractError, "different Run"):
            worker_contract.launch_identity_from_worker_start(foreign, plan=unassigned)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = worker_contract.main(["bind-launch", "--plan", str(plan_file), "--native-launch", ""])
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(buf.getvalue())["status"], "STOP")

        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            worker_contract.main([
                "bind-launch", "--plan", str(plan_file), "--launch", str(start_file), "--native-launch", str(start_file),
            ])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
