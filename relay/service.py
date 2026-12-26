"""Local command layer shared by the GUI, capture worker, and terminal."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile

from reader import Archive, digest, require
from . import backup, discover, files, sources, views, work
from .store import Store, folder, home, lock, now, spaces, summary, uid


def prepare():
    for path in (home(), spaces()):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not path.is_symlink() and path.stat().st_uid == os.getuid(), "用户数据目录不可用")
        require(path.stat().st_mode & 0o077 == 0, "数据目录应为当前用户私有，请使用权限 700 的目录")


@contextmanager
def opened(sid):
    path = folder(sid)
    require(path.is_dir(), "档案不存在")
    with lock(path / ".lock"):
        db = Store(path, sid)
        try:
            yield db
        finally:
            db.close()


def list_spaces():
    rows = []
    for path in sorted(spaces().iterdir()):
        if path.name.startswith(".") or path.is_symlink() or not (path / "archive.sqlite").is_file():
            continue
        try:
            db = Store(path, path.name)
            try:
                rows.append({"id": path.name, "name": db.config("name"), "root": db.config("root"),
                             "count": db.count, "paused": db.config("paused", True),
                             "created": db.config("created", ""), "offline": db.config("offline", False)})
            finally:
                db.close()
        except Exception as ex:
            rows.append({"id": path.name, "name": "无法读取 · " + path.name[:8], "error": str(ex),
                         "paused": True, "count": 0, "created": ""})
    return sorted(rows, key=lambda x: x["created"], reverse=True)


def create(project, name):
    root = Path(project).expanduser().resolve(strict=True)
    require(not any(x.get("root") == str(root) for x in list_spaces()), "这个项目已经在档案中")
    sid = uid()
    tmp = Path(tempfile.mkdtemp(prefix=".relay-create-", dir=spaces()))
    try:
        db = Store(tmp, sid, create=True)
        try:
            with db.transaction():
                db.setup((name or root.name).strip()[:100], root)
                first = files.scan(db)
        finally:
            db.close()
        tmp.rename(folder(sid))
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"id": sid, "version": first}


def detail(db):
    tree = db.last("tree/1")
    text, refs = views.page(db)
    with_excerpts, _ = views.page(db, True)
    info = db.config("published")
    active = None
    if info:
        try:
            active = views.owned(views.publication_path(db), info["hash"])
        except (ValueError, OSError):
            active = False
    return {"id": db.sid, "name": db.config("name"), "root": db.config("root"), "count": db.count,
            "offline": db.config("offline", False), "paused": db.config("paused"),
            "checked": db.config("checked"), "version": {**summary(tree), **tree["collection"]} if tree else None,
            "sources": sources.specs(db), "decisions": views.decisions(db), "recent": db.search(limit=8),
            "highlights": views.highlights(db), "page": text, "fingerprint": digest(text.encode()),
            "segments": views.work_segments(db, limit=8),
            "measurements": views.measurements(db),
            "published": info, "owned": active, "remaining": db.config("remaining", []),
            "backup": db.config("backup"), "backupPath": db.config("backupPath"),
            "health": [{"id": a, "time": b, "message": c} for a,b,c in db.db.execute("SELECT * FROM journal")],
            "goals": {k: db.json(e)["text"] for k in ("goal","next","question")
                      if (e := db.last("note/1", "owner", k))},
            "withExcerpts":with_excerpts, "excerptsHash":digest(with_excerpts.encode())}


def reconcile(db):
    result = {"added": 0, "errors": []}
    try:
        with db.transaction():
            ver = files.scan(db)
            db.status("files", "")
            result["added"] += int(ver["changed"])
    except (OSError, ValueError) as ex:
        db.status("files", ex)
        result["errors"].append(str(ex))
    for spec in sources.specs(db):
        if not spec.get("follow"):
            continue
        try:
            with db.transaction():
                fn = discover.sync_project if spec.get("managed") else sources.sync
                result["added"] += fn(db, dict(spec))["added"]
        except (OSError, ValueError, TypeError, AttributeError) as ex:
            spec["error"] = str(ex)
            sources.save(db, spec)
            result["errors"].append(str(ex))
    target = db.config("backupPath")
    saved = db.config("backup")
    if target and (not saved or (saved["events"] != db.count and
            (datetime.now(timezone.utc) - datetime.fromisoformat(saved["time"].replace("Z","+00:00"))).total_seconds() >= 43200)):
        try:
            backup.backup(db, target)
            db.status("backup", "")
        except (OSError, ValueError) as ex:
            db.status("backup", ex)
            result["errors"].append(str(ex))
    views.auto_publish(db)
    return result


def event_detail(db, identity):
    e = db.event(identity)
    if e["format"] == "artifact/1":
        raw = json.dumps(e["collection"], ensure_ascii=False, indent=2)
    elif e["format"] == "tree/1":
        doc = db.json(e)
        raw = "\n".join(f["path"] for f in doc["files"])
    elif e["format"] in ("note/1", "decision/1"):
        raw = db.json(e)["text"]
    elif e["format"] == "message/1":
        raw = sources.describe(db.json(e))[1] + "\n\n原始记录\n" + db.raw(e).decode("utf-8", "replace")
    else:
        raw = db.raw(e).decode("utf-8", "replace")
    return {**summary(e, raw[:200000]), "truncated": len(raw) > 200000, "record": e}


def command(req):
    prepare()
    op = req["op"]
    if op == "list":
        return list_spaces()
    if op == "preview":
        return files.preview(req["path"])
    if op == "verify":
        return Archive(req["path"], req.get("checksum")).verify()
    if op in ("new", "recover"):
        with lock(home() / ".admin"):
            if op == "new":
                return create(req["path"], req.get("name"))
            require(req.get("trusted") is True, "请先核实备份来源和清除范围")
            return backup.restore_space(req["path"], req.get("checksum"))
    if op == "forget":
        sid = req["space"]
        path = folder(sid)
        with lock(home() / ".admin"), lock(path / ".lock"):
            db = Store(path, sid)
            try:
                require(req.get("confirm") == sid, "请确认要移除的空间")
                require(db.config("paused") and not db.config("published"), "请先暂停采集并撤回发布")
                if db.config("remaining"):
                    require(req.get("acknowledge") is True, "请核对未能撤回的项目副本")
            finally:
                db.close()
            trash = Path.home() / ".Trash"
            require(trash.is_dir() and not trash.is_symlink(), "当前系统没有可用的废纸篓")
            target = trash / ("Xuming-" + sid + "-" + uid()[:8])
            path.rename(target)
            return {"path":str(target)}
    if op == "tick":
        results = {}
        for item in list_spaces():
            if not item["paused"] and not item["offline"]:
                try:
                    with opened(item["id"]) as db:
                        if not db.config("paused"):
                            results[db.sid] = reconcile(db)
                except Exception as ex:
                    results[item["id"]] = {"errors": [str(ex)]}
        return results
    with opened(req["space"]) as db:
        return run(db, req)


def run(db, q):
    op = q["op"]
    if op == "status":
        return detail(db)
    if op == "segments":
        return views.work_segments(db, q.get("before"), q.get("limit", 20))
    if op in ("timeline", "versions"):
        kinds = ["tree/1"] if op == "versions" else q.get("kinds", [])
        return db.search(q.get("query", ""), q.get("limit", 60), q.get("before"), kinds, q.get("byTime", False))
    if op == "show":
        return event_detail(db, q["id"])
    if op == "restore":
        return files.restore(db, q["path"], q.get("id"))
    if op == "diff":
        return files.compare(db, q["id"], q.get("earlier"), q.get("file"))
    if op == "read":
        return {"text": files.file_content(db, q["id"], q["file"])}
    if op == "backup":
        return backup.backup(db, q["path"])
    if op == "bind":
        require(not db.config("published"), "请先撤回原项目的交接入口")
        root = str(Path(q["path"]).expanduser().resolve(strict=True))
        require(not any(x.get("root") == root and x["id"] != db.sid for x in list_spaces()), "目录已关联")
        with db.transaction():
            db.db.execute("DELETE FROM sources")
            db.set("backupPath", None)
            db.bind(root)
            db.set("offline", False)
            db.set("paused", True)
            db.add("gap/1", "重新关联目录，需核对最新文件", {}, "user")
        return {"ok": True}
    if op == "reindex":
        with db.transaction():
            db.reindex()
        return {"events": db.count}
    require(not db.config("offline"), "离线恢复档案，请核对后关联工作目录")
    if op == "scan":
        with db.transaction():
            version = files.scan(db, q.get("label", ""), True)
        views.auto_publish(db)
        return version
    if op == "keep":
        with db.transaction():
            return work.keep(db, q["path"])
    if op == "sync":
        return reconcile(db)
    if op == "capture":
        enabled = q["enabled"] is True
        if enabled:
            db.project()
        with db.transaction():
            if enabled and db.config("paused") and db.config("wasEnabled"):
                db.add("gap/1", "采集暂停期间可能有未收录的变化", {}, "system")
            db.set("paused", not enabled)
            if enabled:
                db.set("wasEnabled", True)
        return {"enabled": enabled}
    if op == "schedule":
        if q.get("path"):
            backup.backup(db, q["path"])
        db.set("backupPath", q.get("path"))
        return {"path": q.get("path")}
    if op == "connect":
        with db.transaction():
            return discover.connect(db, q["tool"], q.get("session"))
    if op == "import":
        with db.transaction():
            spec = sources.attach(db, q["path"], q.get("tool","auto"), q.get("follow",False))
            return sources.sync(db, spec)
    if op == "detach":
        db.db.execute("DELETE FROM sources WHERE id=?", (q["id"],))
        return {"ok": True}
    if op == "write":
        item = views.write(db, q["text"], q.get("kind", "note"), q.get("previous"), q.get("evidence"))
        views.auto_publish(db)
        return item
    if op == "publish":
        return views.publish(db, q["fingerprint"], q.get("guides") is True, q.get("auto") is True,
                             q.get("excerpts") is True)
    if op == "withdraw":
        return views.withdraw(db)
    raise ValueError("未知操作")
