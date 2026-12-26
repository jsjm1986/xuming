import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from reader import Archive, BLOCK, restore_tree
from relay import files
from relay.service import command, opened
from relay.store import encode


def jsonlines(*rows):
    return b"".join(encode(r) + b"\n" for r in rows)


class Work(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"RELAY_HOME": str(self.base / "db"),
                                       "HOME": str(self.base), "CODEX_HOME": str(self.base / ".codex"),
                                       "XDG_DATA_HOME": str(self.base / "local")})
        env.start()
        self.addCleanup(env.stop)
        self.work = self.base / "工程"
        self.work.mkdir()
        self.file = self.work / "设计.md"
        self.file.write_text("原文一")
        self.out = self.base / "out"
        self.out.mkdir()
        self.sid = command({"op":"new", "path": str(self.work)})["id"]

    def op(self, op, **args):
        return command(dict(op=op, space=self.sid, **args))

    def publish(self, guides=True):
        return self.op("publish", guides=guides, fingerprint=self.op("status")["fingerprint"])

    def test_duplicates_and_reindex(self):
        for i in range(2):
            f = self.base / ("file%d.jsonl" % i)
            f.write_bytes(jsonlines({"uuid": "111", "role": "user", "content": "同一消息"}))
            for n in range(10):
                self.assertEqual(self.op("import", path=str(f))["added"], int(n == 0))
        for query in ("同", "同一", "同一消息"):
            self.assertEqual(len(self.op("timeline",query=query)),2)
        self.op("reindex")
        self.assertEqual(len(self.op("timeline",query="一消息")),2)

    def test_log_cursor_partial_and_bad_lines(self):
        f = self.base / "x.jsonl"
        raw = jsonlines({"role":"user","content":"需要继续"})
        f.write_bytes(raw[:9])
        self.assertEqual(self.op("import", path=str(f), follow=True)["pending"],9)
        f.write_bytes(raw+b"wrong\n")
        self.assertEqual(self.op("sync")["added"],1)
        self.assertEqual(self.op("sync")["added"],0)
        self.assertEqual(len(self.op("timeline",kinds=["gap/1"])),1)
        f.write_bytes(jsonlines({"role":"assistant","content":"已有更新"}))
        self.op("sync")
        self.assertEqual(len(self.op("timeline",kinds=["message/1"])),2)
        self.assertEqual(len(self.op("timeline",kinds=["gap/1"])),2)

    def test_codex_automatic_projection_and_isolation(self):
        root = self.base / ".codex/sessions/2026/12"
        root.mkdir(parents=True)
        for i, cwd in enumerate((str(self.work),str(self.out))):
            (root / ("%d.jsonl" % i)).write_bytes(jsonlines(
                {"type":"session_meta","payload":{"cwd":cwd}},
                {"type":"response_item","payload":{"role":"user","content":[
                    {"type":"input_text","text": "本项目决定" if not i else "隔离标记"}]}},
                {"type":"response_item","payload":{"type":"function_call_output","output":"工具隐私"}},
                {"type":"response_item","payload":{"type":"reasoning","text":"内部字段"}}))
        self.assertEqual(self.op("connect",tool="Codex")["added"],1)
        self.op("sync")
        for marker in ("隔离标记","工具隐私","内部字段"):
            self.assertEqual(self.op("timeline",query=marker),[])
        self.assertEqual(len(self.op("timeline",query="本项目决定")),1)
        self.assertEqual(self.op("status")["decisions"],[])
        self.assertNotIn("本项目决定",self.op("status")["page"])
        (root/"new.jsonl").write_bytes(jsonlines(
            {"type":"session_meta","payload":{"cwd":str(self.work)}},
            {"type":"response_item","payload":{"role":"assistant","content":[{"type":"output_text","text":"新会话"}]}}))
        self.op("capture",enabled=True)
        self.op("tick")
        self.assertEqual(len(self.op("timeline",query="新会话")),1)

    def test_claude_discovery(self):
        root = self.base / ".claude/projects/name"
        root.mkdir(parents=True)
        f = root/"s.jsonl"
        f.write_bytes(jsonlines(
            {"uuid":"a","cwd":str(self.work),"message":{"role":"assistant","content":[
                {"type":"text","text":"公开对话"},{"type":"thinking","thinking":"隐私"}]}},
            {"uuid":"b","cwd":str(self.out),"message":{"role":"assistant","content":"其他项目"}}))
        r = self.op("connect",tool="Claude Code")
        self.assertEqual(r["added"],1)
        e = self.op("timeline",query="公开对话")[0]
        self.assertNotIn("隐私",self.op("show",id=e["id"])["text"])
        self.assertEqual(self.op("timeline",query="其他项目"),[])

    def test_opencode_read_only(self):
        p = self.base/"local/opencode/opencode.db"
        p.parent.mkdir(parents=True)
        src = sqlite3.connect(p)
        src.executescript("""CREATE TABLE session(id,directory);
        CREATE TABLE message(id,data,time_created,session_id);
        CREATE TABLE part(id,data,time_created,message_id,session_id);""")
        for key, path in [("A",self.work),("B",self.out)]:
            src.execute("INSERT INTO session VALUES(?,?)",(key,str(path)))
            src.execute("INSERT INTO message VALUES(?,?,?,?)",(key,'{"role":"user"}',1730000000000,key))
            src.execute("INSERT INTO part VALUES(?,?,?,?,?)",(key,json.dumps({"type":"text","text":key+"原文"}),0,key,key))
        src.commit()
        src.close()
        before = p.read_bytes()
        self.assertEqual(self.op("connect",tool="OpenCode")["added"],1)
        self.assertEqual(len(self.op("timeline",query="A原文")),1)
        self.assertFalse(self.op("timeline",query="B原文"))
        self.assertEqual(p.read_bytes(),before)
        self.assertEqual(self.op("sync")["added"],0)

    def test_revisions(self):
        src = self.base / "session.json"
        for text in ("想法一","想法二"):
            src.write_bytes(encode({"messages":[{"info":{"id":"m","role":"assistant"},"parts":[{"text":text}]}]}))
            self.op("import",path=str(src))
        current, prev = self.op("timeline", kinds=["message/1"])
        self.assertEqual(current["refs"],[prev["id"]])
        self.assertIn("想法一",self.op("show",id=prev["id"])["text"])

    def test_decision_conflict(self):
        old = self.op("write",kind="decision",text="先做设计")
        def update(t):
            try:
                return self.op("write",kind="decision",text=t,previous=old["id"])
            except ValueError:
                return None
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result = list(filter(None,pool.map(update, ["继续设计", "开始开发"])))
        self.assertEqual(len(result),1)
        self.op("write",kind="revoke",text="重议",previous=result[0]["id"])
        self.assertEqual(self.op("status")["decisions"],[])
        self.assertNotIn("先做设计",self.op("status")["page"])

    def test_publication_integrity(self):
        existing = self.work / "AGENTS.md"
        existing.write_text("请保留")
        result = self.publish()
        page = Path(result["path"])
        self.assertEqual(existing.read_text(),"请保留")
        self.assertEqual(result["skipped"],["AGENTS.md"])
        page.write_text("手写")
        with self.assertRaises(ValueError):
            self.publish()
        self.assertIn(str(page),self.op("withdraw")["remaining"])
        self.assertEqual(page.read_text(),"手写")
        self.assertFalse((self.work/"CLAUDE.md").exists())
        self.assertEqual(existing.read_text(),"请保留")

    def test_stale_preview_and_revoke(self):
        h = self.op("status")["fingerprint"]
        d = self.op("write",kind="decision",text="决定1")
        with self.assertRaises(ValueError):
            self.op("publish",fingerprint=h)
        p = Path(self.publish()["path"])
        self.op("write",kind="revoke",text="取消",previous=d["id"])
        self.assertFalse(p.exists())

    def test_no_external_write(self):
        (self.work/".handoff").symlink_to(self.out)
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse(list(self.out.iterdir()))

    def test_restore_modes_and_deletion(self):
        (self.work/".env.prod").write_text("private")
        (self.work/"zero").touch()
        (self.work/"private.key").write_text("private")
        (self.work/"redirect").symlink_to(self.out)
        (self.work/"empty").mkdir()
        f = self.work/"binary"
        f.write_bytes(b"X"*BLOCK*2+b"\0")
        f.chmod(0o755)
        v = self.op("scan")
        self.file.unlink()
        self.op("scan")
        target = self.out / "restored"
        self.op("restore",path=str(target),id=v["id"])
        self.assertEqual(sorted(x.name for x in target.iterdir()),["binary","empty","zero","设计.md"])
        self.assertEqual((target/"binary").read_bytes(),f.read_bytes())
        self.assertTrue(os.access(target/"binary",os.X_OK))
        self.assertTrue((target/"zero").exists())
        with self.assertRaises(ValueError):
            self.op("restore",path=str(target),id=v["id"])
        self.assertFalse(self.op("scan")["changed"])

    def test_offline_identity_and_integrity(self):
        d = self.op("write",kind="decision",text="本机处理")
        self.file.write_text("新版本")
        self.op("scan")
        self.publish()
        b = self.op("backup",path=str(self.out))
        p = Path(b["path"])
        shutil.rmtree(self.work)
        target = self.out/"previous"
        subprocess.run([sys.executable,"-I",str(p/"reader.py"),str(p),"--version","3","--restore",str(target)],
                       check=True,stdout=subprocess.DEVNULL)
        self.assertEqual((target/self.file.name).read_text(),"原文一")
        with self.assertRaises(ValueError):
            self.op("recover",path=str(p),trusted=True)
        os.environ["RELAY_HOME"]=str(self.base/"newhome")
        self.op("recover",path=str(p),trusted=True,checksum=b["checksum"])
        self.assertTrue(self.op("status")["offline"])
        self.assertEqual(self.op("status")["decisions"][0]["id"],d["id"])
        self.assertFalse(self.op("status")["published"])
        with self.assertRaises(ValueError):
            self.op("sync")
        self.op("restore",path=str(self.out/"restored"))
        self.assertEqual((self.out/"restored"/self.file.name).read_text(),"新版本")
        next((p/"objects").glob("*/*")).write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            Archive(p).verify()

    def test_unstable_and_offline(self):
        before = self.op("status")["count"]
        original = files.enumerate_files
        calls = []
        def change(root):
            calls.append(1)
            if len(calls)>1:
                self.file.write_text("被编辑")
            return original(root)
        with patch.object(files,"enumerate_files",change):
            with self.assertRaises(ValueError):
                self.op("scan")
        self.assertEqual(self.op("status")["count"],before)
        self.work.rename(self.base/"moved")
        self.assertTrue(self.op("sync")["errors"])
        self.assertEqual(len(self.op("versions")),1)

    def test_paths(self):
        for path in ("../escape","/absolute","a//b","a/../b","a/./b"):
            with self.assertRaises(ValueError):
                restore_tree({"files":[{"path":path, "type":"dir"}]},None,self.out/"bad")

    def test_crash_in_transaction(self):
        before = self.op("status")["count"]
        code = ("import os; from relay.service import opened\n"
                "with opened(%r) as db, db.transaction():\n"
                " db.add('note/1','未提交',{'text':'错误提交'}); os._exit(22)" % self.sid)
        r = subprocess.run([sys.executable,"-c",code])
        self.assertEqual(r.returncode,22)
        self.assertEqual(self.op("status")["count"],before)
        self.assertEqual(self.op("timeline",query="错误提交"),[])

    def test_auto_publish_updates_then_stops(self):
        r = self.op("publish", fingerprint=self.op("status")["fingerprint"],auto=True)
        p = Path(r["path"])
        self.op("write",kind="note",text="可公开的交接信息")
        self.assertIn("可公开的交接信息",p.read_text())
        self.file.write_text("隐私标记一")
        self.op("capture",enabled=True)
        self.op("tick")
        seq = self.op("status")["version"]["seq"]
        self.assertIn("#"+str(seq),p.read_text())
        self.assertNotIn("隐私标记一",p.read_text())
        n = self.op("status")["count"]
        self.op("tick")
        self.assertEqual(self.op("status")["count"],n)
        p.write_text("手写")
        self.op("write",kind="note",text="不应再同步")
        self.assertFalse(self.op("status")["published"]["auto"])
        self.assertEqual(p.read_text(),"手写")

    def test_republish_and_ownership(self):
        path = Path(self.publish()["path"])
        self.op("withdraw")
        self.assertFalse(path.exists())
        self.publish()
        self.assertTrue(path.exists())
        self.op("withdraw")
        path.write_text(self.op("status")["page"])
        with self.assertRaises(ValueError):
            self.publish()
        self.assertTrue(path.exists())

    def test_segment_traces(self):
        src = self.base / "visible.jsonl"
        src.write_bytes(jsonlines(
            {"role":"user","content":"先做提案"},
            {"role":"user","content":"改为正式开发"},
            {"role":"assistant","content":"我已发布"}))
        spec = self.op("import",path=str(src))
        s = self.op("segments")[0]
        self.assertEqual(s["count"],3)
        self.assertEqual(s["points"][-1]["tag"],"助手回应 · 未核实")
        self.assertEqual(s["points"][1]["text"],"改为正式开发")
        self.op("detach",id=spec["id"])
        self.assertEqual(self.op("import",path=str(src))["added"],0)
        self.assertFalse(self.op("status")["decisions"])

    def test_automatic_capture_pause(self):
        self.op("capture",enabled=True)
        self.file.write_text("第二次收录")
        self.op("tick")
        n = len(self.op("versions"))
        self.op("capture",enabled=False)
        self.file.write_text("下一次收录")
        self.op("tick")
        self.assertEqual(len(self.op("versions")),n)
        self.op("capture",enabled=True)
        self.op("tick")
        self.assertEqual(len(self.op("versions")),n+1)
        self.assertEqual(len(self.op("timeline",kinds=["gap/1"])),1)

    def test_no_partial_backup(self):
        good = self.op("backup",path=str(self.out))
        with patch("relay.backup.Archive.verify",side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.op("backup",path=str(self.out))
        self.assertEqual(list(self.out.iterdir()),[Path(good["path"])])
        self.assertEqual(self.op("status")["backup"]["checksum"],good["checksum"])

    def test_incomplete_capture_cannot_issue_receipt(self):
        n = self.op("status")["count"]
        self.file.write_text("新版本")
        with patch("relay.files.shutil.disk_usage",return_value=shutil._ntuple_diskusage(1024,1000,24)):
            with self.assertRaises(ValueError):
                self.op("scan")
        self.assertEqual(self.op("status")["count"],n)

    def test_private_trash(self):
        (self.base/".Trash").mkdir()
        self.op("capture",enabled=True)
        with self.assertRaises(ValueError):
            self.op("forget",confirm=self.sid)
        self.op("capture",enabled=False)
        r = self.op("forget",confirm=self.sid)
        self.assertTrue((Path(r["path"])/"archive.sqlite").is_file())
        self.assertTrue(self.file.exists())
        self.assertFalse(self.op("list"))

    def test_cross_space_and_replay(self):
        self.op("write",kind="note",text="私有来源甲")
        other = self.base/"other"
        other.mkdir()
        target = self.op("new",path=str(other))["id"]
        self.assertNotIn("私有来源甲",str(command({"op":"status","space":target})))
        with self.assertRaises(ValueError):
            self.op("write",kind="decision",evidence="not-an-event",text="未验证")

    def test_backup_cannot_be_in_project(self):
        with self.assertRaises(ValueError):
            self.op("backup",path=str(self.work))

    def test_writes_in_bad_batch_rollback(self):
        f = self.base/"input.json"
        f.write_bytes(b"{broken")
        with self.assertRaises(ValueError):
            self.op("import",path=str(f))
        self.assertFalse(self.op("status")["sources"])
        self.assertEqual(self.op("status")["count"],3)


    def test_selective_handoff_requires_fresh_review(self):
        path = self.base/"session.jsonl"
        path.write_bytes(jsonlines({"role":"user","content":"交接摘录甲"}))
        self.op("import",path=str(path), follow=True)
        s = self.op("status")
        self.assertNotIn("交接摘录甲",s["page"])
        self.assertIn("交接摘录甲",s["withExcerpts"])
        with self.assertRaises(ValueError):
            self.op("publish",fingerprint=s["excerptsHash"],excerpts=True,auto=True)
        with path.open("ab") as stream:
            stream.write(jsonlines({"role":"assistant","content":"回应乙"}))
        self.op("sync")
        with self.assertRaises(ValueError):
            self.op("publish",fingerprint=s["excerptsHash"],excerpts=True)
        latest = self.op("status")
        p = self.op("publish",fingerprint=latest["excerptsHash"],excerpts=True)
        self.assertEqual(Path(p["path"]).read_text(),latest["withExcerpts"])
        self.assertFalse(p["auto"])

    def test_read_unchanged_file_in_new_version(self):
        (self.work/"new.txt").write_text("第二个文件")
        v = self.op("scan")["id"]
        diff = self.op("diff",id=v)
        self.assertIn("设计.md",diff["files"])
        self.assertNotIn("设计.md",[item["path"] for item in diff["changes"]])
        self.assertEqual(self.op("read",id=v,file="设计.md")["text"],"原文一")
