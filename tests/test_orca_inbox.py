"""Offline Delivery projector tests; inbox messages in this file are synthetic."""
import copy
import importlib
import json
import sys
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/luucycle/scripts"))
FIXTURES = ROOT / "tests/fixtures/orca/1.4.229"


def base_records():
    return {p.stem: p.read_bytes() for p in FIXTURES.glob("*.json") if p.name != "provenance.json"}


def replace(records, name, value):
    updated = dict(records)
    updated[name] = json.dumps(value, ensure_ascii=False).encode()
    return updated


class OrcaInboxTests(unittest.TestCase):
    def setUp(self):
        self.inbox = importlib.import_module("orca_inbox")
        self.records = base_records()
        workers = json.loads(self.records["explicit-workers"])["result"]["workers"]
        row = workers[0]
        self.run_id, self.task_id, self.dispatch_id = row["runId"], row["taskId"], row["dispatchId"]
        template = json.loads((FIXTURES / "inbox-synthetic/nominal-messages.json").read_bytes())
        messages = []
        for index, source in enumerate(template["messages"]):
            def substitute(value):
                if isinstance(value, str):
                    return value.replace("$TASK_ID", self.task_id).replace("$DISPATCH_ID", self.dispatch_id)
                if isinstance(value, dict):
                    return {k: substitute(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [substitute(v) for v in value]
                return value
            message = {
                "id": f"msg_synthetic_{index + 1}", "run_id": self.run_id,
                "from_handle": row["agentTerminalHandle"], "to_handle": "term_synthetic_coordinator",
                **substitute(source), "priority": "normal", "thread_id": "thread_synthetic",
                "created_at": "2026-10-25T10:00:00Z", "delivery_contract": "contract_v1"
            }
            message["payload"] = json.dumps(message["payload"], separators=(",", ":"))
            messages.append(message)
        self.check = {"id": "synthetic-check-receipt", "ok": True,
                      "result": {"runId": self.run_id, "deliveryId": "delivery_synthetic_001",
                                 "messages": messages, "count": len(messages), "acknowledged": None,
                                 "replayed": False, "timedOut": False, "cancelled": False,
                                 "connectionLost": False},
                      "_meta": copy.deepcopy(json.loads(self.records["status"])["_meta"])}
        self.records["check"] = json.dumps(self.check).encode()
        task_doc = json.loads(self.records["task-list"])
        done = messages[1]
        for task in task_doc["result"]["tasks"]:
            if task["id"] == self.task_id:
                task["result"] = json.dumps({
                    "provenance": "worker_report", "outcome": "succeeded", "messageId": done["id"],
                    "reportedBy": done["from_handle"], "completedBy": done["from_handle"],
                    "subject": done["subject"], "body": done["body"], "filesModified": [],
                    "reportPath": None, "completedAt": "2026-10-25T10:00:00Z"})
        self.records["task-list"] = json.dumps(task_doc).encode()
        for index in range(len(messages)):
            self.records[f"worker-show-{index}"] = self.records["worker-show-0"]
            self.records[f"dispatch-show-{index}"] = self.records["dispatch-show-0"]
            self.records[f"final-worker-show-{index}"] = self.records[f"worker-show-{index}"]
            self.records[f"final-dispatch-show-{index}"] = self.records[f"dispatch-show-{index}"]
        for name in ("status", "run-show", "task-list", "explicit-workers"):
            self.records[f"final-{name}"] = self.records[name]

    def inspect(self, records=None):
        return self.inbox.inspect_delivery("1.4.229", self.run_id, records or self.records)

    def test_nominal_delivery_keeps_complete_native_messages_and_exact_authority_ids(self):
        result = self.inspect()
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertFalse(result["source_verified"])
        projection = result["projection"]
        self.assertEqual(projection["delivery"]["result"]["deliveryId"], "delivery_synthetic_001")
        self.assertEqual([m["native_message"]["id"] for m in projection["messages"]],
                         ["msg_synthetic_1", "msg_synthetic_2"])
        first, second = projection["messages"]
        self.assertIn("The full second line must survive collection.", first["native_message"]["body"])
        self.assertEqual(first["ids"], {"run": self.run_id, "task": self.task_id, "dispatch": self.dispatch_id})
        self.assertEqual(second["parsed_payload"]["outcome"], "succeeded")
        self.assertEqual(second["native_message"]["body"],
                         f"Implemented and verified the requested work. Task: {self.task_id}. Dispatch: {self.dispatch_id}. Outcome: succeeded.")

    def test_foreign_and_mismatched_message_ids_stop_without_projection(self):
        cases = []
        foreign_run = copy.deepcopy(self.check)
        foreign_run["result"]["messages"][0]["run_id"] = "run_ffffffffffff"
        cases.append(replace(self.records, "check", foreign_run))
        foreign_dispatch = copy.deepcopy(self.check)
        payload = json.loads(foreign_dispatch["result"]["messages"][1]["payload"])
        payload["dispatchId"] = "ctx_ffffffffffff"
        foreign_dispatch["result"]["messages"][1]["payload"] = json.dumps(payload)
        cases.append(replace(self.records, "check", foreign_dispatch))
        for records in cases:
            result = self.inspect(records)
            self.assertEqual(result["status"], "STOP")
            self.assertNotIn("projection", result)

    def test_bad_delivery_receipts_and_native_errors_stop(self):
        bads = []
        empty = copy.deepcopy(self.check)
        empty["result"].update(deliveryId=None, messages=[], count=0)
        bads.append(replace(self.records, "check", empty))
        unknown = copy.deepcopy(self.check)
        unknown["result"]["futureControl"] = True
        bads.append(replace(self.records, "check", unknown))
        failed = copy.deepcopy(self.check)
        failed["ok"] = False
        bads.append(replace(self.records, "check", failed))
        partial = copy.deepcopy(json.loads(self.records["explicit-workers"]))
        partial["result"]["page"]["hasMore"] = True
        bads.append(replace(self.records, "explicit-workers", partial))
        for records in bads:
            result = self.inspect(records)
            self.assertEqual(result["status"], "STOP")
            self.assertFalse(result["source_verified"])
            self.assertNotIn("projection", result)

    def test_missing_authority_and_stale_closing_snapshot_stop(self):
        missing = {k: v for k, v in self.records.items() if k != "dispatch-show-0"}
        result = self.inspect(missing)
        self.assertEqual(result["status"], "STOP")
        self.assertNotIn("projection", result)
        stale = copy.deepcopy(json.loads(self.records["final-dispatch-show-0"]))
        stale["result"]["dispatch"]["status"] = "failed"
        result = self.inspect(replace(self.records, "final-dispatch-show-0", stale))
        self.assertEqual(result["status"], "STOP")
        self.assertNotIn("projection", result)

    def test_unreadable_or_clipped_native_text_stops_and_keeps_digest(self):
        # Truncated JSON is retained by source identity but is never projected.
        records = dict(self.records)
        records["check"] = self.records["check"][:-14]
        result = self.inspect(records)
        self.assertEqual(result["status"], "STOP")
        self.assertIn("check", result["sources"])
        self.assertEqual(len(result["sources"]["check"]["sha256"]), 64)

    def test_live_collect_requires_explicit_delivery_and_storage_authority(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            result = self.inbox.collect_delivery(self.run_id, directory,
                                                  executable="/opt/Orca/resources/bin/orca-ide")
            self.assertEqual(result["status"], "STOP")
            self.assertFalse(result["source_verified"])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_read_dispatch_authority_returns_exact_current_ids_and_sealed_state(self):
        adapter = importlib.import_module("orca_adapter")
        sources = self.records
        def capture(argv, directory, name):
            mapping = {"status": "status", "run-show": "run-show", "task-list": "task-list",
                       "explicit-workers": "explicit-workers", "worker-show": "worker-show-0",
                       "dispatch-show": "dispatch-show-0", "final-status": "status",
                       "final-run": "run-show", "final-tasks": "task-list",
                       "final-workers": "explicit-workers", "final-worker": "worker-show-0",
                       "final-dispatch": "dispatch-show-0"}
            raw = b"1.4.229\n" if name == "version" else (
                b'{"name":"orchestration"}' if name == "guide" else sources[mapping[name]])
            return raw, {"ref": str(Path(directory) / name), "sha256": __import__("hashlib").sha256(raw).hexdigest(),
                         "bytes": len(raw)}
        with __import__("tempfile").TemporaryDirectory() as directory, patch.object(adapter, "_capture", side_effect=capture):
            row = json.loads(sources["explicit-workers"])["result"]["workers"][0]
            result = self.inbox.read_dispatch_authority(self.run_id, row["taskId"], row["dispatchId"], directory,
                                                        executable=sys.executable, capture_authorized=True)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertTrue(result["source_verified"])
        self.assertTrue(result["complete"])
        self.assertTrue(result["sealed"])
        self.assertEqual(result["ids"], {"run": self.run_id, "task": row["taskId"],
                                          "dispatch": row["dispatchId"], "assignee": row["agentTerminalHandle"]})

    def test_collect_delivery_uses_one_default_check_and_never_acknowledges(self):
        adapter = importlib.import_module("orca_adapter")
        captured = []
        def capture(argv, directory, name):
            captured.append((list(argv), name))
            mapping = {"check": "check", "status": "status", "run-show": "run-show",
                       "task-list": "task-list", "explicit-workers": "explicit-workers",
                       "worker-show-0": "worker-show-0", "worker-show-1": "worker-show-0",
                       "dispatch-show-0": "dispatch-show-0", "dispatch-show-1": "dispatch-show-0",
                       "final-status": "status", "final-run-show": "run-show",
                       "final-task-list": "task-list", "final-explicit-workers": "explicit-workers",
                       "final-worker-show-0": "worker-show-0", "final-worker-show-1": "worker-show-0",
                       "final-dispatch-show-0": "dispatch-show-0", "final-dispatch-show-1": "dispatch-show-0"}
            raw = b"1.4.229\n" if name == "version" else (
                b'{"name":"orchestration"}' if name == "guide" else self.records[mapping[name]])
            return raw, {"ref": str(Path(directory) / name), "sha256": __import__("hashlib").sha256(raw).hexdigest(),
                         "bytes": len(raw)}
        import tempfile
        with tempfile.TemporaryDirectory() as directory, patch.object(adapter, "_capture", side_effect=capture):
            result = self.inbox.collect_delivery(self.run_id, directory, executable=sys.executable,
                                                  capture_authorized=True, consume_authorized=True)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertTrue(result["source_verified"])
        checks = [argv for argv, name in captured if name == "check"]
        self.assertEqual(len(checks), 1)
        self.assertIn("--run", checks[0])
        self.assertNotIn("--peek", checks[0])
        self.assertNotIn("--all", checks[0])
        self.assertNotIn("--ack", checks[0])
        self.assertTrue(all("--ack" not in argv and "reply" not in argv and "send" not in argv
                            for argv, _ in captured))

    def test_memory_collection_checks_runtime_version_before_check(self):
        adapter = importlib.import_module("orca_adapter")
        receipts = {**self.records, "version": b"1.4.271\n", "guide": b'{"name":"orchestration"}'}

        def capture(argv, directory, name, *, memory):
            self.assertIsNone(directory)
            raw = receipts[name]
            memory[f"{name}.stdout"] = raw
            return raw, {"ref": f"memory:{name}", "bytes": len(raw)}

        memory = {}
        with patch.object(adapter, "_capture", side_effect=capture) as native:
            result = self.inbox.collect_delivery(self.run_id, None, executable=sys.executable,
                                                  consume_authorized=True, memory=memory)
        self.assertEqual(result["status"], "STOP")
        self.assertEqual(result["issues"], ["unproven local Run authority before check"])
        self.assertNotIn("check", [call.args[2] for call in native.call_args_list])
        self.assertEqual(memory["status.stdout"], self.records["status"])

    def test_recovery_of_unavailable_or_foreign_request_never_calls_check(self):
        adapter = importlib.import_module("orca_adapter")
        request_id = "12345678-1234-1234-1234-123456789abc"
        status = json.loads(self.records["status"])
        status["result"]["runtime"]["appVersion"] = "1.4.271"
        check = copy.deepcopy(self.check)
        check["result"].update(runId="run_000000000000", deliveryAcknowledged=True,
                               mutation={"requestId": request_id, "replayed": False})
        request = {**check, "result": {"requestId": request_id, "method": "orchestration.check",
                                      "state": "completed", "receipt": check["result"],
                                      "createdAt": "2026-11-24", "updatedAt": "2026-11-24", "interpretation": ""}}
        for native_request, issue in (
            ({"ok": False}, "unavailable native check request in this runtime"),
            (request, "foreign Run delivery"),
        ):
            with self.subTest(issue=issue):
                receipts = {**self.records, "version": b"1.4.271\n", "guide": b'{"name":"orchestration"}',
                            "status": json.dumps(status).encode(), "request-show": json.dumps(native_request).encode()}

                def capture(argv, directory, name, *, memory):
                    raw = receipts[name]
                    memory[f"{name}.stdout"] = raw
                    return raw, {"ref": f"memory:{name}", "bytes": len(raw)}

                with patch.object(adapter, "_capture", side_effect=capture) as native:
                    result = self.inbox.collect_delivery(self.run_id, None, executable=sys.executable,
                                                          consume_authorized=True, memory={}, recover_request=request_id)
                self.assertEqual(result["status"], "STOP")
                self.assertEqual(result["issues"], [issue])
                self.assertNotIn("check", [call.args[2] for call in native.call_args_list])

    def test_native_delivery_metadata_and_dispatch_addressed_question_survive(self):
        check = copy.deepcopy(self.check)
        check["result"]["mutation"] = {"requestId": "actual-request-id", "replayed": False}
        check["result"]["messages"][0].update(from_handle=f"dispatch:{self.dispatch_id}", delivered_at=None)
        result = self.inspect(replace(self.records, "check", check))
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertEqual(result["projection"]["delivery"]["result"]["mutation"], check["result"]["mutation"])

    def test_missing_attestation_does_not_erase_native_settlement(self):
        check = copy.deepcopy(self.check)
        payload = json.loads(check["result"]["messages"][1]["payload"])
        payload.pop("task_evidence")
        check["result"]["messages"][1]["payload"] = json.dumps(payload)
        result = self.inspect(replace(self.records, "check", check))
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertNotIn("task_evidence", result["projection"]["messages"][1]["parsed_payload"])

    def test_unrelated_task_report_cannot_authorize_worker_done(self):
        doc = json.loads(self.records["task-list"])
        target = next(task for task in doc["result"]["tasks"] if task["id"] == self.task_id)
        report = json.loads(target["result"])
        report["messageId"] = "msg_other"
        target["result"] = json.dumps(report)
        records = replace(self.records, "task-list", doc)
        records = replace(records, "final-task-list", doc)
        result = self.inspect(records)
        self.assertEqual(result["status"], "STOP")
        self.assertIn("not linked", result["issues"][0])

    def test_nullable_terminal_schema_rejects_non_object_scalar(self):
        native = json.loads(self.records["worker-show-0"])
        native["result"]["terminal"] = 42
        result = self.inspect(replace(self.records, "worker-show-0", native))
        self.assertEqual(result["status"], "STOP")
        self.assertNotIn("projection", result)

    def test_mechanical_compact_projection_retains_message_and_controls(self):
        result = self.inspect()
        view, raw = self.inbox.compact_delivery(result, "fixture:normalized-delivery")
        self.assertEqual(view["status"], "REVIEW", view["issues"])
        native = result["projection"]["messages"]
        for record, projected in zip(native, view["items"]):
            self.assertEqual(projected["ids"]["message"], record["native_message"]["id"])
            self.assertEqual(projected["controls"]["message"]["payload"], record["native_message"]["payload"])
            self.assertEqual(projected["controls"]["current_dispatch"], record["native_current_dispatch"])
            self.assertNotIn("spec", projected["controls"]["task"])
        self.assertEqual(view["source"]["sha256"], __import__("hashlib").sha256(raw).hexdigest())

    def test_byte_exact_live_delivery_fixture_and_provenance(self):
        directory = FIXTURES.parent / "delivery-1.4.229"
        manifest = json.loads((directory / "provenance.json").read_text())
        records = {}
        for name, provenance in manifest["files"].items():
            raw = (directory / name).read_bytes()
            self.assertEqual(__import__("hashlib").sha256(raw).hexdigest(), provenance["sha256"])
            self.assertEqual(len(raw), provenance["bytes"])
            self.assertEqual(provenance["classification"], "byte_exact_native_receipt")
            records[Path(name).stem] = raw
        result = self.inbox.inspect_delivery("1.4.229", manifest["run_id"], records)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        self.assertFalse(result["source_verified"])
        view, raw = self.inbox.compact_delivery(result, "fixture:live-normalized")
        self.assertEqual(view["items"][0]["ids"]["delivery"], "delivery_ff93cecca90e")
        self.assertTrue(view["items"][0]["controls"]["sealed"])
        self.assertLess(view["source"]["bytes"], sum(len(v) for v in records.values()))

    def test_271_auto_acknowledged_delivery_preserves_native_controls(self):
        records = dict(self.records)

        def update(name, edit):
            for key in (name, f"final-{name}"):
                if key in records:
                    doc = json.loads(records[key])
                    edit(doc["result"])
                    records[key] = json.dumps(doc).encode()

        update("status", lambda r: r["runtime"].update(appVersion="1.4.271"))
        update("run-show", lambda r: r.update(removedWork={"coverage": "partial", "tasks": 0}))
        update("explicit-workers", lambda r: r["workers"][0]["resource"].update(autoReleaseAt=None))
        update("check", lambda r: r.update(deliveryAcknowledged=True, next="More mail is available."))
        follow_up = {"kind": "send", "dispatchId": self.dispatch_id, "active": False}
        update("check", lambda r: r["messages"][1].update(follow_up=follow_up))
        result = self.inbox.inspect_delivery("1.4.271", self.run_id, records)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        view, _ = self.inbox.compact_delivery(result, "fixture:simulated-271-delivery")
        self.assertIs(view["items"][0]["controls"]["delivery"]["result"]["deliveryAcknowledged"], True)
        self.assertEqual(view["items"][1]["controls"]["message"]["follow_up"], follow_up)
        for field, value in (("deliveryAcknowledged", False), ("unrecognizedControl", True)):
            with self.subTest(field=field):
                rejected = json.loads(records["check"])
                rejected["result"][field] = value
                rejected_result = self.inbox.inspect_delivery("1.4.271", self.run_id,
                                                              replace(records, "check", rejected))
                self.assertEqual(rejected_result["status"], "STOP")
        self.assertEqual(self.inbox.inspect_delivery("1.4.272", self.run_id, records)["status"], "STOP")
        foreign = json.loads(records["check"])
        foreign["result"]["messages"][1]["follow_up"]["dispatchId"] = "ctx_0123456789ab"
        rejected = self.inbox.inspect_delivery("1.4.271", self.run_id, replace(records, "check", foreign))
        self.assertEqual(rejected["issues"], ["message follow-up points to a different Dispatch"])
        update("dispatch-show-0", lambda r: r["dispatch"].update(follow_up_of_dispatch_id="ctx_0123456789ab"))
        result = self.inbox.inspect_delivery("1.4.271", self.run_id, records)
        self.assertEqual(result["issues"], ["unretrieved follow-up Dispatch lineage"])

    def test_271_live_authority_fields_are_accepted_while_unknown_controls_stop(self):
        records = dict(self.records)

        def update(name, edit):
            for key in (name, f"final-{name}"):
                if key in records:
                    doc = json.loads(records[key])
                    edit(doc["result"])
                    records[key] = json.dumps(doc).encode()

        update("status", lambda r: r["runtime"].update(appVersion="1.4.271"))
        update("run-show", lambda r: r.update(removedWork={"coverage": "partial", "tasks": 0}))
        update("explicit-workers", lambda r: (
            r["workers"][0]["resource"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
            r["workers"][0]["projection"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
            r["workers"][0]["projection"]["resource"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
        ))
        update("worker-show-0", lambda r: (
            r["projection"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
            r["projection"]["resource"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
            r["terminalResource"].update(autoReleaseAt="2026-12-21T14:29:33Z"),
            r.update(terminal={"handle": r["dispatch"]["assigneeHandle"], "paneTitle": f"worker-{self.task_id}"}),
        ))
        update("dispatch-show-0", lambda r: r["dispatch"].update(
            chat_lineage=None, progress_note="running unit tests", progress_updated_at="2026-12-21T14:29:30Z",
        ))
        update("check", lambda r: r.update(deliveryAcknowledged=True))
        follow_up = {"kind": "send", "dispatchId": self.dispatch_id, "active": False}
        update("check", lambda r: r["messages"][1].update(follow_up=follow_up))

        result = self.inbox.inspect_delivery("1.4.271", self.run_id, records)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        # Non-null chat_lineage fails closed (unretrieved lineage).
        chat_lineage_records = dict(records)
        for key in ("dispatch-show-0", "final-dispatch-show-0"):
            doc = json.loads(chat_lineage_records[key])
            doc["result"]["dispatch"]["chat_lineage"] = "lineage_123"
            chat_lineage_records[key] = json.dumps(doc).encode()
        self.assertEqual(
            self.inbox.inspect_delivery("1.4.271", self.run_id, chat_lineage_records)["issues"],
            ["unretrieved chat Dispatch lineage"],
        )
        # Dict value on a new scalar field fails closed.
        bad_scalar = json.loads(records["dispatch-show-0"])
        bad_scalar["result"]["dispatch"]["progress_note"] = {"nested": True}
        self.assertEqual(
            self.inbox.inspect_delivery("1.4.271", self.run_id, replace(records, "dispatch-show-0", bad_scalar))["status"],
            "STOP",
        )
        # Each 1.4.271-only field individually fails closed on valid 1.4.229 records (proving zero leak into _RESULTS).
        for label, target_name, mutate in (
            ("explicit-workers projection.autoReleaseAt", "explicit-workers",
             lambda r: r["workers"][0]["projection"].update(autoReleaseAt="2026-12-21T14:29:33Z")),
            ("worker-show projection.autoReleaseAt", "worker-show-0",
             lambda r: r["projection"].update(autoReleaseAt="2026-12-21T14:29:33Z")),
            ("worker-show terminal.paneTitle", "worker-show-0",
             lambda r: r.update(terminal={"handle": r["dispatch"]["assigneeHandle"], "paneTitle": "worker"})),
            ("dispatch-show chat_lineage", "dispatch-show-0",
             lambda r: r["dispatch"].update(chat_lineage=None)),
            ("dispatch-show progress_note", "dispatch-show-0",
             lambda r: r["dispatch"].update(progress_note="x")),
        ):
            with self.subTest(field=label):
                mutated = dict(self.records)
                for key in (target_name, f"final-{target_name}"):
                    doc = json.loads(mutated[key])
                    mutate(doc["result"])
                    mutated[key] = json.dumps(doc).encode()
                self.assertEqual(self.inbox.inspect_delivery("1.4.229", self.run_id, mutated)["status"], "STOP")
        # Arbitrary unknown controls in 1.4.271 still fail closed.
        bad_dispatch = json.loads(records["dispatch-show-0"])
        bad_dispatch["result"]["dispatch"]["unknown_control"] = "x"
        self.assertEqual(
            self.inbox.inspect_delivery("1.4.271", self.run_id, replace(records, "dispatch-show-0", bad_dispatch))["status"],
            "STOP",
        )
        bad_terminal = json.loads(records["worker-show-0"])
        bad_terminal["result"]["terminal"]["unknownTerminalControl"] = "x"
        self.assertEqual(
            self.inbox.inspect_delivery("1.4.271", self.run_id, replace(records, "worker-show-0", bad_terminal))["status"],
            "STOP",
        )

    def _build_318_records(self):
        records = dict(self.records)

        def update(name, edit):
            for key in (name, f"final-{name}"):
                if key in records:
                    doc = json.loads(records[key])
                    edit(doc["result"])
                    records[key] = json.dumps(doc).encode()

        update("status", lambda r: r["runtime"].update(appVersion="1.4.318"))
        update("run-show", lambda r: r.update(removedWork={
            "coverage": "complete", "recordedSince": "2026-11-18T03:41:10Z",
            "tasks": 0, "dispatches": 0, "workers": 0, "terminals": 0,
            "activeWorkersAtRemoval": 0, "lastRemovedAt": None,
        }))
        update("explicit-workers", lambda r: (
            r["workers"][0].update(coordinatedFrom=None),
            r["workers"][0]["resource"].update(autoReleaseAt=None, priorOwnerDispatchIds=[]),
            r["workers"][0]["projection"].update(autoReleaseAt=None),
            r["workers"][0]["projection"]["resource"].update(autoReleaseAt=None),
        ))
        for idx in (0, 1):
            update(f"worker-show-{idx}", lambda r: (
                r.update(autoReleaseAt=None, coordinatedFrom=None, handedOnTo=None),
                r["dispatch"].update(followUpOf=None, progressNote="running tests",
                                     progressUpdatedAt="2026-12-22T04:00:00Z"),
                r["projection"].update(autoReleaseAt=None),
                r["projection"]["resource"].update(autoReleaseAt=None),
                r["terminalResource"].update(autoReleaseAt=None, priorOwnerDispatchIds=[]),
                r.update(terminal={"handle": r["dispatch"]["assigneeHandle"], "paneTitle": f"worker-{self.task_id}"}),
            ))
            update(f"dispatch-show-{idx}", lambda r: r["dispatch"].update(
                acts_for=None, brief_context=None, brief_fetched_at="2026-12-22T03:59:00Z",
                chat_lineage=None, creator_answer_delivery_id=None, creator_turn_source=None,
                follow_up_mail_at=None, follow_up_of_dispatch_id=None, for_message_id=None,
                origin_ref=None, progress_note="running tests", progress_updated_at="2026-12-22T04:00:00Z",
                starter_person=None,
            ))
        follow_up = {"kind": "send", "dispatchId": self.dispatch_id, "active": False}
        update("check", lambda r: (
            r.update(deliveryAcknowledged=True, next="More mail is available."),
            r["messages"][1].update(follow_up=follow_up),
        ))
        return records

    def test_318_live_authority_fields_are_accepted_while_lineage_and_unknown_controls_stop(self):
        records = self._build_318_records()
        result = self.inbox.inspect_delivery("1.4.318", self.run_id, records)
        self.assertEqual(result["status"], "REVIEW", result["issues"])
        view, _ = self.inbox.compact_delivery(result, "fixture:simulated-318-delivery")
        self.assertIs(view["items"][0]["controls"]["delivery"]["result"]["deliveryAcknowledged"], True)
        self.assertEqual(view["items"][0]["controls"]["worker"]["resource"]["priorOwnerDispatchIds"], [])
        self.assertIsNone(view["items"][0]["controls"]["worker_show"]["handedOnTo"])

        # Fail-closed lineage/custody controls in 1.4.318 (including second message & closing-fence drift).
        for key_prefix in ("worker-show-0", "worker-show-1"):
            with self.subTest(handedOnTo=key_prefix):
                handed_on = dict(records)
                for key in (key_prefix, f"final-{key_prefix}"):
                    doc = json.loads(handed_on[key])
                    doc["result"]["handedOnTo"] = "ctx_0123456789ab"
                    handed_on[key] = json.dumps(doc).encode()
                self.assertEqual(
                    self.inbox.inspect_delivery("1.4.318", self.run_id, handed_on)["issues"],
                    ["unretrieved hand-on Dispatch lineage"],
                )

        # Closing-fence drift on handedOnTo or priorOwnerDispatchIds fails closed.
        for label, key, mutate in (
            ("closing handedOnTo drift", "final-worker-show-0", lambda r: r.update(handedOnTo="ctx_0123456789ab")),
            ("closing priorOwnerDispatchIds drift", "final-explicit-workers",
             lambda r: r["workers"][0]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
        ):
            with self.subTest(drift=label):
                drifted = json.loads(records[key])
                mutate(drifted["result"])
                self.assertEqual(
                    self.inbox.inspect_delivery("1.4.318", self.run_id, replace(records, key, drifted))["status"],
                    "STOP",
                )

        # projection.resource must NOT accept priorOwnerDispatchIds (no _RESOURCE alias leak).
        for label, target_name, mutate in (
            ("explicit-workers projection.resource.priorOwnerDispatchIds", "explicit-workers",
             lambda r: r["workers"][0]["projection"]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
            ("worker-show projection.resource.priorOwnerDispatchIds", "worker-show-0",
             lambda r: r["projection"]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
        ):
            with self.subTest(alias_guard=label):
                mutated = dict(records)
                for key in (target_name, f"final-{target_name}"):
                    doc = json.loads(mutated[key])
                    mutate(doc["result"])
                    mutated[key] = json.dumps(doc).encode()
                self.assertEqual(self.inbox.inspect_delivery("1.4.318", self.run_id, mutated)["status"], "STOP")

        for label, target_name, mutate in (
            ("explicit-workers priorOwnerDispatchIds list", "explicit-workers",
             lambda r: r["workers"][0]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
            ("worker-show priorOwnerDispatchIds list", "worker-show-0",
             lambda r: r["terminalResource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
            ("explicit-workers priorOwnerDispatchIds scalar", "explicit-workers",
             lambda r: r["workers"][0]["resource"].update(priorOwnerDispatchIds="ctx_0123456789ab")),
            ("worker-show priorOwnerDispatchIds bool", "worker-show-0",
             lambda r: r["terminalResource"].update(priorOwnerDispatchIds=False)),
        ):
            with self.subTest(case=label):
                mutated = dict(records)
                for key in (target_name, f"final-{target_name}"):
                    doc = json.loads(mutated[key])
                    mutate(doc["result"])
                    mutated[key] = json.dumps(doc).encode()
                rejected = self.inbox.inspect_delivery("1.4.318", self.run_id, mutated)
                self.assertEqual(rejected["status"], "STOP")
                self.assertEqual(rejected["issues"], ["unretrieved prior terminal owner lineage"])

        # Nested objects on new scalar fields and unknown controls fail closed on 1.4.318.
        for label, target_name, mutate in (
            ("nested progressNote", "worker-show-0", lambda r: r["dispatch"].update(progressNote={"nested": True})),
            ("nested brief_context", "dispatch-show-0", lambda r: r["dispatch"].update(brief_context={"nested": True})),
            ("unknown worker-show control", "worker-show-0", lambda r: r.update(unknown318=True)),
            ("unknown dispatch-show control", "dispatch-show-0", lambda r: r["dispatch"].update(unknown_318="x")),
            ("unknown check control", "check", lambda r: r.update(unknownCheck318=True)),
        ):
            with self.subTest(case=label):
                bad = json.loads(records[target_name])
                mutate(bad["result"])
                self.assertEqual(
                    self.inbox.inspect_delivery("1.4.318", self.run_id, replace(records, target_name, bad))["status"],
                    "STOP",
                )

        # Unsupported future version fails closed (including direct helper calls).
        self.assertEqual(self.inbox.inspect_delivery("1.4.319", self.run_id, records)["status"], "STOP")
        adapter = importlib.import_module("orca_adapter")
        with self.assertRaises(adapter.AdapterError):
            self.inbox._check_delivery_receipt(json.loads(records["check"]), self.run_id, version="9.9.9")
        with self.assertRaises(adapter.AdapterError):
            self.inbox._check_message_shape(json.loads(records["check"])["result"]["messages"][0], version="9.9.9")
        with self.assertRaises(adapter.AdapterError):
            self.inbox._recover_check({}, "12345678-1234-1234-1234-123456789abc", self.run_id, version="1.4.229")

        # Every 1.4.318-only field must fail closed on both 1.4.229 and 1.4.271 (zero schema leak).
        base_271 = dict(self.records)
        for key in ("status", "final-status"):
            doc = json.loads(base_271[key])
            doc["result"]["runtime"]["appVersion"] = "1.4.271"
            base_271[key] = json.dumps(doc).encode()
        for key in ("check",):
            doc = json.loads(base_271[key])
            doc["result"]["deliveryAcknowledged"] = True
            base_271[key] = json.dumps(doc).encode()
        self.assertEqual(self.inbox.inspect_delivery("1.4.271", self.run_id, base_271)["status"], "REVIEW")

        new_318_fields = (
            ("explicit-workers resource.priorOwnerDispatchIds", "explicit-workers",
             lambda r: r["workers"][0]["resource"].update(priorOwnerDispatchIds=[])),
            ("worker-show handedOnTo", "worker-show-0",
             lambda r: r.update(handedOnTo=None)),
            ("worker-show dispatch.progressNote", "worker-show-0",
             lambda r: r["dispatch"].update(progressNote=None)),
            ("worker-show dispatch.progressUpdatedAt", "worker-show-0",
             lambda r: r["dispatch"].update(progressUpdatedAt=None)),
            ("worker-show terminalResource.priorOwnerDispatchIds", "worker-show-0",
             lambda r: r["terminalResource"].update(priorOwnerDispatchIds=[])),
            ("dispatch-show acts_for", "dispatch-show-0",
             lambda r: r["dispatch"].update(acts_for=None)),
            ("dispatch-show brief_context", "dispatch-show-0",
             lambda r: r["dispatch"].update(brief_context=None)),
            ("dispatch-show brief_fetched_at", "dispatch-show-0",
             lambda r: r["dispatch"].update(brief_fetched_at=None)),
            ("dispatch-show creator_answer_delivery_id", "dispatch-show-0",
             lambda r: r["dispatch"].update(creator_answer_delivery_id=None)),
            ("dispatch-show starter_person", "dispatch-show-0",
             lambda r: r["dispatch"].update(starter_person=None)),
        )
        for version, base_set in (("1.4.229", self.records), ("1.4.271", base_271)):
            for label, target_name, mutate in new_318_fields:
                with self.subTest(version=version, field=label):
                    mutated = dict(base_set)
                    for key in (target_name, f"final-{target_name}"):
                        doc = json.loads(mutated[key])
                        mutate(doc["result"])
                        mutated[key] = json.dumps(doc).encode()
                    self.assertEqual(self.inbox.inspect_delivery(version, self.run_id, mutated)["status"], "STOP")

    def test_318_recover_request_cli_and_read_dispatch_authority(self):
        import contextlib
        import hashlib
        import io
        import tempfile

        adapter = importlib.import_module("orca_adapter")
        records = self._build_318_records()
        request_id = "12345678-1234-1234-1234-123456789abc"
        check_doc = json.loads(records["check"])
        check_doc["result"]["mutation"] = {"requestId": request_id, "replayed": False}
        request_doc = {
            "id": check_doc["id"], "ok": True,
            "result": {
                "requestId": request_id, "method": "orchestration.check",
                "state": "completed", "receipt": check_doc["result"],
                "createdAt": "2026-12-22T04:00:00Z", "updatedAt": "2026-12-22T04:00:01Z",
                "interpretation": "completed",
            },
            "_meta": check_doc["_meta"],
        }
        captured = []

        def capture(argv, directory, name):
            captured.append((list(argv), name))
            mapping = {
                "status": "status", "run-show": "run-show", "task-list": "task-list",
                "explicit-workers": "explicit-workers",
                "worker-show": "worker-show-0", "worker-show-0": "worker-show-0", "worker-show-1": "worker-show-1",
                "dispatch-show": "dispatch-show-0", "dispatch-show-0": "dispatch-show-0", "dispatch-show-1": "dispatch-show-1",
                "final-status": "status", "final-run": "run-show", "final-run-show": "run-show",
                "final-tasks": "task-list", "final-task-list": "task-list",
                "final-workers": "explicit-workers", "final-explicit-workers": "explicit-workers",
                "final-worker": "worker-show-0", "final-worker-show-0": "worker-show-0", "final-worker-show-1": "worker-show-1",
                "final-dispatch": "dispatch-show-0", "final-dispatch-show-0": "dispatch-show-0", "final-dispatch-show-1": "dispatch-show-1",
            }
            if name == "version":
                raw = b"1.4.318\n"
            elif name == "guide":
                raw = b'{"name":"orchestration"}'
            elif name == "request-show":
                raw = json.dumps(request_doc).encode()
            elif name == "check":
                raw = records["check"]
            else:
                raw = records[mapping[name]]
            return raw, {"ref": str(Path(directory) / name), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

        with tempfile.TemporaryDirectory() as directory, patch.object(adapter, "_capture", side_effect=capture):
            # Synchronous collect_delivery on 1.4.318 (nominal and empty CHECKPOINT).
            sync_res = self.inbox.collect_delivery(
                self.run_id, directory, executable=sys.executable,
                capture_authorized=True, consume_authorized=True,
            )
            self.assertEqual(sync_res["status"], "REVIEW", sync_res["issues"])
            self.assertTrue(sync_res["source_verified"])

            saved_check = records["check"]
            empty_check = json.loads(saved_check)
            empty_check["result"].update(deliveryId=None, messages=[], count=0, deliveryAcknowledged=None)
            records["check"] = json.dumps(empty_check).encode()
            try:
                ckpt = self.inbox.collect_delivery(
                    self.run_id, directory, executable=sys.executable,
                    capture_authorized=True, consume_authorized=True,
                )
                self.assertEqual(ckpt["status"], "CHECKPOINT", ckpt["issues"])
                self.assertTrue(ckpt["source_verified"])
            finally:
                records["check"] = saved_check

            captured.clear()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.inbox.main([
                    "collect-delivery", "--run", self.run_id, "--orca-executable", sys.executable,
                    "--capture-root", directory, "--capture-authorized", "--consume-authorized",
                    "--recover-request", request_id,
                ])
            self.assertEqual(rc, 0, buf.getvalue())
            out = json.loads(buf.getvalue())
            self.assertEqual(out["status"], "REVIEW")
            self.assertTrue(out["source_verified"])
            self.assertEqual(out["verification"], "owned_local_retrieval_of_completed_check")
            # Every orchestration call on 1.4.318 must pass --full and recovery never calls check.
            orch_cmds = [argv for argv, _ in captured if len(argv) > 1 and argv[1] == "orchestration"]
            self.assertTrue(orch_cmds and all("--full" in argv for argv in orch_cmds))
            self.assertNotIn("check", [name for _, name in captured])

            # Negative --recover-request cases: empty, uppercase/malformed UUID, and 1.4.229 CLI.
            for bad_req in ("", "12345678-1234-1234-1234-123456789ABC", "not-a-uuid"):
                with self.subTest(bad_recover_request=bad_req):
                    captured.clear()
                    bad_out = self.inbox.collect_delivery(
                        self.run_id, directory, executable=sys.executable,
                        capture_authorized=True, consume_authorized=True, recover_request=bad_req,
                    )
                    self.assertEqual(bad_out["status"], "STOP")
                    self.assertNotIn("check", [name for _, name in captured])

            # read_dispatch_authority succeeds on clean 1.4.318 receipts.
            row = json.loads(records["explicit-workers"])["result"]["workers"][0]
            auth = self.inbox.read_dispatch_authority(
                self.run_id, row["taskId"], row["dispatchId"], directory,
                executable=sys.executable, capture_authorized=True,
            )
            self.assertEqual(auth["status"], "REVIEW", auth["issues"])
            self.assertTrue(auth["source_verified"])

            # read_dispatch_authority fails closed on handedOnTo and priorOwnerDispatchIds
            # across resource, terminalResource, and projection.resource.
            for label, key, mutate in (
                ("handedOnTo", "worker-show-0", lambda r: r.update(handedOnTo="ctx_0123456789ab")),
                ("explicit-workers resource.priorOwnerDispatchIds", "explicit-workers",
                 lambda r: r["workers"][0]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
                ("worker-show terminalResource.priorOwnerDispatchIds", "worker-show-0",
                 lambda r: r["terminalResource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
                ("explicit-workers projection.resource.priorOwnerDispatchIds", "explicit-workers",
                 lambda r: r["workers"][0]["projection"]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
                ("worker-show projection.resource.priorOwnerDispatchIds", "worker-show-0",
                 lambda r: r["projection"]["resource"].update(priorOwnerDispatchIds=["ctx_0123456789ab"])),
            ):
                with self.subTest(case=label):
                    saved = records[key]
                    bad = json.loads(saved)
                    mutate(bad["result"])
                    records[key] = json.dumps(bad).encode()
                    try:
                        bad_auth = self.inbox.read_dispatch_authority(
                            self.run_id, row["taskId"], row["dispatchId"], directory,
                            executable=sys.executable, capture_authorized=True,
                        )
                        self.assertEqual(bad_auth["status"], "STOP")
                    finally:
                        records[key] = saved

        # --recover-request is rejected on 1.4.229 without calling check.
        captured_229 = []

        def capture_229(argv, directory, name):
            captured_229.append((list(argv), name))
            raw = b"1.4.229\n" if name == "version" else b"{}"
            return raw, {"ref": str(Path(directory) / name), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

        with tempfile.TemporaryDirectory() as directory, patch.object(adapter, "_capture", side_effect=capture_229):
            res_229 = self.inbox.collect_delivery(
                self.run_id, directory, executable=sys.executable,
                capture_authorized=True, consume_authorized=True, recover_request=request_id,
            )
            self.assertEqual(res_229["status"], "STOP")
            self.assertEqual(res_229["issues"], ["unsupported exact check request recovery"])
            self.assertNotIn("check", [name for _, name in captured_229])

    def test_fixture_cli_projects_before_stdout_without_writing_sources(self):
        directory = FIXTURES.parent / "delivery-1.4.229"
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        completed = subprocess.run([sys.executable, "-B", str(ROOT / "skills/luucycle/scripts/orca_inbox.py"),
                                    "fixture-delivery", "--version", "1.4.229", "--run", "run_1ca5b4d322df",
                                    "--directory", str(directory)], capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["projection"]["schema"], "luucycle.return.v1")
        self.assertFalse(result["source_verified"])
        self.assertNotIn(b'"task_spec"', completed.stdout)
        self.assertNotIn(b'"collection_narratives"', completed.stdout)
        self.assertEqual(before, {p.name: p.read_bytes() for p in directory.iterdir()})


if __name__ == "__main__":
    unittest.main()
