"""Public behavior of scoped collection, measured commands and recoverable outputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from relay.service import command


class WorkHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.work = self.base / "project"
        self.work.mkdir()
        self.input = self.work / "input.txt"
        self.input.write_text("before")
        self.sessions = self.base / ".codex/sessions"
        self.sessions.mkdir(parents=True)
        env = patch.dict(os.environ, HOME=str(self.base), RELAY_HOME=str(self.base / "store"),
                         CODEX_HOME=str(self.base / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.sid = command({"op": "new", "path": str(self.work)})["id"]

    def op(self, op, **args):
        return command(dict(op=op, space=self.sid, **args))

    def local(self, args, code=0, save=None, cwd=None):
        cli = Path(__file__).resolve().parents[1] / "relayctl"
        cmd = [sys.executable, "-B", str(cli), "run"]
        if save:
            cmd.extend(["--save", save])
        p = subprocess.run(cmd + [self.sid, "--"] + args, cwd=cwd or self.work, capture_output=True)
        self.assertEqual(p.returncode, code, p.stderr[-350:])
        return json.loads(p.stdout) if p.stdout else None

    def log(self, name, cwd=None, text="one"):
        f = self.sessions / (name + ".jsonl")
        head = {"type":"session_meta","payload":{"cwd":str(cwd or self.work)}}
        msg = {"type":"response_item","payload":{"role":"user","content":text}}
        f.write_text(json.dumps(head)+"\n"+json.dumps(msg)+"\n")
        return str(f)

    def test_select_one_session_and_do_not_ingest_any_sibling(self):
        chosen = self.log("chosen")
        self.log("other", text="unselected")
        self.assertEqual(self.op("connect", tool="Codex", session=chosen)["added"], 1)
        with open(chosen, "a") as out:
            for phase, text in [("final_answer", "done"), ("commentary", "working")]:
                row = {"type":"response_item","payload":{"role":"assistant","content":text,"phase":phase}}
                out.write(json.dumps(row)+"\n")
        self.assertEqual(self.op("sync")["added"], 2)
        self.assertEqual(self.op("sync")["added"], 0)
        self.assertEqual(self.op("timeline", query="unselected"), [])
        self.assertEqual(len(self.op("timeline", query="working")), 1)
        s = self.op("status")
        self.assertIn("done", s["withExcerpts"])
        self.assertNotIn("working", s["withExcerpts"])
        self.assertEqual(self.op("connect", tool="Codex")["added"], 1)

    def test_refuse_foreign_session_at_registration_or_replacement(self):
        foreign = self.log("foreign", cwd=self.base, text="unrelated")
        with self.assertRaises(ValueError):
            self.op("connect", tool="Codex", session=foreign)
        self.assertFalse(self.op("status")["sources"])
        chosen = self.log("chosen")
        self.op("connect", tool="Codex", session=chosen)
        Path(foreign).replace(chosen)
        self.assertTrue(self.op("sync")["errors"])
        self.assertFalse(self.op("timeline", query="unrelated"))

    def test_form_in_middle_and_newer_request_both_survive(self):
        f = self.log("form", text="early")
        with open(f, "a") as out:
            answer = '<send_user_message_question_reply>[{"answer":"v1"}]</send_user_message_question_reply>'
            for text in [answer, "v2"]:
                row = {"type":"response_item","payload":{"role":"user","content":text}}
                out.write(json.dumps(row)+"\n")
        self.op("connect", tool="Codex", session=f)
        state = self.op("status")
        self.assertLess(state["withExcerpts"].index("v1"), state["withExcerpts"].index("v2"))
        self.assertFalse(state["decisions"])

    def test_rpc_cannot_execute_command(self):
        with self.assertRaises(ValueError):
            self.op("run", args=[sys.executable, "-c", "raise SystemExit(7)"])

    def test_run_requires_matching_workdir(self):
        self.local([sys.executable, "-c", "raise SystemExit(9)"], code=1, cwd=self.base)
        self.assertFalse(self.op("timeline", kinds=["run/1"]))

    def test_failed_run_keeps_exit_code_and_no_artifact_or_log_text(self):
        r = self.local([sys.executable, "-c", "print('private-arg'); raise SystemExit(7)"],
                       code=7, save="input.txt")
        self.assertEqual(r["exit"], 7)
        self.assertFalse(r["artifacts"])
        self.assertTrue(r["sameTree"])
        self.assertNotIn("private-arg", self.op("show", id=r["seq"])["text"])
        self.assertNotIn("退出码", self.op("status")["page"])
        self.assertIn("退出码 7", self.op("status")["withExcerpts"])

    def test_new_tree_when_run_changes_source(self):
        r = self.local([sys.executable, "-c", "from pathlib import Path; Path('input.txt').write_text('after')"])
        self.assertFalse(r["sameTree"])
        self.assertNotEqual(r["before"], r["after"])
        self.assertEqual(len(r["refs"]), 2)
        self.assertIn("版本不同", self.op("status")["withExcerpts"])

    def test_cli_measures_actual_test_count(self):
        (self.work/"test_sample.py").write_text("import unittest\nclass Test(unittest.TestCase):\n def test_ok(self): pass\n")
        r = self.local([sys.executable, "-B", "-m", "unittest"])
        self.assertEqual(r["tests"], 1)
        self.assertTrue(r["sameTree"])

    def test_output_is_addressable_after_removing_the_source(self):
        (self.work/"dist").mkdir()
        path = self.work / "dist/release.zip"
        path.write_bytes(b"first\x00")
        r = self.local([sys.executable, "-c", "pass"], save="dist/release.zip")
        self.assertEqual(len(r["artifacts"]), 1)
        seq = r["artifacts"][0]["seq"]
        detail = self.op("show", id=seq)
        self.assertIn(r["id"], detail["refs"])
        self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), detail["text"])
        path.unlink()
        self.op("restore", id=seq, path=str(self.base/"out"))
        self.assertEqual((self.base/"out/release.zip").read_bytes(), b"first\x00")
        self.assertNotIn("release.zip", self.op("status")["page"])
        self.assertIn("release.zip", self.op("status")["withExcerpts"])

    def test_keep_is_idempotent_and_preserves_binary_on_backup(self):
        (self.work/"dist").mkdir()
        binary = self.work/"dist/output"
        binary.write_bytes(b"abc\x00\xff")
        first = self.op("keep",path="dist/output")
        self.assertEqual(first["seq"], self.op("keep",path="dist/output")["seq"])
        backup = self.base/"backup"
        backup.mkdir()
        r = self.op("backup", path=str(backup))
        os.environ["RELAY_HOME"] = str(self.base/"other")
        self.op("recover", path=r["path"], checksum=r["checksum"], trusted=True)
        self.op("restore", id=first["id"], path=str(self.base/"output"))
        self.assertEqual((self.base/"output/output").read_bytes(), binary.read_bytes())

    def test_keep_rejects_escape_secrets_and_symlinks(self):
        (self.work/"link").symlink_to(self.input)
        for path in ["link", "../data", ".env", ".git/config", "/tmp/file"]:
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                self.op("keep",path=path)
        self.assertFalse(self.op("timeline", kinds=["artifact/1"]))

    def test_generated_guides_do_not_move_snapshot_but_owner_edits_do(self):
        state = self.op("status")
        self.op("publish", guides=True, fingerprint=state["fingerprint"])
        self.assertFalse(self.op("scan")["changed"])
        (self.work/"AGENTS.md").write_text("my own notes")
        self.assertTrue(self.op("scan")["changed"])
        self.op("withdraw")
        self.assertEqual((self.work/"AGENTS.md").read_text(), "my own notes")

    def test_invalid_evidence_cannot_retract_an_automatic_publication(self):
        prev = self.op("write", kind="decision", text="current")
        page = self.op("publish", guides=True, auto=True, fingerprint=self.op("status")["fingerprint"])
        with self.assertRaises(ValueError):
            self.op("write", kind="decision", previous=prev["id"], text="next", evidence="missing")
        self.assertTrue(Path(page["path"]).is_file())
        self.assertEqual(page["hash"], self.op("status")["published"]["hash"])
        self.assertTrue(self.op("status")["published"]["auto"])

    def test_application_version_requires_one_top_level_manifest(self):
        import io
        import plistlib
        import zipfile
        from relay.work import bundle_version
        def archive(*versions):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for i, version in enumerate(versions):
                    z.writestr("%d.app/Contents/Info.plist" % i,
                               plistlib.dumps({"CFBundleShortVersionString": version}))
            return b.getvalue()
        self.assertEqual(bundle_version(archive("1.2.3")), "1.2.3")
        self.assertIsNone(bundle_version(archive("1.0", "2.0")))
        self.assertIsNone(bundle_version(archive("unexpected text")))
        self.assertIsNone(bundle_version(b"invalid archive"))
